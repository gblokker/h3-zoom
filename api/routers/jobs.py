from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query

from api.core.db import SessionDep
from api.crud import jobs as crud
from api.schemas.jobs import GetJobs, Jobs

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/all", response_model=GetJobs)
async def read_jobs(
    db: SessionDep,
    offset: Annotated[int, Query(ge=0, description="Number of jobs to skip.")] = 0,
    limit: Annotated[int, Query(ge=1, le=100, description="Maximum jobs to return.")] = 50,
) -> GetJobs:
    jobs = await crud.get_jobs(db, limit=limit, offset=offset)
    return GetJobs(jobs=[Jobs.model_validate(job) for job in jobs])


@router.get("/{unique_id}", response_model=Jobs)
async def read_job(unique_id: UUID, db: SessionDep) -> Jobs:
    job = await crud.get_job(db, unique_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return Jobs.model_validate(job)
