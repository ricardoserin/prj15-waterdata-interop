"""H4 · Tabla de experimentos del laboratorio de IA (M14)."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ml_experiment",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("app_user.id", ondelete="SET NULL")),
        sa.Column("created_by_username", sa.String(64)),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="completed"),
        sa.Column("dataset_hash", sa.String(64), nullable=False),
        sa.Column("n_rows", sa.Integer(), nullable=False),
        sa.Column("config", postgresql.JSONB(), nullable=False),
        sa.Column("result", postgresql.JSONB()),
        sa.Column("error", sa.Text()),
    )
    op.create_index("ix_ml_experiment_created_at", "ml_experiment", ["created_at"])
    op.create_index("ix_ml_experiment_status", "ml_experiment", ["status"])


def downgrade() -> None:
    op.drop_index("ix_ml_experiment_status", table_name="ml_experiment")
    op.drop_index("ix_ml_experiment_created_at", table_name="ml_experiment")
    op.drop_table("ml_experiment")
