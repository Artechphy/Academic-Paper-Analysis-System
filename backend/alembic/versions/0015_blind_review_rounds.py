"""Multi-round blind review tables, immutable draw audit logs, and final_reviews expansion."""
from alembic import op

revision = "0015_blind_review_rounds"
down_revision = "0014_grace_and_task_audit"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE review_rounds (
        id UUID NOT NULL,
        task_id UUID NOT NULL,
        round_no INTEGER NOT NULL,
        mode VARCHAR(24) NOT NULL,
        reviewers_per_paper INTEGER DEFAULT 1 NOT NULL,
        consensus_policy JSONB DEFAULT '{}'::jsonb NOT NULL,
        reviewer_pool_ids JSONB DEFAULT '[]'::jsonb NOT NULL,
        draw_seed VARCHAR(128) NOT NULL,
        status VARCHAR(16) DEFAULT 'draft' NOT NULL,
        created_by UUID NOT NULL,
        locked_at TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_review_rounds_round_no CHECK (round_no >= 1),
        CONSTRAINT ck_review_rounds_mode CHECK (mode IN ('mentor_default', 'single_blind', 'double_blind', 'arbitration')),
        CONSTRAINT ck_review_rounds_reviewers_per_paper CHECK (reviewers_per_paper BETWEEN 1 AND 5),
        CONSTRAINT ck_review_rounds_status CHECK (status IN ('draft', 'locked', 'completed')),
        CONSTRAINT uq_review_rounds_task_round_no UNIQUE (task_id, round_no),
        FOREIGN KEY(task_id) REFERENCES paper_tasks (id),
        FOREIGN KEY(created_by) REFERENCES users (id)
    )
    """)
    op.execute("CREATE INDEX ix_review_rounds_task_id ON review_rounds (task_id)")

    op.execute("""
    CREATE TABLE review_assignments (
        id UUID NOT NULL,
        round_id UUID NOT NULL,
        task_id UUID NOT NULL,
        workspace_id UUID NOT NULL,
        submission_id UUID NOT NULL,
        reviewer_id UUID NOT NULL,
        blind_code VARCHAR(32) NOT NULL,
        status VARCHAR(16) DEFAULT 'assigned' NOT NULL,
        recused_reason TEXT,
        assigned_by UUID NOT NULL,
        assigned_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_review_assignments_status CHECK (status IN ('assigned', 'in_progress', 'submitted', 'recused')),
        CONSTRAINT uq_review_assignments_round_blind_code UNIQUE (round_id, blind_code),
        CONSTRAINT uq_review_assignments_round_sub_reviewer UNIQUE (round_id, submission_id, reviewer_id),
        FOREIGN KEY(round_id) REFERENCES review_rounds (id),
        FOREIGN KEY(task_id) REFERENCES paper_tasks (id),
        FOREIGN KEY(workspace_id) REFERENCES paper_workspaces (id),
        FOREIGN KEY(submission_id) REFERENCES formal_submissions (id),
        FOREIGN KEY(reviewer_id) REFERENCES users (id),
        FOREIGN KEY(assigned_by) REFERENCES users (id)
    )
    """)
    op.execute("CREATE INDEX ix_review_assignments_round_id ON review_assignments (round_id)")
    op.execute("CREATE INDEX ix_review_assignments_task_reviewer ON review_assignments (task_id, reviewer_id)")
    op.execute("CREATE INDEX ix_review_assignments_submission_id ON review_assignments (submission_id)")

    op.execute("""
    CREATE TABLE review_draw_audit_logs (
        id UUID NOT NULL,
        task_id UUID NOT NULL,
        round_id UUID NOT NULL,
        assignment_id UUID,
        actor_id UUID NOT NULL,
        action VARCHAR(32) NOT NULL,
        reason TEXT DEFAULT '' NOT NULL,
        details JSONB DEFAULT '{}'::jsonb NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_review_draw_audit_action CHECK (
            action IN ('create_round', 'preview_draw', 'lock_draw', 'recuse', 'reassign')
        ),
        FOREIGN KEY(task_id) REFERENCES paper_tasks (id),
        FOREIGN KEY(round_id) REFERENCES review_rounds (id),
        FOREIGN KEY(assignment_id) REFERENCES review_assignments (id),
        FOREIGN KEY(actor_id) REFERENCES users (id)
    )
    """)
    op.execute("CREATE INDEX ix_review_draw_audit_logs_round_id ON review_draw_audit_logs (round_id)")
    op.execute("""
    CREATE FUNCTION reject_review_draw_audit_changes() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'review draw audit log is immutable' USING ERRCODE='23514';
    END $$
    """)
    op.execute("""
    CREATE TRIGGER immutable_review_draw_audit_logs BEFORE UPDATE OR DELETE ON review_draw_audit_logs
    FOR EACH ROW EXECUTE FUNCTION reject_review_draw_audit_changes()
    """)

    op.execute("""
    ALTER TABLE final_reviews
        ADD COLUMN round_no INTEGER DEFAULT 1 NOT NULL,
        ADD COLUMN assignment_id UUID,
        ADD CONSTRAINT ck_final_reviews_round_no CHECK (round_no >= 1),
        ADD CONSTRAINT fk_final_reviews_assignment_id FOREIGN KEY (assignment_id) REFERENCES review_assignments (id),
        DROP CONSTRAINT uq_final_review_submission,
        ADD CONSTRAINT uq_final_review_submission_round_reviewer UNIQUE (submission_id, round_no, reviewer_id)
    """)
    op.execute("CREATE INDEX ix_final_reviews_assignment_id ON final_reviews (assignment_id)")


def downgrade():
    op.execute("""
    DO $$ BEGIN
        IF EXISTS (SELECT FROM review_rounds)
           OR EXISTS (SELECT FROM review_assignments)
           OR EXISTS (SELECT FROM review_draw_audit_logs)
           OR EXISTS (SELECT 1 FROM final_reviews WHERE assignment_id IS NOT NULL OR round_no <> 1)
           OR EXISTS (SELECT submission_id FROM final_reviews GROUP BY submission_id HAVING COUNT(*) > 1)
        THEN
            RAISE EXCEPTION 'Cannot downgrade: blind review rounds, assignments, audit logs, or multi-reviewer final reviews exist';
        END IF;
    END $$
    """)
    op.execute("DROP INDEX ix_final_reviews_assignment_id")
    op.execute("""
    ALTER TABLE final_reviews
        DROP CONSTRAINT uq_final_review_submission_round_reviewer,
        DROP CONSTRAINT fk_final_reviews_assignment_id,
        DROP CONSTRAINT ck_final_reviews_round_no,
        DROP COLUMN assignment_id,
        DROP COLUMN round_no,
        ADD CONSTRAINT uq_final_review_submission UNIQUE (submission_id)
    """)
    op.drop_table("review_draw_audit_logs")
    op.execute("DROP FUNCTION reject_review_draw_audit_changes()")
    op.drop_table("review_assignments")
    op.drop_table("review_rounds")
