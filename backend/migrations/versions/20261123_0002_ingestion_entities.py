"""Create jobs, upload batches, resume documents and candidates."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261123_0002"
down_revision: str | None = "20261123_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    batch_status = postgresql.ENUM(
        "CREATED",
        "READY",
        "PROCESSING",
        "COMPLETED",
        "PARTIAL",
        "FAILED",
        name="uploadbatchstatus",
        create_type=False,
    )
    document_status = postgresql.ENUM(
        "STORED",
        "PROCESSING",
        "EXTRACTED",
        "NEEDS_REVIEW",
        "FAILED",
        name="resumedocumentstatus",
        create_type=False,
    )
    batch_status.create(op.get_bind(), checkfirst=True)
    document_status.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "upload_batches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("status", batch_status, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_upload_batches_job_id", "upload_batches", ["job_id"])
    op.create_index("ix_upload_batches_status", "upload_batches", ["status"])
    op.create_table(
        "resume_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("storage_key", sa.String(500), nullable=False),
        sa.Column("media_type", sa.String(100), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("status", document_status, nullable=False),
        sa.Column("extracted_markdown", sa.Text(), nullable=True),
        sa.Column("extraction_json", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["batch_id"], ["upload_batches.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key"),
    )
    op.create_index("ix_resume_documents_batch_id", "resume_documents", ["batch_id"])
    op.create_index("ix_resume_documents_status", "resume_documents", ["status"])
    op.create_index(
        "ix_resume_documents_batch_sha", "resume_documents", ["batch_id", "sha256"], unique=True
    )
    op.create_table(
        "candidates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("profile_json", sa.JSON(), nullable=False),
        sa.Column("requires_human_review", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["document_id"], ["resume_documents.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_candidates_document_id", "candidates", ["document_id"], unique=True)


def downgrade() -> None:
    op.drop_table("candidates")
    op.drop_table("resume_documents")
    op.drop_table("upload_batches")
    op.drop_table("jobs")
    postgresql.ENUM(name="resumedocumentstatus").drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name="uploadbatchstatus").drop(op.get_bind(), checkfirst=True)
