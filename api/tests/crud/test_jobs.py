"""Test persistence decisions and SQL construction with mocked sessions."""

from types import SimpleNamespace
from typing import cast

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from api.crud.jobs import create_job, get_jobs
from api.models import Job, JobStatus


class TestJobs:
    async def test_creation_adds_a_pending_job_and_awaits_commit(
        self, subtests: pytest.Subtests
    ) -> None:
        for fails in (False, True):
            with subtests.test(fails=fails):
                added: list[Job] = []
                committed = []

                async def commit():
                    assert len(added) == 1
                    committed.append(True)
                    if fails:
                        raise OSError("commit failed")

                session = cast(
                    AsyncSession, SimpleNamespace(add=added.append, commit=commit)
                )
                if fails:
                    with pytest.raises(OSError, match="commit failed"):
                        await create_job(session, original_data="input 🌍")
                else:
                    job = await create_job(session, original_data="input 🌍")
                    assert job is added[0]
                assert committed == [True]
                assert added[0].original_data == "input 🌍"
                assert added[0].status == JobStatus.PENDING

    async def test_listing_builds_stable_order_and_requested_pagination(self) -> None:
        statements = []

        async def scalars(statement):
            statements.append(statement)
            return []

        session = cast(AsyncSession, SimpleNamespace(scalars=scalars))
        assert await get_jobs(session, limit=2, offset=3) == []
        assert len(statements) == 1
        sql = " ".join(
            str(
                statements[0].compile(
                    dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
                )
            ).split()
        )
        assert "ORDER BY jobs.created_at DESC, jobs.id DESC" in sql
        assert "LIMIT 2 OFFSET 3" in sql
