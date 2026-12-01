from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import Enum, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from api.models.base import Base


class JobStatus(StrEnum):
    PENDING = "pending"
    FAILURE = "failure"
    PROCESSING = "processing"
    DONE = "done"


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid4, server_default=text("gen_random_uuid()")
    )
    original_data: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        Enum(
            JobStatus,
            name="job_status",
            values_callable=lambda statuses: [status.value for status in statuses],
            validate_strings=True,
        ),
        nullable=False,
        default=JobStatus.PENDING,
        server_default=JobStatus.PENDING.value,
    )
