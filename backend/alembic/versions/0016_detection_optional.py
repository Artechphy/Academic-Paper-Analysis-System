"""Submissions and opinions no longer need a detection run. Detection tables and their rows stay untouched."""
from alembic import op

revision = "0016_detection_optional"
down_revision = "0015_blind_review_rounds"
branch_labels = None
depends_on = None


def upgrade():
    # The new code cannot read deliveries frozen with detection results, so an upgrade must not orphan them.
    op.execute("""
    LOCK TABLE formal_submissions IN SHARE ROW EXCLUSIVE MODE;
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM formal_submissions) THEN
            RAISE EXCEPTION 'Cannot upgrade to 0016: formal submissions exist; decide how old deliveries are read first'
                USING ERRCODE='55000';
        END IF;
    END $$;
    """)
    op.alter_column("formal_submissions", "run_id", nullable=True)
    op.alter_column("issue_events", "run_id", nullable=True)


def downgrade():
    op.execute("""
    LOCK TABLE formal_submissions, issue_events IN SHARE ROW EXCLUSIVE MODE;
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM formal_submissions WHERE run_id IS NULL)
           OR EXISTS (SELECT 1 FROM issue_events WHERE run_id IS NULL) THEN
            RAISE EXCEPTION 'Cannot downgrade 0016: submissions or opinions without a detection run exist'
                USING ERRCODE='55000';
        END IF;
    END $$;
    """)
    op.alter_column("issue_events", "run_id", nullable=False)
    op.alter_column("formal_submissions", "run_id", nullable=False)
