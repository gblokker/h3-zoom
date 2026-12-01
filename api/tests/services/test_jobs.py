"""Test the application's publishing policy using pytest-managed doubles."""

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from aio_pika import DeliveryMode
from aio_pika.exceptions import AMQPException

from api.services import jobs


@pytest.fixture
def broker(monkeypatch: pytest.MonkeyPatch):
    def configure(stage=None, error=None):
        state = SimpleNamespace(
            events=[], channel_options=None, declaration=None, publication=None
        )

        async def declare_queue(name, **options):
            state.events.append("declare")
            state.declaration = (name, options)
            if stage == "declare":
                raise error

        async def publish(message, **options):
            state.events.append("publish")
            state.publication = (message, options)
            if stage == "publish":
                raise error

        class Connection:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                state.events.append("close")

            async def channel(self, **options):
                state.events.append("channel")
                state.channel_options = options
                return SimpleNamespace(
                    declare_queue=declare_queue,
                    default_exchange=SimpleNamespace(publish=publish),
                )

        async def connect(*args, **kwargs):
            state.events.append("connect")
            if stage == "connect":
                raise error
            return Connection()

        monkeypatch.setattr(jobs.aio_pika, "connect_robust", connect)
        return state

    return configure


class TestJobPublisher:
    async def test_publishes_the_job_reference_with_delivery_safeguards(
        self, broker
    ) -> None:
        state = broker()
        job_id = uuid4()
        await jobs.publish_job(job_id)
        assert state.events == ["connect", "channel", "declare", "publish", "close"]
        assert state.channel_options == {
            "publisher_confirms": True,
            "on_return_raises": True,
        }
        name, declaration = state.declaration
        assert name == "jobs"
        assert declaration["durable"] is True
        message, options = state.publication
        assert json.loads(message.body) == {"job_id": str(job_id)}
        assert message.content_type == "application/json"
        assert message.delivery_mode == DeliveryMode.PERSISTENT
        assert message.message_id == str(job_id)
        assert options["routing_key"] == "jobs"
        assert options["mandatory"] is True

    async def test_broker_errors_are_wrapped_and_open_connections_are_closed(
        self, broker, subtests: pytest.Subtests
    ) -> None:
        for stage, error in (
            ("connect", OSError("offline")),
            ("declare", AMQPException("declaration failed")),
            ("publish", AMQPException("publish failed")),
            ("publish", TimeoutError("unconfirmed")),
        ):
            with subtests.test(stage=stage, error=type(error).__name__):
                state = broker(stage, error)
                with pytest.raises(jobs.JobPublishError) as raised:
                    await jobs.publish_job(uuid4())
                assert raised.value.__cause__ is error
                if stage == "connect":
                    assert state.events == ["connect"]
                else:
                    assert state.events[-1] == "close"
                if stage != "publish":
                    assert "publish" not in state.events
