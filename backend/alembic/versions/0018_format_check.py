"""Format check results, and what a mentor checked in each batch."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0018_format_check"
down_revision = "0017_agent_exchange"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "format_check_results",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("paper_versions.id"), nullable=False),
        sa.Column("file_sha256", sa.CHAR(64), nullable=False),
        sa.Column("checker_version", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("items", JSONB(none_as_null=True)),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("version_id", "checker_version", name="uq_format_check_results_version_checker"),
        sa.CheckConstraint("status IN ('running','completed','failed')", name="ck_format_check_results_status"),
        sa.CheckConstraint("(status = 'completed') = (items IS NOT NULL)", name="ck_format_check_results_items"),
        sa.CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name="ck_format_check_results_error"),
    )
    op.create_table(
        "format_check_batches",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("paper_tasks.id"), nullable=False),
        sa.Column("mentor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("checker_version", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_format_check_batches_task_mentor", "format_check_batches", ["task_id", "mentor_id", "created_at"])
    op.create_table(
        "format_check_batch_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("batch_id", sa.Uuid(), sa.ForeignKey("format_check_batches.id"), nullable=False),
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("paper_workspaces.id")),
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("paper_versions.id")),
        sa.Column("submission_id", sa.Uuid(), sa.ForeignKey("formal_submissions.id")),
        sa.Column("mode", sa.String(8)),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("result_id", sa.Uuid(), sa.ForeignKey("format_check_results.id")),
        sa.UniqueConstraint("batch_id", "student_id", name="uq_format_check_batch_items_student"),
        sa.CheckConstraint("mode IS NULL OR mode IN ('draft','final')", name="ck_format_check_batch_items_mode"),
        sa.CheckConstraint("outcome IN ('pending','checked','uncheckable','no_paper')",
                           name="ck_format_check_batch_items_outcome"),
        sa.CheckConstraint("coalesce(mode = 'final', false) = (submission_id IS NOT NULL)",
                           name="ck_format_check_batch_items_final"),
        sa.CheckConstraint("(outcome = 'checked') = (result_id IS NOT NULL)", name="ck_format_check_batch_items_result"),
    )
    op.create_index("ix_format_check_batch_items_version_id", "format_check_batch_items", ["version_id"])
    op.execute("""
    CREATE FUNCTION protect_format_check() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'finished format checks and batches cannot be changed' USING ERRCODE='55000';
    END $$;
    CREATE TRIGGER protect_format_check_result BEFORE UPDATE OR DELETE ON format_check_results
        FOR EACH ROW WHEN (OLD.status = 'completed') EXECUTE FUNCTION protect_format_check();
    CREATE TRIGGER protect_format_check_batch BEFORE UPDATE OR DELETE ON format_check_batches
        FOR EACH ROW EXECUTE FUNCTION protect_format_check();
    """)


def downgrade():
    # Results can be worked out again from the original files. Only the record of batches is lost.
    op.drop_table("format_check_batch_items")
    op.drop_table("format_check_batches")
    op.drop_table("format_check_results")
    op.execute("DROP FUNCTION protect_format_check()")
