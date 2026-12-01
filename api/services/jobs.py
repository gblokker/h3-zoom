import json
from uuid import UUID

import aio_pika
from aio_pika.exceptions import AMQPException

from api.core.settings import settings


class JobPublishError(Exception):
    """The broker did not confirm that the job message was published."""


async def publish_job(job_id: UUID) -> None:
    """Ensure the jobs queue exists and publish a persistent job reference."""
    try:
        connection = await aio_pika.connect_robust(
            str(settings.rabbitmq_url), timeout=10
        )
        async with connection:
            channel = await connection.channel(
                publisher_confirms=True, on_return_raises=True
            )
            # Declaration checks the queue and creates it if it does not exist.
            await channel.declare_queue("jobs", durable=True, timeout=10)
            await channel.default_exchange.publish(
                aio_pika.Message(
                    body=json.dumps({"job_id": str(job_id)}).encode(),
                    content_type="application/json",
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                    message_id=str(job_id),
                ),
                routing_key="jobs",
                mandatory=True,
                timeout=10,
            )
    except (AMQPException, OSError, TimeoutError) as exc:
        raise JobPublishError("Could not publish job to RabbitMQ") from exc
