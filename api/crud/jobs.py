from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.models import Job


async def get_jobs(session: AsyncSession, *, limit: int, offset: int) -> list[Job]:
    result = await session.scalars(
        select(Job).order_by(Job.created_at, Job.id).offset(offset).limit(limit)
    )
    return list(result)


async def get_job(session: AsyncSession, unique_id: UUID) -> Job | None:
    return await session.get(Job, unique_id)
