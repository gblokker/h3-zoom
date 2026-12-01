from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.models import Job, JobStatus


async def create_job(session: AsyncSession, *, original_data: str) -> Job:
    job = Job(original_data=original_data, status=JobStatus.PENDING)
    session.add(job)
    await session.commit()
    return job


async def get_jobs(session: AsyncSession, *, limit: int, offset: int) -> list[Job]:
    result = await session.scalars(
        select(Job)
        .order_by(Job.created_at.desc(), Job.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return list(result)


async def get_job(session: AsyncSession, unique_id: UUID) -> Job | None:
    return await session.get(Job, unique_id)
