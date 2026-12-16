"""Add nullable pointers to immutable document storage."""

from alembic import op
import sqlalchemy as sa

revision = "0005_polyglot_mongo_render"
down_revision = "0004_s0_platform_core"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("papers", sa.Column("ir_doc_id", sa.String(96), nullable=True))
    op.add_column("paper_versions", sa.Column("artifact_doc_id", sa.String(96), nullable=True))
    op.add_column("paper_versions", sa.Column("render_doc_id", sa.String(96), nullable=True))


def downgrade():
    op.drop_column("paper_versions", "render_doc_id")
    op.drop_column("paper_versions", "artifact_doc_id")
    op.drop_column("papers", "ir_doc_id")
