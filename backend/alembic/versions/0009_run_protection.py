"""Seal workspace findings when their analysis is published."""
import sqlalchemy as sa
from alembic import op

revision = "0009_run_protection"
down_revision = "0008_workspace_run_history"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("sealed_workspace_runs",
                    sa.Column("run_id", sa.Uuid(), sa.ForeignKey("check_runs.id"), primary_key=True))
    op.execute("""
        INSERT INTO sealed_workspace_runs SELECT id FROM check_runs WHERE workspace_version_id IS NOT NULL;
        CREATE FUNCTION seal_workspace_result() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.check_run_id IS NOT NULL THEN
            INSERT INTO sealed_workspace_runs VALUES (NEW.check_run_id) ON CONFLICT DO NOTHING;
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER seal_workspace_result AFTER INSERT OR UPDATE OF check_run_id ON paper_versions
          FOR EACH ROW EXECUTE FUNCTION seal_workspace_result();
        CREATE FUNCTION reject_sealed_edit() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_TABLE_NAME = 'check_violations' THEN
            IF TG_OP <> 'INSERT' AND EXISTS (SELECT 1 FROM sealed_workspace_runs WHERE run_id=OLD.check_run_id) THEN
              RAISE EXCEPTION 'workspace finding is immutable' USING ERRCODE='23514';
            END IF;
            IF TG_OP <> 'DELETE' AND EXISTS (SELECT 1 FROM sealed_workspace_runs WHERE run_id=NEW.check_run_id) THEN
              RAISE EXCEPTION 'workspace finding is immutable' USING ERRCODE='23514';
            END IF;
          ELSE
            RAISE EXCEPTION 'workspace run is immutable' USING ERRCODE='23514';
          END IF;
          IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER immutable_workspace_findings BEFORE INSERT OR UPDATE OR DELETE ON check_violations
          FOR EACH ROW EXECUTE FUNCTION reject_sealed_edit();
        CREATE TRIGGER immutable_seal BEFORE UPDATE OR DELETE ON sealed_workspace_runs
          FOR EACH ROW EXECUTE FUNCTION reject_sealed_edit();
        CREATE TRIGGER prevent_workspace_run_delete BEFORE DELETE ON check_runs
          FOR EACH ROW WHEN (OLD.workspace_version_id IS NOT NULL) EXECUTE FUNCTION reject_sealed_edit();
    """)


def downgrade():
    op.execute("""
        DROP TRIGGER seal_workspace_result ON paper_versions;
        DROP TRIGGER immutable_workspace_findings ON check_violations;
        DROP TRIGGER prevent_workspace_run_delete ON check_runs;
        DROP TRIGGER immutable_seal ON sealed_workspace_runs;
        DROP FUNCTION reject_sealed_edit();
        DROP FUNCTION seal_workspace_result();
    """)
    op.drop_table("sealed_workspace_runs")
