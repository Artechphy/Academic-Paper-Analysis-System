"""Expand the database for the frozen S0 platform contract."""

from alembic import op
import sqlalchemy as sa

revision = "0004_s0_platform_core"
down_revision = "0003_spacing_rule_severity"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("ck_rule_sets_degree_level", "rule_sets", type_="check")
    op.create_check_constraint("ck_rule_sets_degree_level", "rule_sets",
                               "degree_level IN ('bachelor', 'master', 'doctor', 'course', 'general')")
    op.execute("""
        CREATE TABLE users (
            id UUID NOT NULL,
            username VARCHAR(64) NOT NULL,
            password_hash TEXT NOT NULL,
            display_name VARCHAR(64) NOT NULL,
            role VARCHAR(16) NOT NULL,
            student_no VARCHAR(32),
            department VARCHAR(128),
            is_active BOOLEAN DEFAULT true NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            PRIMARY KEY (id),
            CONSTRAINT ck_users_role CHECK (role IN ('student', 'mentor', 'secretary')),
            UNIQUE (username),
            UNIQUE (student_no)
        )
    """)
    op.execute("""
        CREATE TABLE class_groups (
            id UUID NOT NULL,
            name VARCHAR(128) NOT NULL,
            mentor_id UUID NOT NULL,
            invite_code VARCHAR(32) NOT NULL,
            invite_expires_at TIMESTAMP WITH TIME ZONE,
            status VARCHAR(16) DEFAULT 'active' NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            PRIMARY KEY (id),
            CONSTRAINT ck_class_groups_status CHECK (status IN ('active', 'archived')),
            FOREIGN KEY(mentor_id) REFERENCES users (id),
            UNIQUE (invite_code)
        )
    """)
    op.execute("""
        CREATE TABLE class_memberships (
            id UUID NOT NULL,
            class_id UUID NOT NULL,
            student_id UUID NOT NULL,
            status VARCHAR(16) DEFAULT 'active' NOT NULL,
            joined_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            PRIMARY KEY (id),
            CONSTRAINT ck_class_memberships_status CHECK (status IN ('active', 'removed')),
            CONSTRAINT uq_class_memberships_class_student UNIQUE (class_id, student_id),
            FOREIGN KEY(class_id) REFERENCES class_groups (id) ON DELETE CASCADE,
            FOREIGN KEY(student_id) REFERENCES users (id) ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE spec_snapshots (
            id UUID NOT NULL,
            source_rule_set_id UUID,
            code VARCHAR(64) NOT NULL,
            version VARCHAR(32) NOT NULL,
            name VARCHAR(128) NOT NULL,
            degree_level VARCHAR(32) NOT NULL,
            manual_checklist JSONB DEFAULT '[]'::jsonb NOT NULL,
            rules_payload JSONB NOT NULL,
            sha256 CHAR(64) NOT NULL,
            created_by UUID,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            PRIMARY KEY (id),
            FOREIGN KEY(source_rule_set_id) REFERENCES rule_sets (id) ON DELETE SET NULL,
            FOREIGN KEY(created_by) REFERENCES users (id)
        )
    """)
    op.execute("""
        CREATE TABLE paper_tasks (
            id UUID NOT NULL,
            title VARCHAR(200) NOT NULL,
            description TEXT,
            academic_term VARCHAR(64),
            degree_level VARCHAR(32) NOT NULL,
            status VARCHAR(16) DEFAULT 'draft' NOT NULL,
            source_rule_set_id UUID NOT NULL,
            active_spec_snapshot_id UUID,
            target_class_ids JSONB DEFAULT '[]'::jsonb NOT NULL,
            submit_deadline TIMESTAMP WITH TIME ZONE NOT NULL,
            review_deadline TIMESTAMP WITH TIME ZONE,
            submission_policy JSONB NOT NULL,
            rubric_config JSONB DEFAULT '[]'::jsonb NOT NULL,
            template_files JSONB DEFAULT '[]'::jsonb NOT NULL,
            created_by UUID NOT NULL,
            published_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            PRIMARY KEY (id),
            CONSTRAINT ck_paper_tasks_status CHECK (status IN ('draft', 'published', 'closed', 'completed', 'archived')),
            FOREIGN KEY(source_rule_set_id) REFERENCES rule_sets (id),
            FOREIGN KEY(active_spec_snapshot_id) REFERENCES spec_snapshots (id),
            FOREIGN KEY(created_by) REFERENCES users (id)
        )
    """)
    op.execute("""
        CREATE TABLE paper_workspaces (
            id UUID NOT NULL,
            task_id UUID NOT NULL,
            student_id UUID NOT NULL,
            class_id UUID,
            mentor_id UUID,
            reviewer_id UUID,
            status VARCHAR(24) DEFAULT 'in_progress' NOT NULL,
            latest_version_no INTEGER DEFAULT 0 NOT NULL,
            latest_valid_version_id UUID,
            claimed_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            PRIMARY KEY (id),
            CONSTRAINT ck_paper_workspaces_status CHECK (status IN ('in_progress', 'submitted', 'revision_requested', 'reviewed')),
            CONSTRAINT uq_paper_workspaces_task_student UNIQUE (task_id, student_id),
            FOREIGN KEY(task_id) REFERENCES paper_tasks (id),
            FOREIGN KEY(student_id) REFERENCES users (id),
            FOREIGN KEY(class_id) REFERENCES class_groups (id),
            FOREIGN KEY(mentor_id) REFERENCES users (id),
            FOREIGN KEY(reviewer_id) REFERENCES users (id)
        )
    """)
    op.execute("""
        CREATE TABLE paper_versions (
            id UUID NOT NULL,
            workspace_id UUID NOT NULL,
            version_no INTEGER NOT NULL,
            paper_id UUID NOT NULL,
            spec_snapshot_id UUID NOT NULL,
            analysis_status VARCHAR(16) DEFAULT 'pending' NOT NULL,
            check_run_id UUID,
            rulebook_summary JSONB DEFAULT '[]'::jsonb NOT NULL,
            parse_error TEXT,
            note TEXT,
            is_void BOOLEAN DEFAULT false NOT NULL,
            uploaded_by UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            PRIMARY KEY (id),
            CONSTRAINT ck_paper_versions_analysis_status CHECK (analysis_status IN ('pending', 'running', 'completed', 'failed')),
            CONSTRAINT uq_paper_versions_workspace_no UNIQUE (workspace_id, version_no),
            FOREIGN KEY(workspace_id) REFERENCES paper_workspaces (id) ON DELETE CASCADE,
            FOREIGN KEY(paper_id) REFERENCES papers (id),
            FOREIGN KEY(spec_snapshot_id) REFERENCES spec_snapshots (id),
            FOREIGN KEY(check_run_id) REFERENCES check_runs (id),
            FOREIGN KEY(uploaded_by) REFERENCES users (id)
        )
    """)
    op.add_column("check_runs", sa.Column("spec_snapshot_id", sa.Uuid(), nullable=True))
    op.add_column("check_runs", sa.Column("workspace_version_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("check_runs_spec_snapshot_id_fkey", "check_runs", "spec_snapshots",
                          ["spec_snapshot_id"], ["id"])
    op.create_foreign_key("fk_check_runs_workspace_version", "check_runs", "paper_versions",
                          ["workspace_version_id"], ["id"])
    op.execute("""
        CREATE FUNCTION s0_reject_snapshot_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'spec_snapshots are immutable' USING ERRCODE = '23514';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER s0_spec_snapshots_immutable
        BEFORE UPDATE OR DELETE ON spec_snapshots
        FOR EACH ROW EXECUTE FUNCTION s0_reject_snapshot_change()
    """)


def downgrade():
    op.execute("""
        LOCK TABLE check_runs, paper_versions, paper_workspaces, paper_tasks, spec_snapshots
        IN ACCESS EXCLUSIVE MODE
    """)
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM paper_versions)
                OR EXISTS (SELECT 1 FROM paper_workspaces)
                OR EXISTS (SELECT 1 FROM paper_tasks)
                OR EXISTS (SELECT 1 FROM spec_snapshots)
                OR EXISTS (SELECT 1 FROM check_runs
                           WHERE workspace_version_id IS NOT NULL OR spec_snapshot_id IS NOT NULL)
            THEN
                RAISE EXCEPTION 'Cannot downgrade S0: platform data exists and requires the draft isolation columns'
                    USING ERRCODE = '55000';
            END IF;
        END;
        $$
    """)
    op.execute("DROP TRIGGER s0_spec_snapshots_immutable ON spec_snapshots")
    op.execute("DROP FUNCTION s0_reject_snapshot_change()")
    op.drop_constraint("fk_check_runs_workspace_version", "check_runs", type_="foreignkey")
    op.drop_constraint("check_runs_spec_snapshot_id_fkey", "check_runs", type_="foreignkey")
    op.drop_column("check_runs", "workspace_version_id")
    op.drop_column("check_runs", "spec_snapshot_id")
    for table in ("paper_versions", "paper_workspaces", "paper_tasks", "spec_snapshots",
                  "class_memberships", "class_groups", "users"):
        op.drop_table(table)
    op.drop_constraint("ck_rule_sets_degree_level", "rule_sets", type_="check")
    # Preserve newly created templates while restoring the v1 write constraint.
    op.execute("""
        ALTER TABLE rule_sets ADD CONSTRAINT ck_rule_sets_degree_level
        CHECK (degree_level IN ('master', 'doctor', 'general')) NOT VALID
    """)
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM rule_sets WHERE degree_level IN ('bachelor', 'course')) THEN
                ALTER TABLE rule_sets VALIDATE CONSTRAINT ck_rule_sets_degree_level;
            END IF;
        END;
        $$
    """)
