"""H2 · Cargas de archivo y trazabilidad (M03)."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ingest_batch",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("app_user.id", ondelete="SET NULL")),
        sa.Column("created_by_username", sa.String(64)),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("source.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("dataset_id", sa.Integer(), sa.ForeignKey("dataset.id", ondelete="SET NULL")),
        sa.Column("version_id", sa.Integer(), sa.ForeignKey("dataset_version.id", ondelete="SET NULL")),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("file_format", sa.String(12), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("rows_received", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_loaded", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_rejected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="completed"),
        sa.Column("mapping", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("findings", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("notes", sa.Text()),
        sa.Column("error", sa.Text()),
    )
    op.create_index("ix_ingest_batch_created_at", "ingest_batch", ["created_at"])
    op.create_index("ix_ingest_batch_checksum", "ingest_batch", ["checksum"])
    op.create_index("ix_ingest_batch_status", "ingest_batch", ["status"])


def downgrade() -> None:
    op.drop_index("ix_ingest_batch_status", table_name="ingest_batch")
    op.drop_index("ix_ingest_batch_checksum", table_name="ingest_batch")
    op.drop_index("ix_ingest_batch_created_at", table_name="ingest_batch")
    op.drop_table("ingest_batch")
