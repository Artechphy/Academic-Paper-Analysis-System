"""Immutable task spec upgrade audit log."""
from alembic import op

revision = "0013_spec_upgrades"
down_revision = "0012_reviews"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE task_spec_upgrades (
        id UUID NOT NULL,
        task_id UUID NOT NULL,
        previous_snapshot_id UUID NOT NULL,
        new_snapshot_id UUID NOT NULL,
        summary TEXT DEFAULT '' NOT NULL,
        diff_payload JSONB DEFAULT '{}'::jsonb NOT NULL,
        upgraded_by UUID NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(task_id) REFERENCES paper_tasks (id),
        FOREIGN KEY(previous_snapshot_id) REFERENCES spec_snapshots (id),
        FOREIGN KEY(new_snapshot_id) REFERENCES spec_snapshots (id),
        FOREIGN KEY(upgraded_by) REFERENCES users (id)
    )
    """)
    op.execute("CREATE INDEX ix_task_spec_upgrades_task_id ON task_spec_upgrades (task_id)")
    op.execute("""
    CREATE FUNCTION reject_spec_upgrade_changes() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'task spec upgrade record is immutable' USING ERRCODE='23514';
    END $$
    """)
    op.execute("""
    CREATE TRIGGER immutable_task_spec_upgrades BEFORE UPDATE OR DELETE ON task_spec_upgrades
    FOR EACH ROW EXECUTE FUNCTION reject_spec_upgrade_changes()
    """)


def downgrade():
    op.execute("""
    DO $$ BEGIN
        IF EXISTS (SELECT FROM task_spec_upgrades) THEN
            RAISE EXCEPTION 'Cannot downgrade: task spec upgrade history exists';
        END IF;
    END $$
    """)
    op.drop_table("task_spec_upgrades")
    op.execute("DROP FUNCTION reject_spec_upgrade_changes()")
