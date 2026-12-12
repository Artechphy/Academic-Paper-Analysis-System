"""Retain ended teaching relationships independently of current access."""

from alembic import op
import sqlalchemy as sa

revision = "0007_guidance_history"
down_revision = "0006_local_account_setup"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "guidance_history",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("paper_workspaces.id"), nullable=False),
        sa.Column("class_id", sa.Uuid(), sa.ForeignKey("class_groups.id"), nullable=False),
        sa.Column("mentor_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("reviewer_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("removed_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_guidance_history_workspace_id", "guidance_history", ["workspace_id"])


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM guidance_history) THEN
                RAISE EXCEPTION 'Cannot downgrade: guidance history exists';
            END IF;
        END $$;
    """)
    op.drop_table("guidance_history")
