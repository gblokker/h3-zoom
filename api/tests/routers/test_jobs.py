"""HTTP contracts tested in process, with persistence and publishing replaced."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from api.core.db import get_session
from api.main import app
from api.models import Job, JobStatus
from api.routers import jobs
from api.services.jobs import JobPublishError


class TestJobsEndpoint:
    @pytest.fixture(autouse=True)
    async def endpoint_client(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> AsyncIterator[None]:
        self.session = object()
        self.job = Job(
            id=uuid4(),
            original_data="input 🌍",
            status=JobStatus.PENDING,
            score=None,
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
            finished_at=None,
        )

        async def override_session():
            yield self.session

        monkeypatch.setitem(app.dependency_overrides, get_session, override_session)
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            self.client = client
            yield

    async def test_create_saves_before_publishing_and_returns_the_job(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        events = []

        async def create_job(session, *, original_data):
            assert session is self.session
            assert original_data == self.job.original_data
            events.append("save")
            return self.job

        async def publish_job(job_id):
            assert job_id == self.job.id
            assert events == ["save"]
            events.append("publish")

        monkeypatch.setattr(jobs.crud, "create_job", create_job)
        monkeypatch.setattr(jobs, "publish_job", publish_job)
        response = await self.client.post(
            "/jobs", json={"original_data": self.job.original_data}
        )
        assert response.status_code == 201
        data = response.json()
        assert datetime.fromisoformat(data.pop("created_at")) == self.job.created_at
        assert data == {
            "unique_id": str(self.job.id),
            "original_data": self.job.original_data,
            "status": "pending",
            "score": None,
            "finished_at": None,
        }
        assert events == ["save", "publish"]

    async def test_publish_failure_returns_the_saved_job_id(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def create_job(session, *, original_data):
            return self.job

        async def publish_job(job_id):
            assert job_id == self.job.id
            raise JobPublishError("broker unavailable")

        monkeypatch.setattr(jobs.crud, "create_job", create_job)
        monkeypatch.setattr(jobs, "publish_job", publish_job)
        response = await self.client.post(
            "/jobs", json={"original_data": self.job.original_data}
        )
        assert response.status_code == 503
        assert response.json()["detail"]["unique_id"] == str(self.job.id)
        assert "saved as pending" in response.json()["detail"]["message"]

    async def test_persistence_failure_prevents_publication(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def create_job(session, *, original_data):
            raise OSError("database unavailable")

        async def publish_job(job_id):
            pytest.fail("A failed save must not publish a job")

        monkeypatch.setattr(jobs.crud, "create_job", create_job)
        monkeypatch.setattr(jobs, "publish_job", publish_job)
        with pytest.raises(OSError, match="database unavailable"):
            await self.client.post(
                "/jobs", json={"original_data": self.job.original_data}
            )

    async def test_listing_passes_pagination_and_returns_jobs_or_an_empty_page(
        self, monkeypatch: pytest.MonkeyPatch, subtests: pytest.Subtests
    ) -> None:
        for params, expected_limit, expected_offset, rows in (
            ({}, 50, 0, [self.job]),
            ({"limit": 2, "offset": 3}, 2, 3, [self.job]),
            ({"limit": 100}, 100, 0, [self.job]),
            ({"offset": 4}, 50, 4, []),
        ):
            with subtests.test(params=params):
                calls = []

                async def get_jobs(session, *, limit, offset):
                    assert session is self.session
                    calls.append((limit, offset))
                    return rows

                monkeypatch.setattr(jobs.crud, "get_jobs", get_jobs)
                response = await self.client.get("/jobs/all", params=params)
                assert response.status_code == 200
                assert calls == [(expected_limit, expected_offset)]
                assert [job["unique_id"] for job in response.json()["jobs"]] == [
                    str(job.id) for job in rows
                ]

    async def test_get_returns_the_job_fields_or_not_found(
        self, monkeypatch: pytest.MonkeyPatch, subtests: pytest.Subtests
    ) -> None:
        self.job.status = JobStatus.DONE
        self.job.score = 0.0
        self.job.finished_at = datetime(2026, 1, 2, tzinfo=UTC)
        for found in (True, False):
            with subtests.test(found=found):
                calls = []

                async def get_job(session, job_id):
                    assert session is self.session
                    calls.append(job_id)
                    return self.job if found else None

                monkeypatch.setattr(jobs.crud, "get_job", get_job)
                response = await self.client.get(f"/jobs/{self.job.id}")
                assert calls == [self.job.id]
                if found:
                    assert response.status_code == 200
                    data = response.json()
                    assert UUID(data["unique_id"]) == self.job.id
                    assert data["original_data"] == self.job.original_data
                    assert data["status"] == "done"
                    assert data["score"] == 0.0
                    assert (
                        datetime.fromisoformat(data["created_at"])
                        == self.job.created_at
                    )
                    assert (
                        datetime.fromisoformat(data["finished_at"])
                        == self.job.finished_at
                    )
                    assert "id" not in data
                else:
                    assert response.status_code == 404
                    assert response.json() == {"detail": "Job not found"}

    async def test_invalid_requests_do_not_reach_persistence_or_publishing(
        self, monkeypatch: pytest.MonkeyPatch, subtests: pytest.Subtests
    ) -> None:
        async def unexpected_operation(*args, **kwargs):
            pytest.fail("Invalid input must not trigger persistence or publishing")

        for name in ("create_job", "get_job", "get_jobs"):
            monkeypatch.setattr(jobs.crud, name, unexpected_operation)
        monkeypatch.setattr(jobs, "publish_job", unexpected_operation)
        cases: list[tuple[str, str, dict[str, int], dict[str, str] | None]] = [
            ("POST", "/jobs", {}, {}),
            ("GET", "/jobs/not-a-uuid", {}, None),
            *(
                ("GET", "/jobs/all", params, None)
                for params in (
                    {"offset": -1},
                    {"limit": 0},
                    {"limit": 101},
                )
            ),
        ]
        for method, path, params, body in cases:
            with subtests.test(method=method, path=path, params=params):
                response = await self.client.request(
                    method, path, params=params, json=body
                )
                assert response.status_code == 422
