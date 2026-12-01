from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from api.models import Job, JobStatus


async def lock_job(session: AsyncSession, job_id: UUID) -> Job | None:
    """Wait for competing workers; the caller's transaction owns the row lock."""
    return await session.scalar(select(Job).where(Job.id == job_id).with_for_update())


async def update_job(
    session: AsyncSession,
    job_id: UUID,
    status: JobStatus,
    *,
    score: float | None = None,
) -> None:
    """Update within the existing transaction without releasing its row lock."""
    finished_at = (
        datetime.now(UTC) if status in (JobStatus.DONE, JobStatus.FAILURE) else None
    )
    statement = (
        update(Job)
        .where(Job.id == job_id)
        .values(status=status, finished_at=finished_at)
    )
    if score is not None:
        statement = statement.values(score=score)
    await session.execute(statement)
