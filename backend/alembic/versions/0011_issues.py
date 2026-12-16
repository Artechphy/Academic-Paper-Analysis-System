"""Workspace issue identity and append-only verification and discussion history."""
from alembic import op

revision = "0011_issues"
down_revision = "0010_task_materials"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE issues (
        id UUID NOT NULL,
        workspace_id UUID NOT NULL,
        source VARCHAR(12) NOT NULL,
        automatic_key TEXT,
        rule_code TEXT,
        title TEXT NOT NULL,
        body TEXT NOT NULL,
        category TEXT NOT NULL,
        status VARCHAR(24) NOT NULL,
        remaining INTEGER,
        anchor JSONB NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_issue_identity UNIQUE (workspace_id, automatic_key),
        CONSTRAINT ck_issue_source CHECK ((source='auto' AND automatic_key IS NOT NULL AND rule_code IS NOT NULL) OR (source='manual' AND automatic_key IS NULL AND rule_code IS NULL)),
        CONSTRAINT ck_issue_status CHECK (status IN ('open','pending_confirmation','awaiting_review','closed')),
        FOREIGN KEY(workspace_id) REFERENCES paper_workspaces (id)
    )
    """)
    op.execute("""
    CREATE TABLE issue_events (
        id SERIAL NOT NULL,
        issue_id UUID NOT NULL,
        version_id UUID NOT NULL,
        run_id UUID NOT NULL,
        automatic_run_id UUID,
        actor_id UUID,
        action VARCHAR(24) NOT NULL,
        status VARCHAR(24) NOT NULL,
        message TEXT NOT NULL,
        remaining INTEGER,
        anchor JSONB NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_issue_auto_run UNIQUE (issue_id, automatic_run_id),
        FOREIGN KEY(issue_id) REFERENCES issues (id),
        FOREIGN KEY(version_id) REFERENCES paper_versions (id),
        FOREIGN KEY(run_id) REFERENCES check_runs (id),
        FOREIGN KEY(automatic_run_id) REFERENCES check_runs (id),
        FOREIGN KEY(actor_id) REFERENCES users (id)
    )
    """)
    op.execute("""
    CREATE FUNCTION reject_issue_event_changes() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'issue history is immutable';
    END $$
    """)
    op.execute("""
    CREATE TRIGGER immutable_issue_events BEFORE UPDATE OR DELETE ON issue_events
    FOR EACH ROW EXECUTE FUNCTION reject_issue_event_changes()
    """)
    # Only the current valid run is a known baseline. Legacy point anchors lack a full
    # paragraph fingerprint, so never infer continuity from their index alone.
    op.execute("""
    WITH entries AS (
        SELECT w.id AS wid, v.id AS vid, v.check_run_id AS rid, item,
               (item->>'rule_code') || CASE WHEN item->>'scope' = 'point'
                     THEN ':legacy:' || ord ELSE '' END AS identity_key
        FROM paper_workspaces w JOIN paper_versions v ON v.id=w.latest_valid_version_id
        CROSS JOIN LATERAL jsonb_array_elements(v.rulebook_summary) WITH ORDINALITY AS e(item, ord)
        WHERE v.analysis_status='completed' AND NOT v.is_void AND v.check_run_id IS NOT NULL
          AND (item->>'total_count')::integer > 0
    ), grouped AS (
        SELECT wid, vid, rid, identity_key, (jsonb_agg(item ORDER BY item->>'severity'))->0 AS entry,
               sum((item->>'total_count')::integer) AS n
        FROM entries GROUP BY wid, vid, rid, identity_key
    ), inserted AS (
        INSERT INTO issues(id, workspace_id, source, automatic_key, rule_code, title, body, category,
                           status, remaining, anchor)
        SELECT gen_random_uuid(), wid, 'auto', identity_key, entry->>'rule_code', entry->>'rule_name',
               entry->>'guidance', entry->>'category', 'open', n,
               coalesce(entry->'representative_anchors'->0, '{}'::jsonb) ||
               jsonb_build_object('version_id', vid, 'run_id', rid, 'scope', entry->>'scope')
        FROM grouped RETURNING *
    )
    INSERT INTO issue_events(issue_id, version_id, run_id, automatic_run_id, action, status, message, remaining, anchor)
    SELECT id, (anchor->>'version_id')::uuid, (anchor->>'run_id')::uuid, (anchor->>'run_id')::uuid,
           'create', status, '从当前有效版本导入', remaining, anchor FROM inserted
    """)


def downgrade():
    op.execute("""
    DO $$ BEGIN
        IF EXISTS (SELECT FROM issue_events) THEN
            RAISE EXCEPTION 'Cannot downgrade: issue history exists';
        END IF;
    END $$
    """)
    op.drop_table("issue_events")
    op.execute("DROP FUNCTION reject_issue_event_changes()")
    op.drop_table("issues")
