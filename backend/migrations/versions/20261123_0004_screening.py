"""Create screening, ranking and human disposition records."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261123_0004"
down_revision: str | None = "20261123_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    run_status = postgresql.ENUM(
        "CREATED",
        "PROCESSING",
        "COMPLETED",
        "PARTIAL",
        "FAILED",
        name="screeningrunstatus",
        create_type=False,
    )
    candidate_status = postgresql.ENUM(
        "PENDING",
        "PROCESSING",
        "COMPLETED",
        "NEEDS_HUMAN_REVIEW",
        "FAILED",
        name="candidatescreeningstatus",
        create_type=False,
    )
    decision = postgresql.ENUM(
        "SHORTLISTED",
        "HOLD",
        "REJECTED",
        "HIRED",
        name="hiringdecision",
        create_type=False,
    )
    for value in (run_status, candidate_status, decision):
        value.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "screening_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("rubric_id", sa.Uuid(), sa.ForeignKey("rubric_versions.id"), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", run_status, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )
    op.create_index("ix_screening_runs_job_id", "screening_runs", ["job_id"])
    op.create_index("ix_screening_runs_status", "screening_runs", ["status"])
    op.create_table(
        "candidate_screenings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("screening_runs.id"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), sa.ForeignKey("candidates.id"), nullable=False),
        sa.Column("status", candidate_status, nullable=False),
        sa.Column("total_score", sa.Numeric(5, 2), nullable=True),
        sa.Column("criterion_scores_json", sa.JSON(), nullable=False),
        sa.Column("reviewer_findings_json", sa.JSON(), nullable=False),
        sa.UniqueConstraint("run_id", "candidate_id", name="uq_run_candidate"),
    )
    op.create_index("ix_candidate_screenings_run_id", "candidate_screenings", ["run_id"])
    op.create_index(
        "ix_candidate_screenings_candidate_id", "candidate_screenings", ["candidate_id"]
    )
    op.create_index("ix_candidate_screenings_status", "candidate_screenings", ["status"])
    op.create_table(
        "candidate_dispositions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), sa.ForeignKey("candidates.id"), nullable=False),
        sa.Column("decision", decision, nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("decided_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.UniqueConstraint("job_id", "candidate_id", name="uq_job_candidate"),
    )
    op.create_index("ix_candidate_dispositions_job_id", "candidate_dispositions", ["job_id"])
    op.create_index(
        "ix_candidate_dispositions_candidate_id", "candidate_dispositions", ["candidate_id"]
    )
    op.create_table(
        "interview_question_sets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), sa.ForeignKey("candidates.id"), nullable=False),
        sa.Column("questions_json", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("interview_question_sets")
    op.drop_table("candidate_dispositions")
    op.drop_table("candidate_screenings")
    op.drop_table("screening_runs")
    for name in ("hiringdecision", "candidatescreeningstatus", "screeningrunstatus"):
        postgresql.ENUM(name=name).drop(op.get_bind(), checkfirst=True)
