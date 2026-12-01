from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from api.models import Job, JobStatus


async def lock_job(session: AsyncSession, job_id: UUID) -> Job | None:
    """Wait for competing workers; the caller's transaction owns the row lock."""
    return await session.scalar(select(Job).where(Job.id == job_id).with_for_update())


async def set_status(session: AsyncSession, job_id: UUID, status: JobStatus) -> None:
    """Update within the existing transaction without releasing its row lock."""
    finished_at = (
        datetime.now(timezone.utc)
        if status in (JobStatus.DONE, JobStatus.FAILURE)
        else None
    )
    await session.execute(
        update(Job).where(Job.id == job_id).values(status=status, finished_at=finished_at)
    )
