"""H2 · ruta del archivo original en la carga (M03)."""

from alembic import op
import sqlalchemy as sa

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ingest_batch", sa.Column("stored_path", sa.String(500)))


def downgrade() -> None:
    op.drop_column("ingest_batch", "stored_path")
