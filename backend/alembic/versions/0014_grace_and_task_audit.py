"""Per-student overdue grace grants and immutable task lifecycle audit logs."""
from alembic import op

revision = "0014_grace_and_task_audit"
down_revision = "0013_spec_upgrades"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE submission_grace_grants (
        id UUID NOT NULL,
        task_id UUID NOT NULL,
        workspace_id UUID,
        student_id UUID NOT NULL,
        granted_by UUID NOT NULL,
        expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
        reason TEXT NOT NULL,
        revoked_at TIMESTAMP WITH TIME ZONE,
        revoked_by UUID,
        consumed_submission_id UUID,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(task_id) REFERENCES paper_tasks (id),
        FOREIGN KEY(workspace_id) REFERENCES paper_workspaces (id),
        FOREIGN KEY(student_id) REFERENCES users (id),
        FOREIGN KEY(granted_by) REFERENCES users (id),
        FOREIGN KEY(revoked_by) REFERENCES users (id),
        FOREIGN KEY(consumed_submission_id) REFERENCES formal_submissions (id)
    )
    """)
    op.execute("CREATE INDEX ix_grace_grants_task_student ON submission_grace_grants (task_id, student_id)")
    op.execute("""
    CREATE FUNCTION reject_grace_grant_delete() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'grace grant audit record cannot be deleted' USING ERRCODE='23514';
    END $$
    """)
    op.execute("""
    CREATE TRIGGER no_delete_grace_grants BEFORE DELETE ON submission_grace_grants
    FOR EACH ROW EXECUTE FUNCTION reject_grace_grant_delete()
    """)

    op.execute("""
    CREATE TABLE task_audit_logs (
        id UUID NOT NULL,
        task_id UUID NOT NULL,
        actor_id UUID NOT NULL,
        action VARCHAR(32) NOT NULL,
        target_student_id UUID,
        reason TEXT DEFAULT '' NOT NULL,
        details JSONB DEFAULT '{}'::jsonb NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_task_audit_action CHECK (action IN (
            'extend_deadline', 'close', 'complete', 'archive', 'reopen',
            'grant_grace', 'revoke_grace', 'spec_upgrade'
        )),
        FOREIGN KEY(task_id) REFERENCES paper_tasks (id),
        FOREIGN KEY(actor_id) REFERENCES users (id),
        FOREIGN KEY(target_student_id) REFERENCES users (id)
    )
    """)
    op.execute("CREATE INDEX ix_task_audit_logs_task_id ON task_audit_logs (task_id)")
    op.execute("""
    CREATE FUNCTION reject_task_audit_changes() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'task audit log is immutable' USING ERRCODE='23514';
    END $$
    """)
    op.execute("""
    CREATE TRIGGER immutable_task_audit_logs BEFORE UPDATE OR DELETE ON task_audit_logs
    FOR EACH ROW EXECUTE FUNCTION reject_task_audit_changes()
    """)


def downgrade():
    op.execute("""
    DO $$ BEGIN
        IF EXISTS (SELECT FROM submission_grace_grants) OR EXISTS (SELECT FROM task_audit_logs) THEN
            RAISE EXCEPTION 'Cannot downgrade: grace grant or task audit history exists';
        END IF;
    END $$
    """)
    op.drop_table("task_audit_logs")
    op.execute("DROP FUNCTION reject_task_audit_changes()")
    op.drop_table("submission_grace_grants")
    op.execute("DROP FUNCTION reject_grace_grant_delete()")
