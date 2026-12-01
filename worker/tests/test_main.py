"""Application orchestration with mocked transaction and delivery boundaries."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, nullcontext
from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import pytest
from aio_pika.abc import AbstractIncomingMessage

from api.models import JobStatus
from worker import main
from worker.core import db


def incoming_message(body: bytes, events: list[object]) -> AbstractIncomingMessage:
    @asynccontextmanager
    async def process(*, requeue: bool) -> AsyncIterator[None]:
        events.append(("delivery.enter", requeue))
        try:
            yield
        except BaseException as error:
            events.append(("delivery.exit", type(error)))
            raise
        else:
            events.append(("delivery.exit", None))

    async def reject(*, requeue: bool) -> None:
        events.append(("reject", requeue))

    return cast(
        AbstractIncomingMessage,
        SimpleNamespace(body=body, process=process, reject=reject),
    )


@pytest.fixture
def processing(monkeypatch: pytest.MonkeyPatch):
    state = SimpleNamespace(
        job_id=uuid4(),
        job=SimpleNamespace(status=JobStatus.PENDING),
        events=[],
        fail_at=None,
    )

    @asynccontextmanager
    async def savepoint():
        state.events.append("savepoint.enter")
        try:
            yield
        except BaseException as error:
            state.events.append(("savepoint.exit", type(error)))
            raise
        else:
            state.events.append(("savepoint.exit", None))

    session = SimpleNamespace(begin_nested=savepoint)

    @asynccontextmanager
    async def transaction():
        state.events.append("transaction.enter")
        try:
            yield session
        finally:
            state.events.append("transaction.exit")
        if state.fail_at == "commit":
            raise OSError("commit failed")

    async def lock_job(received_session, job_id):
        assert received_session is session
        assert job_id == state.job_id
        state.events.append("lock")
        if state.fail_at == "lock":
            raise OSError("lock unavailable")
        return state.job

    async def update_job(received_session, job_id, status, *, score=None):
        assert received_session is session
        assert job_id == state.job_id
        state.events.append(("update", status, score))
        if state.fail_at == "completion" and status == JobStatus.DONE:
            raise RuntimeError("completion failed")
        if state.fail_at == "failure" and status == JobStatus.FAILURE:
            raise OSError("failure update unavailable")

    async def delay(seconds):
        state.events.append("delay")
        if state.fail_at == "cancel":
            raise asyncio.CancelledError()

    def calculate_score():
        state.events.append("score")
        if state.fail_at in ("score", "failure"):
            raise RuntimeError("scoring failed")
        return 0.0

    # Exercise the real job_session wrapper while replacing its database boundary.
    monkeypatch.setattr(db, "session_factory", SimpleNamespace(begin=transaction))
    monkeypatch.setattr(main.jobs, "lock_job", lock_job)
    monkeypatch.setattr(main.jobs, "update_job", update_job)
    monkeypatch.setattr(main, "asyncio", SimpleNamespace(sleep=delay))
    monkeypatch.setattr(main, "calculate_score", calculate_score)
    return state


class TestJobProcessing:
    async def test_locks_before_processing_and_passes_zero_score_to_completion(
        self, processing
    ) -> None:
        await main.process_job(processing.job_id)
        assert processing.events == [
            "transaction.enter",
            "lock",
            "savepoint.enter",
            ("update", JobStatus.PROCESSING, None),
            "delay",
            "score",
            ("update", JobStatus.DONE, 0.0),
            ("savepoint.exit", None),
            "transaction.exit",
        ]

    async def test_business_failure_exits_savepoint_before_marking_failure(
        self, processing, subtests: pytest.Subtests
    ) -> None:
        for stage in ("score", "completion"):
            with subtests.test(stage=stage):
                processing.events.clear()
                processing.fail_at = stage
                await main.process_job(processing.job_id)
                events = processing.events
                assert events.index("lock") < events.index("savepoint.enter")
                assert events[-3:] == [
                    ("savepoint.exit", RuntimeError),
                    ("update", JobStatus.FAILURE, None),
                    "transaction.exit",
                ]
                assert events.count(("update", JobStatus.FAILURE, None)) == 1

    async def test_missing_or_terminal_jobs_skip_processing(
        self, processing, subtests: pytest.Subtests
    ) -> None:
        for status in (None, JobStatus.DONE, JobStatus.FAILURE):
            with subtests.test(status=status):
                processing.events.clear()
                processing.job = (
                    None if status is None else SimpleNamespace(status=status)
                )
                await main.process_job(processing.job_id)
                assert processing.events == [
                    "transaction.enter",
                    "lock",
                    "transaction.exit",
                ]

    async def test_infrastructure_failures_propagate_to_the_caller(
        self, processing, subtests: pytest.Subtests
    ) -> None:
        for stage in ("lock", "failure"):
            with subtests.test(stage=stage):
                processing.events.clear()
                processing.fail_at = stage
                with pytest.raises(OSError, match="unavailable"):
                    await main.process_job(processing.job_id)
                assert processing.events[-1] == "transaction.exit"
                if stage == "lock":
                    assert "savepoint.enter" not in processing.events
                else:
                    assert processing.events[-2] == ("update", JobStatus.FAILURE, None)


class TestMessageHandler:
    async def test_delivery_context_closes_after_transaction_exit_and_receives_errors(
        self, processing, subtests: pytest.Subtests
    ) -> None:
        for stage, error_type in (
            (None, None),
            ("commit", OSError),
            ("cancel", asyncio.CancelledError),
        ):
            with subtests.test(stage=stage):
                processing.events.clear()
                processing.fail_at = stage
                message = incoming_message(
                    json.dumps({"job_id": str(processing.job_id)}).encode(),
                    processing.events,
                )
                expected = pytest.raises(error_type) if error_type else nullcontext()
                with expected:
                    await main.handle_message(message)
                assert processing.events[0] == ("delivery.enter", True)
                assert processing.events[-2:] == [
                    "transaction.exit",
                    ("delivery.exit", error_type),
                ]
                assert ("update", JobStatus.FAILURE, None) not in processing.events
                if stage == "cancel":
                    assert ("update", JobStatus.DONE, 0.0) not in processing.events

    async def test_invalid_payloads_are_rejected_without_processing(
        self, monkeypatch: pytest.MonkeyPatch, subtests: pytest.Subtests
    ) -> None:
        async def unexpected_processing(job_id):
            pytest.fail("Invalid messages must not be processed")

        monkeypatch.setattr(main, "process_job", unexpected_processing)
        for body in (b"invalid", b'{"job_id":"bad"}'):
            with subtests.test(body=body):
                events: list[object] = []
                await main.handle_message(incoming_message(body, events))
                assert events == [("reject", False)]


class TestConsumerLoop:
    async def test_continues_after_handler_failure_and_disposes_on_exit(
        self, monkeypatch: pytest.MonkeyPatch, subtests: pytest.Subtests
    ) -> None:
        for fails_on_connect in (False, True):
            with subtests.test(fails_on_connect=fails_on_connect):
                events = []
                queue_declarations: list[tuple[str, bool]] = []
                first, second = object(), object()

                async def messages():
                    yield first
                    yield second

                @asynccontextmanager
                async def iterator():
                    yield messages()

                async def declare_queue(name, *, durable, **kwargs):
                    queue_declarations.append((name, durable))
                    return SimpleNamespace(iterator=iterator)

                async def set_qos(**kwargs):
                    pass

                class Connection:
                    async def __aenter__(self):
                        return self

                    async def __aexit__(self, *exc):
                        events.append("connection.close")

                    async def channel(self):
                        return SimpleNamespace(
                            set_qos=set_qos, declare_queue=declare_queue
                        )

                async def connect(*args, **kwargs):
                    if fails_on_connect:
                        raise OSError("offline")
                    return Connection()

                async def handle_message(message):
                    events.append(message)
                    if message is first:
                        raise RuntimeError("bad delivery")

                async def dispose():
                    events.append("dispose")

                monkeypatch.setattr(main.aio_pika, "connect_robust", connect)
                monkeypatch.setattr(main, "handle_message", handle_message)
                monkeypatch.setattr(main, "engine", SimpleNamespace(dispose=dispose))
                if fails_on_connect:
                    with pytest.raises(OSError, match="offline"):
                        await main.main()
                    assert events == ["dispose"]
                else:
                    await main.main()
                    assert queue_declarations == [("jobs", True)]
                    assert events == [first, second, "connection.close", "dispose"]
