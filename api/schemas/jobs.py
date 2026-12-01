from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from api.models import JobStatus


class JobCreate(BaseModel):
    original_data: str


class Job(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    unique_id: UUID = Field(validation_alias="id")
    original_data: str
    status: JobStatus
    score: float | None
    created_at: datetime
    finished_at: datetime | None


class Jobs(BaseModel):
    jobs: list[Job]
