"""Immutable formal submissions and final review records."""
from alembic import op

revision = "0012_reviews"
down_revision = "0011_issues"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE formal_submissions (
        id UUID NOT NULL,
        workspace_id UUID NOT NULL,
        task_id UUID NOT NULL,
        student_id UUID NOT NULL,
        sequence INTEGER NOT NULL,
        version_id UUID NOT NULL,
        run_id UUID NOT NULL,
        spec_snapshot_id UUID NOT NULL,
        confirmation CHAR(64) NOT NULL,
        file_name VARCHAR(255) NOT NULL,
        file_ext VARCHAR(16) NOT NULL,
        file_size BIGINT NOT NULL,
        sha256 CHAR(64) NOT NULL,
        is_overdue BOOLEAN DEFAULT false NOT NULL,
        snapshot JSONB NOT NULL,
        submitted_by UUID NOT NULL,
        submitted_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_formal_submissions_sequence CHECK (sequence >= 1),
        CONSTRAINT ck_formal_submissions_file_ext CHECK (file_ext IN ('docx', 'pdf')),
        CONSTRAINT uq_formal_submission_sequence UNIQUE (workspace_id, sequence),
        CONSTRAINT uq_formal_submission_confirmation UNIQUE (workspace_id, version_id, confirmation),
        FOREIGN KEY(workspace_id) REFERENCES paper_workspaces (id),
        FOREIGN KEY(task_id) REFERENCES paper_tasks (id),
        FOREIGN KEY(student_id) REFERENCES users (id),
        FOREIGN KEY(version_id) REFERENCES paper_versions (id),
        FOREIGN KEY(run_id) REFERENCES check_runs (id),
        FOREIGN KEY(spec_snapshot_id) REFERENCES spec_snapshots (id),
        FOREIGN KEY(submitted_by) REFERENCES users (id)
    )
    """)
    op.execute("CREATE INDEX ix_formal_submissions_workspace_id ON formal_submissions (workspace_id)")
    op.execute("CREATE INDEX ix_formal_submissions_task_id ON formal_submissions (task_id)")
    op.execute("CREATE INDEX ix_formal_submissions_task_workspace ON formal_submissions (task_id, workspace_id)")
    op.execute("""
    CREATE FUNCTION reject_formal_submission_changes() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'formal submission is immutable' USING ERRCODE='23514';
    END $$
    """)
    op.execute("""
    CREATE TRIGGER immutable_formal_submissions BEFORE UPDATE OR DELETE ON formal_submissions
    FOR EACH ROW EXECUTE FUNCTION reject_formal_submission_changes()
    """)

    op.execute("""
    CREATE TABLE final_reviews (
        id UUID NOT NULL,
        workspace_id UUID NOT NULL,
        task_id UUID NOT NULL,
        submission_id UUID NOT NULL,
        reviewer_id UUID NOT NULL,
        status VARCHAR(16) DEFAULT 'draft' NOT NULL,
        verdict VARCHAR(24),
        scores JSONB DEFAULT '{}'::jsonb NOT NULL,
        weighted_score NUMERIC(5, 2),
        comment TEXT DEFAULT '' NOT NULL,
        excerpts JSONB DEFAULT '[]'::jsonb NOT NULL,
        submitted_at TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_final_reviews_status CHECK (status IN ('draft', 'submitted')),
        CONSTRAINT ck_final_reviews_verdict CHECK (verdict IS NULL OR verdict IN ('approved', 'revision_requested', 'rejected')),
        CONSTRAINT ck_final_reviews_submitted_verdict CHECK (status = 'draft' OR (verdict IS NOT NULL AND submitted_at IS NOT NULL)),
        CONSTRAINT uq_final_review_submission UNIQUE (submission_id),
        FOREIGN KEY(workspace_id) REFERENCES paper_workspaces (id),
        FOREIGN KEY(task_id) REFERENCES paper_tasks (id),
        FOREIGN KEY(submission_id) REFERENCES formal_submissions (id),
        FOREIGN KEY(reviewer_id) REFERENCES users (id)
    )
    """)
    op.execute("CREATE INDEX ix_final_reviews_workspace_id ON final_reviews (workspace_id)")
    op.execute("CREATE INDEX ix_final_reviews_task_id ON final_reviews (task_id)")
    op.execute("CREATE INDEX ix_final_reviews_task_reviewer ON final_reviews (task_id, reviewer_id)")
    op.execute("""
    CREATE FUNCTION reject_submitted_review_changes() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'submitted final review is immutable' USING ERRCODE='23514';
    END $$
    """)
    op.execute("""
    CREATE TRIGGER immutable_submitted_reviews BEFORE UPDATE OR DELETE ON final_reviews
    FOR EACH ROW WHEN (OLD.status = 'submitted') EXECUTE FUNCTION reject_submitted_review_changes()
    """)


def downgrade():
    op.execute("""
    DO $$ BEGIN
        IF EXISTS (SELECT FROM final_reviews) OR EXISTS (SELECT FROM formal_submissions) THEN
            RAISE EXCEPTION 'Cannot downgrade: formal submission or review history exists';
        END IF;
    END $$
    """)
    op.drop_table("final_reviews")
    op.execute("DROP FUNCTION reject_submitted_review_changes()")
    op.drop_table("formal_submissions")
    op.execute("DROP FUNCTION reject_formal_submission_changes()")
