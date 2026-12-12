"""Service routes: optional rewrite of root-relative paths in HTML pages."""

from alembic import op
import sqlalchemy as sa

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("service_routes", sa.Column("rewrite_paths", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("service_routes", "rewrite_paths")
