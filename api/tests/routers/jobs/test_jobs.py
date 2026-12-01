"""Endpoint and CRUD integration checks; all test writes are rolled back."""
from datetime import datetime, timezone
import unittest
from uuid import UUID, uuid4

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.db import engine, get_session
from api.main import app
from api.models import Job


class JobsEndpointTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.session = AsyncSession(engine, expire_on_commit=False)
        self.addAsyncCleanup(engine.dispose)
        self.addAsyncCleanup(self.session.close)
        self.addAsyncCleanup(self.session.rollback)
        self.jobs = [
            Job(original_data=f"test job {index}", created_at=datetime(2000, 1, 1, tzinfo=timezone.utc))
            for index in range(3)
        ]
        self.session.add_all(self.jobs)
        await self.session.flush()
        all_jobs = list(await self.session.scalars(select(Job)))
        self.expected_ids = [
            str(job.id) for job in sorted(all_jobs, key=lambda job: (job.created_at, job.id))
        ]

        async def override_session():
            yield self.session

        app.dependency_overrides[get_session] = override_session
        self.addCleanup(app.dependency_overrides.pop, get_session)
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)

    async def test_list_paginates_in_stable_order(self) -> None:
        for offset in (0, 1, 2):
            response = await self.client.get("/jobs/all", params={"offset": offset, "limit": 2})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                [job["unique_id"] for job in response.json()["jobs"]],
                self.expected_ids[offset:offset + 2],
            )

    async def test_list_defaults_and_empty_page(self) -> None:
        response = await self.client.get("/jobs/all")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [job["unique_id"] for job in response.json()["jobs"]], self.expected_ids[:50]
        )
        response = await self.client.get("/jobs/all", params={"offset": len(self.expected_ids)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"jobs": []})

    async def test_get_job_exposes_unique_id_and_fields(self) -> None:
        job = self.jobs[0]
        response = await self.client.get(f"/jobs/{job.id}")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(UUID(data["unique_id"]), job.id)
        self.assertEqual(data["original_data"], job.original_data)
        self.assertEqual(data["status"], "pending")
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
        for params in ({"offset": -1}, {"limit": 0}, {"limit": 101}, {"limit": "invalid"}):
            with self.subTest(params=params):
                response = await self.client.get("/jobs/all", params=params)
                self.assertEqual(response.status_code, 422)
