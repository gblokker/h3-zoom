"""Verify worker SQL choices without claiming to test database locking."""

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from api.models import JobStatus
from worker.crud import jobs


class TestJobs:
    async def test_lock_query_targets_the_requested_job(self) -> None:
        statements = []
        job_id = uuid4()
        job = SimpleNamespace(id=job_id)

        async def scalar(statement):
            statements.append(statement)
            return job

        session = cast(AsyncSession, SimpleNamespace(scalar=scalar))
        assert await jobs.lock_job(session, job_id) is job
        assert len(statements) == 1
        query = statements[0].compile(dialect=postgresql.dialect())
        assert "WHERE jobs.id =" in str(query)
        assert "FOR UPDATE" in str(query)
        assert list(query.params.values()) == [job_id]

    async def test_updates_set_finish_time_and_only_write_an_explicit_score(
        self, monkeypatch: pytest.MonkeyPatch, subtests: pytest.Subtests
    ) -> None:
        timestamp = datetime(2026, 1, 1, tzinfo=UTC)
        requested_timezones: list[object] = []

        def now(tz):
            requested_timezones.append(tz)
            return timestamp

        monkeypatch.setattr(jobs, "datetime", SimpleNamespace(now=now))
        for status, score in (
            (JobStatus.PROCESSING, None),
            (JobStatus.DONE, 0.0),
            (JobStatus.FAILURE, None),
        ):
            with subtests.test(status=status, score=score):
                requested_timezones.clear()
                statements = []
                job_id = uuid4()

                async def execute(statement):
                    statements.append(statement)

                session = cast(AsyncSession, SimpleNamespace(execute=execute))
                await jobs.update_job(session, job_id, status, score=score)
                assert len(statements) == 1
                query = statements[0].compile(dialect=postgresql.dialect())
                assert "WHERE jobs.id =" in str(query)
                params = query.params
                assert job_id in params.values()
                assert params["status"] == status
                assert params["finished_at"] == (
                    None if status == JobStatus.PROCESSING else timestamp
                )
                if status in (JobStatus.DONE, JobStatus.FAILURE):
                    assert requested_timezones == [UTC]
                if score is None:
                    assert "score" not in params
                else:
                    assert params["score"] == 0.0
