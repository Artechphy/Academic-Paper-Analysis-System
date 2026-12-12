"""Keep all evaluations of one workspace upload addressable by snapshot."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008_workspace_run_history"
down_revision = "0007_guidance_history"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("check_runs", sa.Column("artifact_doc_id", sa.String(96)))
    op.add_column("check_runs", sa.Column("rulebook_summary", JSONB()))
    op.execute("""
        UPDATE check_runs AS r SET artifact_doc_id = v.artifact_doc_id, rulebook_summary = v.rulebook_summary
        FROM paper_versions AS v WHERE v.check_run_id = r.id AND r.workspace_version_id = v.id
    """)
    op.create_unique_constraint("uq_run_version_snapshot", "check_runs", ["workspace_version_id", "spec_snapshot_id"])
    op.execute("""
        CREATE FUNCTION protect_workspace_run() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.workspace_version_id IS NOT NULL AND NEW IS DISTINCT FROM OLD THEN
                RAISE EXCEPTION 'workspace run is immutable' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER workspace_run_immutable BEFORE UPDATE ON check_runs
        FOR EACH ROW EXECUTE FUNCTION protect_workspace_run();
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM check_runs r JOIN paper_versions v ON r.workspace_version_id = v.id
                       WHERE r.id IS DISTINCT FROM v.check_run_id OR r.spec_snapshot_id IS DISTINCT FROM v.spec_snapshot_id)
            THEN RAISE EXCEPTION 'Cannot downgrade: historical evaluations exist'; END IF;
        END $$;
        DROP TRIGGER workspace_run_immutable ON check_runs;
        DROP FUNCTION protect_workspace_run();
    """)
    op.drop_constraint("uq_run_version_snapshot", "check_runs", type_="unique")
    op.drop_column("check_runs", "rulebook_summary")
    op.drop_column("check_runs", "artifact_doc_id")
