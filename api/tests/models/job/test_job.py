"""Integration checks against a migrated PostgreSQL database; writes roll back."""

import unittest
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from api.core.settings import settings
from api.models import Job, JobStatus


class JobTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine(str(settings.database_url))
        self.session = AsyncSession(self.engine, expire_on_commit=False)

    async def asyncTearDown(self) -> None:
        await self.session.rollback()
        await self.session.close()
        await self.engine.dispose()

    async def test_orm_defaults_and_status_updates(self) -> None:
        job = Job(original_data="Example input\nwith unicode: 🌍")
        self.session.add(job)
        await self.session.flush()
        self.assertIsInstance(job.id, UUID)
        self.assertEqual(job.status, JobStatus.PENDING)
        self.assertIsNone(job.score)
        self.assertIsNotNone(job.created_at.utcoffset())
        self.assertIsNone(job.finished_at)
        created_at = job.created_at
        for status in JobStatus:
            job.status = status
            await self.session.flush()
            await self.session.refresh(job)
            self.assertEqual(job.status, status)
        self.assertEqual(job.original_data, "Example input\nwith unicode: 🌍")
        self.assertEqual(job.created_at, created_at)

    async def test_direct_sql_defaults(self) -> None:
        row = (
            await self.session.execute(
                text(
                    "INSERT INTO jobs (original_data) VALUES ('raw input') "
                    "RETURNING id, status, score, created_at, finished_at"
                )
            )
        ).one()
        self.assertIsInstance(row.id, UUID)
        self.assertEqual(row.status, "pending")
        self.assertIsNone(row.score)
        self.assertIsNotNone(row.created_at.utcoffset())
        self.assertIsNone(row.finished_at)

    async def test_score_round_trip(self) -> None:
        job = Job(original_data="scored input", score=0.75)
        self.session.add(job)
        await self.session.flush()
        await self.session.refresh(job)
        self.assertEqual(job.score, 0.75)

    async def test_finished_at_round_trip_for_terminal_statuses(self) -> None:
        finished_at = datetime(2026, 12, 1, 12, 30, tzinfo=UTC)
        for status in (JobStatus.DONE, JobStatus.FAILURE):
            job = Job(
                original_data="finished input", status=status, finished_at=finished_at
            )
            self.session.add(job)
            await self.session.flush()
            await self.session.refresh(job)
            self.assertEqual(job.finished_at, finished_at)
            assert job.finished_at is not None
            self.assertIsNotNone(job.finished_at.utcoffset())

    async def test_database_rejects_null_created_at(self) -> None:
        with self.assertRaises(IntegrityError):
            await self.session.execute(
                text(
                    "INSERT INTO jobs (original_data, created_at) VALUES ('input', NULL)"
                )
            )

    async def test_database_rejects_unknown_status(self) -> None:
        with self.assertRaises(DBAPIError):
            await self.session.execute(
                text(
                    "INSERT INTO jobs (original_data, status) VALUES ('input', 'unknown')"
                )
            )

    async def test_database_rejects_null_data(self) -> None:
        with self.assertRaises(IntegrityError):
            await self.session.execute(
                text("INSERT INTO jobs (original_data) VALUES (NULL)")
            )

    async def test_database_rejects_duplicate_ids(self) -> None:
        job = Job(original_data="first")
        self.session.add(job)
        await self.session.flush()
        with self.assertRaises(IntegrityError):
            await self.session.execute(
                text("INSERT INTO jobs (id, original_data) VALUES (:id, 'duplicate')"),
                {"id": job.id},
            )


if __name__ == "__main__":
    unittest.main()
