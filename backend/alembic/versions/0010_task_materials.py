"""Append-only task templates and class-scoped illustrated advice."""
from alembic import op
import sqlalchemy as sa

revision = "0010_task_materials"
down_revision = "0009_run_protection"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "task_materials",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("paper_tasks.id"), nullable=False),
        sa.Column("author_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("class_id", sa.Uuid(), sa.ForeignKey("class_groups.id")),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("body", sa.Text()),
        sa.Column("file_name", sa.String(255)),
        sa.Column("sha256", sa.CHAR(64)),
        sa.Column("media_type", sa.String(100)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("(kind='template' AND class_id IS NULL AND sha256 IS NOT NULL) OR "
                           "(kind='advice' AND class_id IS NOT NULL AND body IS NOT NULL)", name="ck_material_kind"),
    )
    op.create_index("ix_task_materials_task_id", "task_materials", ["task_id"])
    op.execute("""
        CREATE FUNCTION immutable_task_material() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'task material is immutable' USING ERRCODE='23514'; END $$;
        CREATE TRIGGER protect_task_material BEFORE DELETE OR UPDATE ON task_materials
          FOR EACH ROW EXECUTE FUNCTION immutable_task_material();
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM task_materials) THEN RAISE EXCEPTION 'Task materials still exist'; END IF;
        END $$;
    """)
    op.drop_table("task_materials")
    op.execute("DROP FUNCTION immutable_task_material()")
