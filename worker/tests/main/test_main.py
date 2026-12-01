import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError

from api.models import Job, JobStatus
from worker.core.db import engine, session_factory
from worker.crud import jobs
from worker.main import handle_message, process_job
from worker.score import calculate_score


class JobProcessingTests(unittest.IsolatedAsyncioTestCase):
    """Use a migrated PostgreSQL database to exercise real transaction locks."""

    async def asyncSetUp(self) -> None:
        async with session_factory.begin() as session:
            job = Job(original_data="worker integration test")
            session.add(job)
            await session.flush()
            self.job_id = job.id

    async def asyncTearDown(self) -> None:
        async with session_factory.begin() as session:
            await session.execute(delete(Job).where(Job.id == self.job_id))
        await engine.dispose()

    async def read_job(self) -> Job:
        async with session_factory() as session:
            job = await session.get(Job, self.job_id)
            assert job is not None
            return job

    async def test_locks_row_through_delay_and_skips_duplicate_delivery(self) -> None:
        entered = asyncio.Event()
        release = asyncio.Event()

        async def delay(seconds):
            self.assertEqual(seconds, 2)
            entered.set()
            await release.wait()

        with (
            patch("worker.main.asyncio.sleep", side_effect=delay) as sleep,
            patch("worker.main.calculate_score", wraps=calculate_score) as calculate,
        ):
            task = asyncio.create_task(process_job(self.job_id))
            try:
                await asyncio.wait_for(entered.wait(), timeout=5)
                # Readers cannot see the uncommitted processing status.
                self.assertEqual((await self.read_job()).status, JobStatus.PENDING)
                async with session_factory.begin() as session:
                    with self.assertRaises(DBAPIError):
                        await session.scalar(
                            select(Job)
                            .where(Job.id == self.job_id)
                            .with_for_update(nowait=True)
                        )
                duplicate = asyncio.create_task(process_job(self.job_id))
                try:
                    release.set()
                    await asyncio.wait_for(asyncio.gather(task, duplicate), timeout=5)
                finally:
                    duplicate.cancel()
                    await asyncio.gather(duplicate, return_exceptions=True)
            finally:
                release.set()
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            sleep.assert_called_once_with(2)
            calculate.assert_called_once_with()
        job = await self.read_job()
        self.assertEqual(job.status, JobStatus.DONE)
        self.assertEqual(job.score, 1.0)
        assert job.finished_at is not None
        self.assertIsNotNone(job.finished_at.utcoffset())

    async def test_calculated_score_is_persisted(self) -> None:
        with (
            patch("worker.main.asyncio.sleep", new=AsyncMock()),
            patch("worker.main.calculate_score", return_value=0.0),
        ):
            await process_job(self.job_id)
        job = await self.read_job()
        self.assertEqual(job.status, JobStatus.DONE)
        self.assertEqual(job.score, 0.0)

    async def test_scoring_exception_commits_failure(self) -> None:
        with (
            patch("worker.main.asyncio.sleep", new=AsyncMock()),
            patch(
                "worker.main.calculate_score", side_effect=RuntimeError("score failed")
            ),
            self.assertLogs("worker.main", level="ERROR"),
        ):
            await process_job(self.job_id)
        job = await self.read_job()
        self.assertEqual(job.status, JobStatus.FAILURE)
        self.assertIsNone(job.score)
        self.assertIsNotNone(job.finished_at)
        with patch("worker.main.calculate_score") as calculate:
            await process_job(self.job_id)
            calculate.assert_not_called()

    async def test_failed_sql_savepoint_preserves_lock_until_failure_update(
        self,
    ) -> None:
        original_update_job = jobs.update_job

        async def update_job(session, job_id, status, *, score=None):
            if status == JobStatus.DONE:
                await session.execute(text("SELECT 1 / 0"))
            if status == JobStatus.FAILURE:
                async with session_factory.begin() as competitor:
                    with self.assertRaises(DBAPIError):
                        await competitor.scalar(
                            select(Job)
                            .where(Job.id == job_id)
                            .with_for_update(nowait=True)
                        )
            await original_update_job(session, job_id, status, score=score)

        with (
            patch("worker.main.asyncio.sleep", new=AsyncMock()),
            patch("worker.main.jobs.update_job", side_effect=update_job),
            self.assertLogs("worker.main", level="ERROR"),
        ):
            await process_job(self.job_id)
        job = await self.read_job()
        self.assertEqual(job.status, JobStatus.FAILURE)
        self.assertIsNone(job.score)

    async def test_cancellation_rolls_back_and_releases_row_lock(self) -> None:
        with (
            patch("worker.main.asyncio.sleep", side_effect=asyncio.CancelledError),
            self.assertRaises(asyncio.CancelledError),
        ):
            await process_job(self.job_id)
        async with session_factory.begin() as session:
            job = await session.scalar(
                select(Job).where(Job.id == self.job_id).with_for_update(nowait=True)
            )
            assert job is not None
            self.assertEqual(job.status, JobStatus.PENDING)
            self.assertIsNone(job.score)
            self.assertIsNone(job.finished_at)


class MessageHandlerTests(unittest.IsolatedAsyncioTestCase):
    def message(self, body):
        message = AsyncMock()
        message.body = body
        # process() returns an async context manager synchronously.
        from unittest.mock import MagicMock

        message.process = MagicMock(return_value=AsyncMock())
        return message

    async def test_invalid_payloads_are_rejected_without_processing(self) -> None:
        for body in (b"invalid", b"{}", b'{"job_id":"bad"}', b"[]"):
            with self.subTest(body=body):
                message = self.message(body)
                with self.assertLogs("worker.main", level="WARNING"):
                    await handle_message(message)
                message.reject.assert_awaited_once_with(requeue=False)
                message.process.assert_not_called()

    async def test_handler_finishes_transaction_before_acknowledgment(self) -> None:
        job_id = uuid4()
        message = self.message(json.dumps({"job_id": str(job_id)}).encode())
        context = message.process.return_value

        async def process(unique_id):
            self.assertEqual(unique_id, job_id)
            context.__aexit__.assert_not_awaited()

        with patch("worker.main.process_job", side_effect=process):
            await handle_message(message)
        message.process.assert_called_once_with(requeue=True)
        context.__aexit__.assert_awaited_once_with(None, None, None)

    async def test_database_error_propagates_to_requeue_context(self) -> None:
        message = self.message(json.dumps({"job_id": str(uuid4())}).encode())
        with (
            patch(
                "worker.main.process_job", side_effect=OSError("database unavailable")
            ),
            self.assertRaises(OSError),
        ):
            await handle_message(message)
        self.assertEqual(
            message.process.return_value.__aexit__.call_args.args[0], OSError
        )
