import asyncio
import logging
from uuid import UUID

import aio_pika
from aio_pika.abc import AbstractIncomingMessage
from pydantic import BaseModel, ValidationError

from api.models import JobStatus
from worker.core.db import engine, job_session
from worker.core.settings import settings
from worker.crud import jobs
from worker.score import calculate_score

logger = logging.getLogger(__name__)


class JobMessage(BaseModel):
    job_id: UUID


async def process_job(job_id: UUID) -> None:
    async with job_session() as session:
        job = await jobs.lock_job(session, job_id)
        if job is None:
            logger.warning("Ignoring message for missing job %s", job_id)
            return
        if job.status in (JobStatus.DONE, JobStatus.FAILURE):
            return

        try:
            # Acquire the lock BEFORE the savepoint so it survives its rollback.
            # A failed SQL statement can then roll back without losing the lock.
            async with session.begin_nested():
                await jobs.update_job(session, job_id, JobStatus.PROCESSING)
                await asyncio.sleep(2)
                score = calculate_score()
                await jobs.update_job(session, job_id, JobStatus.DONE, score=score)
        except Exception:
            logger.exception("Processing failed for job %s", job_id)
            await jobs.update_job(session, job_id, JobStatus.FAILURE)


async def handle_message(message: AbstractIncomingMessage) -> None:
    try:
        payload = JobMessage.model_validate_json(message.body)
    except ValidationError:
        logger.warning("Rejecting invalid job message", exc_info=True)
        await message.reject(requeue=False)
        return

    # Acknowledge only after the DB transaction commits. Infrastructure errors
    # and cancellation roll back the transaction and leave the job retryable.
    async with message.process(requeue=True):
        await process_job(payload.job_id)


async def main() -> None:
    try:
        connection = await aio_pika.connect_robust(
            str(settings.rabbitmq_url), timeout=10
        )
        async with connection:
            channel = await connection.channel()
            await channel.set_qos(prefetch_count=1)
            queue = await channel.declare_queue("jobs", durable=True, timeout=10)
            async with queue.iterator() as messages:
                async for message in messages:
                    try:
                        await handle_message(message)
                    except Exception:
                        logger.exception("Message handling failed; delivery requeued")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
