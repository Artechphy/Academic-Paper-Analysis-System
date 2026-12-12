"""Add single-use account setup and session revocation to existing users."""

from alembic import op
import sqlalchemy as sa

revision = "0006_local_account_setup"
down_revision = "0005_polyglot_mongo_render"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("setup_digest", sa.String(64)))
    op.add_column("users", sa.Column("setup_expires_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("auth_revision", sa.Integer(), nullable=False, server_default="0"))


def downgrade():
    op.drop_column("users", "auth_revision")
    op.drop_column("users", "setup_expires_at")
    op.drop_column("users", "setup_digest")
