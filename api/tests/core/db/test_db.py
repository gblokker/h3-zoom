"""Integration checks against a migrated PostgreSQL database."""

import unittest
from contextlib import aclosing
from unittest.mock import AsyncMock, patch

from api.core.db import engine, get_session, session_factory
from api.main import app
from api.models import Job


class SessionDependencyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self) -> None:
        await engine.dispose()

    async def test_closing_dependency_rolls_back_uncommitted_writes(self) -> None:
        async with aclosing(get_session()) as dependency:
            session = await anext(dependency)
            job = Job(original_data="uncommitted dependency test")
            session.add(job)
            await session.flush()
            job_id = job.id

        async with session_factory() as verification_session:
            self.assertIsNone(await verification_session.get(Job, job_id))

    async def test_exception_rolls_back_uncommitted_writes(self) -> None:
        dependency = get_session()
        session = await anext(dependency)
        job = Job(original_data="failed dependency test")
        session.add(job)
        await session.flush()
        job_id = job.id
        with self.assertRaisesRegex(RuntimeError, "request failed"):
            await dependency.athrow(RuntimeError("request failed"))

        async with session_factory() as verification_session:
            self.assertIsNone(await verification_session.get(Job, job_id))


class DatabaseLifespanTests(unittest.IsolatedAsyncioTestCase):
    async def test_shutdown_disposes_engine(self) -> None:
        with patch("api.main.engine") as lifespan_engine:
            dispose = lifespan_engine.dispose = AsyncMock()
            async with app.router.lifespan_context(app):
                dispose.assert_not_awaited()
            dispose.assert_awaited_once_with()

    async def test_shutdown_disposes_engine_after_exception(self) -> None:
        with patch("api.main.engine") as lifespan_engine:
            dispose = lifespan_engine.dispose = AsyncMock()
            with self.assertRaisesRegex(RuntimeError, "application failed"):
                async with app.router.lifespan_context(app):
                    raise RuntimeError("application failed")
            dispose.assert_awaited_once_with()
