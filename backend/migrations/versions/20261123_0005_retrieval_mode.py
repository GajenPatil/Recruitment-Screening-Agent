"""Record the retrieval mode used by each screening run.

Revision ID: 20261123_0005
Revises: 20261123_0004
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261123_0005"
down_revision: str | None = "20261123_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "screening_runs",
        sa.Column("retrieval_mode", sa.String(length=30), nullable=False, server_default="pending"),
    )


def downgrade() -> None:
    op.drop_column("screening_runs", "retrieval_mode")
