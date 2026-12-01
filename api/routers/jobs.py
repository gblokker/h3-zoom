from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query

from api.core.db import SessionDep
from api.crud import jobs as crud
from api.schemas.jobs import Job, JobCreate, Jobs
from api.services.jobs import JobPublishError, publish_job

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("", response_model=Job, status_code=201)
async def create_job(data: JobCreate, db: SessionDep) -> Job:
    """Commit a pending job, then publish it to RabbitMQ.

    Atomicity is not guaranteed between the database and RabbitMQ. The outbox
    pattern is intentionally avoided to keep complexity down: a publish failure
    or process crash can leave a pending job without a queued message.
    """
    job = await crud.create_job(db, original_data=data.original_data)
    try:
        await publish_job(job.id)
    except JobPublishError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Job saved as pending, but queue delivery could not be confirmed",
                "unique_id": str(job.id),
            },
        ) from exc
    return Job.model_validate(job)


@router.get("/all", response_model=Jobs)
async def read_jobs(
    db: SessionDep,
    offset: Annotated[int, Query(ge=0, description="Number of jobs to skip.")] = 0,
    limit: Annotated[
        int, Query(ge=1, le=100, description="Maximum jobs to return.")
    ] = 50,
) -> Jobs:
    jobs = await crud.get_jobs(db, limit=limit, offset=offset)
    return Jobs(jobs=[Job.model_validate(job) for job in jobs])


@router.get("/{unique_id}", response_model=Job)
async def read_job(unique_id: UUID, db: SessionDep) -> Job:
    job = await crud.get_job(db, unique_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return Job.model_validate(job)
