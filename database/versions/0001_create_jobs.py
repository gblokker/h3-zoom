"""Create jobs and the job status enum.

Revision ID: 0001
Revises:
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("original_data", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("pending", "failure", "processing", "done", name="job_status"),
            server_default="pending",
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_jobs"),
    )


def downgrade() -> None:
    op.drop_table("jobs")
    postgresql.ENUM(name="job_status").drop(op.get_bind())
