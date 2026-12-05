"""F7 · trabajos de optimización Optuna en segundo plano."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "optimization_job",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", sa.String(64)),
        sa.Column("status", sa.String(16), nullable=False, server_default="running"),
        sa.Column("config", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("result", postgresql.JSONB()),
        sa.Column("error", sa.Text()),
        sa.Column("progress_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("progress_current", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_optimization_job_created_at", "optimization_job", ["created_at"])
    op.create_index("ix_optimization_job_status", "optimization_job", ["status"])


def downgrade() -> None:
    op.drop_index("ix_optimization_job_status", table_name="optimization_job")
    op.drop_index("ix_optimization_job_created_at", table_name="optimization_job")
    op.drop_table("optimization_job")
