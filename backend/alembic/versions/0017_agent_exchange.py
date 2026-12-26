"""Records exchanged with local agents: imported drafts, constraints for agents, and AI-assistance marks."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0017_agent_exchange"
down_revision = "0016_detection_optional"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "comment_imports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("paper_workspaces.id"), nullable=False),
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("paper_versions.id"), nullable=False),
        sa.Column("mentor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("sha256", sa.CHAR(64), nullable=False),
        sa.Column("format", sa.String(32), nullable=False),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("item_count >= 1", name="ck_comment_imports_item_count"),
    )
    op.create_index("ix_comment_imports_workspace_id", "comment_imports", ["workspace_id"])
    op.create_table(
        "comment_drafts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("import_id", sa.Uuid(), sa.ForeignKey("comment_imports.id"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("reply_to_issue_id", sa.Uuid(), sa.ForeignKey("issues.id")),
        sa.Column("anchor", JSONB(none_as_null=True)),
        sa.Column("locate_status", sa.String(16)),
        sa.Column("title", sa.Text()),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("category", sa.Text()),
        sa.Column("review_status", sa.String(16), server_default="pending", nullable=False),
        sa.Column("issue_id", sa.Uuid(), sa.ForeignKey("issues.id")),
        sa.Column("event_id", sa.Integer(), sa.ForeignKey("issue_events.id")),
        sa.Column("reviewed_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("import_id", "seq", name="uq_comment_drafts_import_seq"),
        sa.UniqueConstraint("issue_id", name="uq_comment_drafts_issue"),
        sa.UniqueConstraint("event_id", name="uq_comment_drafts_event"),
        sa.CheckConstraint(
            "(reply_to_issue_id IS NULL AND anchor IS NOT NULL AND locate_status IS NOT NULL"
            " AND title IS NOT NULL AND category IS NOT NULL) OR "
            "(reply_to_issue_id IS NOT NULL AND anchor IS NULL AND locate_status IS NULL"
            " AND title IS NULL AND category IS NULL)", name="ck_comment_drafts_kind"),
        sa.CheckConstraint("locate_status IS NULL OR locate_status IN ('located','unlocated')",
                           name="ck_comment_drafts_locate_status"),
        sa.CheckConstraint("review_status IN ('pending','approved','rejected')", name="ck_comment_drafts_review_status"),
        sa.CheckConstraint(
            "(review_status = 'approved' AND (issue_id IS NULL) <> (event_id IS NULL)) OR "
            "(review_status <> 'approved' AND issue_id IS NULL AND event_id IS NULL)",
            name="ck_comment_drafts_approved_result"),
        sa.CheckConstraint(
            "(issue_id IS NULL OR reply_to_issue_id IS NULL) AND (event_id IS NULL OR reply_to_issue_id IS NOT NULL)",
            name="ck_comment_drafts_result_kind"),
    )
    op.execute("""
    CREATE FUNCTION protect_comment_import() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'comment imports are append-only' USING ERRCODE='55000';
    END $$;
    CREATE TRIGGER protect_comment_import BEFORE UPDATE OR DELETE ON comment_imports
        FOR EACH ROW EXECUTE FUNCTION protect_comment_import();
    """)
    op.add_column("issues", sa.Column("ai_assisted", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("issue_events", sa.Column("ai_assisted", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("issue_events", sa.Column("resolution", sa.Text()))
    op.create_check_constraint(
        "ck_issue_events_resolution", "issue_events",
        "resolution IS NULL OR (action = 'respond' AND resolution IN ('changed','not_changed'))")
    op.add_column("paper_versions", sa.Column("ai_assisted", sa.Boolean()))
    op.add_column("final_reviews", sa.Column("ai_assisted", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("rule_sets", sa.Column("agent_constraints", sa.Text(), server_default="", nullable=False))
    op.add_column("spec_snapshots", sa.Column("agent_constraints", sa.Text(), server_default="", nullable=False))
    op.add_column("spec_snapshots", sa.Column("constraints_confirmed_by", sa.Uuid(), sa.ForeignKey("users.id")))
    op.add_column("spec_snapshots", sa.Column("constraints_confirmed_at", sa.DateTime(timezone=True)))


def downgrade():
    op.execute("""
    LOCK TABLE comment_imports, issue_events, rule_sets, spec_snapshots IN SHARE ROW EXCLUSIVE MODE;
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM comment_imports)
           OR EXISTS (SELECT 1 FROM issue_events WHERE action IN ('respond','return'))
           OR EXISTS (SELECT 1 FROM rule_sets WHERE agent_constraints <> '')
           OR EXISTS (SELECT 1 FROM spec_snapshots WHERE constraints_confirmed_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Cannot downgrade 0017: imports, responses or agent constraints exist'
                USING ERRCODE='55000';
        END IF;
    END $$;
    """)
    for column in ("constraints_confirmed_at", "constraints_confirmed_by", "agent_constraints"):
        op.drop_column("spec_snapshots", column)
    op.drop_column("rule_sets", "agent_constraints")
    op.drop_column("final_reviews", "ai_assisted")
    op.drop_column("paper_versions", "ai_assisted")
    op.drop_constraint("ck_issue_events_resolution", "issue_events", type_="check")
    op.drop_column("issue_events", "resolution")
    op.drop_column("issue_events", "ai_assisted")
    op.drop_column("issues", "ai_assisted")
    op.drop_table("comment_drafts")
    op.drop_table("comment_imports")
    op.execute("DROP FUNCTION protect_comment_import()")
