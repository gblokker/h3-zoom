import json
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from aio_pika import DeliveryMode
from aio_pika.exceptions import AMQPException

from api.services.jobs import JobPublishError, publish_job


class JobPublisherTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.connection = AsyncMock()
        self.channel = self.connection.channel.return_value
        self.connect = AsyncMock(return_value=self.connection)
        patcher = patch("api.services.jobs.aio_pika.connect_robust", self.connect)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_declares_durable_queue_before_publishing_persistent_reference(
        self,
    ) -> None:
        job_id = uuid4()

        async def verify_queue_declared(*args, **kwargs):
            self.channel.declare_queue.assert_awaited_once_with(
                "jobs", durable=True, timeout=10
            )

        publish = self.channel.default_exchange.publish
        publish.side_effect = verify_queue_declared
        await publish_job(job_id)

        self.connection.channel.assert_awaited_once_with(
            publisher_confirms=True, on_return_raises=True
        )
        publish.assert_awaited_once()
        message = publish.call_args.args[0]
        self.assertEqual(json.loads(message.body), {"job_id": str(job_id)})
        self.assertEqual(message.content_type, "application/json")
        self.assertEqual(message.delivery_mode, DeliveryMode.PERSISTENT)
        self.assertEqual(message.message_id, str(job_id))
        self.assertEqual(
            publish.call_args.kwargs,
            {"routing_key": "jobs", "mandatory": True, "timeout": 10},
        )
        self.connection.__aexit__.assert_awaited_once()

    async def test_connection_failure_is_wrapped(self) -> None:
        self.connect.side_effect = OSError("broker unavailable")
        with self.assertRaises(JobPublishError):
            await publish_job(uuid4())
        self.connection.channel.assert_not_awaited()

    async def test_queue_failure_prevents_publication_and_closes_connection(
        self,
    ) -> None:
        self.channel.declare_queue.side_effect = AMQPException("queue unavailable")
        with self.assertRaises(JobPublishError):
            await publish_job(uuid4())
        self.channel.default_exchange.publish.assert_not_awaited()
        self.connection.__aexit__.assert_awaited_once()

    async def test_publish_failure_is_wrapped_and_closes_connection(self) -> None:
        for error in (
            AMQPException("publish rejected"),
            TimeoutError("confirmation timed out"),
        ):
            with self.subTest(error=error):
                self.connection.reset_mock()
                self.channel.default_exchange.publish.side_effect = error
                with self.assertRaises(JobPublishError):
                    await publish_job(uuid4())
                self.connection.__aexit__.assert_awaited_once()
