"""Endpoint and CRUD integration checks; all test writes are rolled back."""

import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.db import engine, get_session
from api.main import app
from api.models import Job
from api.services.jobs import JobPublishError


class JobsEndpointTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.addAsyncCleanup(engine.dispose)
        self.connection = await engine.connect()
        self.addAsyncCleanup(self.connection.close)
        self.transaction = await self.connection.begin()
        self.addAsyncCleanup(self.transaction.rollback)
        self.session = AsyncSession(
            self.connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        self.addAsyncCleanup(self.session.close)
        self.addAsyncCleanup(self.session.rollback)
        self.jobs = [
            Job(
                original_data=f"test job {index}",
                created_at=datetime(2000, 1, 1 + index // 2, tzinfo=UTC),
            )
            for index in range(3)
        ]
        self.session.add_all(self.jobs)
        await self.session.flush()
        all_jobs = list(await self.session.scalars(select(Job)))
        self.expected_ids = [
            str(job.id)
            for job in sorted(
                all_jobs, key=lambda job: (job.created_at, job.id), reverse=True
            )
        ]

        async def override_session():
            yield self.session

        app.dependency_overrides[get_session] = override_session
        self.addCleanup(app.dependency_overrides.pop, get_session)
        self.client = AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        )
        self.addAsyncCleanup(self.client.aclose)

    async def test_create_commits_pending_job_before_publishing(self) -> None:
        async def verify_committed(job_id):
            self.assertFalse(self.session.in_transaction())
            row = (
                await self.connection.execute(
                    select(Job.__table__).where(Job.id == job_id)
                )
            ).one()
            self.assertEqual(row.status, "pending")
            self.assertEqual(row.original_data, "new job input")

        with patch("api.routers.jobs.publish_job", new_callable=AsyncMock) as publish:
            publish.side_effect = verify_committed
            response = await self.client.post(
                "/jobs", json={"original_data": "new job input"}
            )
        self.assertEqual(response.status_code, 201)
        data = response.json()
        publish.assert_awaited_once_with(UUID(data["unique_id"]))
        self.assertEqual(data["status"], "pending")
        self.assertEqual(data["original_data"], "new job input")
        self.assertIsNone(data["score"])
        self.assertIsNotNone(data["created_at"])
        self.assertIsNone(data["finished_at"])

    async def test_publish_failure_keeps_committed_pending_job(self) -> None:
        with patch("api.routers.jobs.publish_job", new_callable=AsyncMock) as publish:
            publish.side_effect = JobPublishError("broker unavailable")
            response = await self.client.post(
                "/jobs", json={"original_data": "pending input"}
            )
        self.assertEqual(response.status_code, 503)
        self.assertFalse(self.session.in_transaction())
        job_id = UUID(response.json()["detail"]["unique_id"])
        job = await self.session.get(Job, job_id)
        assert job is not None
        self.assertEqual(job.status, "pending")
        self.assertEqual(job.original_data, "pending input")

    async def test_database_failure_does_not_publish(self) -> None:
        with (
            patch.object(
                self.session, "commit", side_effect=RuntimeError("commit failed")
            ),
            patch("api.routers.jobs.publish_job", new_callable=AsyncMock) as publish,
            self.assertRaisesRegex(RuntimeError, "commit failed"),
        ):
            await self.client.post("/jobs", json={"original_data": "failed input"})
        publish.assert_not_awaited()

    async def test_create_requires_original_data(self) -> None:
        with patch("api.routers.jobs.publish_job", new_callable=AsyncMock) as publish:
            response = await self.client.post("/jobs", json={})
        self.assertEqual(response.status_code, 422)
        publish.assert_not_awaited()

    async def test_list_paginates_newest_first_with_stable_ties(self) -> None:
        for offset in (0, 1, 2):
            response = await self.client.get(
                "/jobs/all", params={"offset": offset, "limit": 2}
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                [job["unique_id"] for job in response.json()["jobs"]],
                self.expected_ids[offset : offset + 2],
            )

    async def test_list_defaults_and_empty_page(self) -> None:
        response = await self.client.get("/jobs/all")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [job["unique_id"] for job in response.json()["jobs"]],
            self.expected_ids[:50],
        )
        response = await self.client.get(
            "/jobs/all", params={"offset": len(self.expected_ids)}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"jobs": []})

    async def test_get_job_exposes_unique_id_and_fields(self) -> None:
        job = self.jobs[0]
        job.score = 0.75
        await self.session.flush()
        response = await self.client.get(f"/jobs/{job.id}")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(UUID(data["unique_id"]), job.id)
        self.assertEqual(data["original_data"], job.original_data)
        self.assertEqual(data["status"], "pending")
        self.assertEqual(data["score"], 0.75)
        self.assertIsNotNone(datetime.fromisoformat(data["created_at"]).utcoffset())
        self.assertIsNone(data["finished_at"])

    async def test_missing_job_returns_404(self) -> None:
        response = await self.client.get(f"/jobs/{uuid4()}")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"detail": "Job not found"})

    async def test_invalid_unique_id_returns_422(self) -> None:
        response = await self.client.get("/jobs/not-a-uuid")
        self.assertEqual(response.status_code, 422)

    async def test_invalid_pagination_returns_422(self) -> None:
        for params in (
            {"offset": -1},
            {"limit": 0},
            {"limit": 101},
            {"limit": "invalid"},
        ):
            with self.subTest(params=params):
                response = await self.client.get("/jobs/all", params=params)
                self.assertEqual(response.status_code, 422)
