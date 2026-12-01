from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from api.models import JobStatus


class Jobs(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    unique_id: UUID = Field(validation_alias="id")
    original_data: str
    status: JobStatus
    created_at: datetime
    finished_at: datetime | None


class GetJobs(BaseModel):
    jobs: list[Jobs]
