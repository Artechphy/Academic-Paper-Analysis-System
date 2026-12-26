from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RuleSet(Base):
    __tablename__ = "rule_sets"
    __table_args__ = (
        UniqueConstraint("code", "version", name="uq_rule_sets_code_version"),
        CheckConstraint(
            "degree_level IN ('bachelor', 'master', 'doctor', 'course', 'general')",
            name="ck_rule_sets_degree_level",
        ),
        Index(
            "uq_rule_sets_default",
            "is_default",
            unique=True,
            postgresql_where=text("is_default IS TRUE"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(64))
    version: Mapped[str] = mapped_column(String(32), server_default="1.0.0")
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text)
    degree_level: Mapped[str] = mapped_column(String(32), server_default="master")
    is_default: Mapped[bool] = mapped_column(Boolean, server_default=false())
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    manual_checklist: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    agent_constraints: Mapped[str] = mapped_column(Text, server_default="", default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RuleItem(Base):
    __tablename__ = "rule_items"
    __table_args__ = (
        UniqueConstraint("rule_set_id", "rule_code", name="uq_rule_items_rule_set_code"),
        CheckConstraint(
            "category IN ('file', 'page', 'header_footer', 'structure', 'cover', "
            "'typography', 'abstract', 'figure_table', 'reference')",
            name="ck_rule_items_category",
        ),
        CheckConstraint("severity IN ('error', 'warning')", name="ck_rule_items_severity"),
        CheckConstraint("applies_to IN ('docx', 'pdf', 'both')", name="ck_rule_items_applies_to"),
        Index("ix_rule_items_params", "params", postgresql_using="gin"),
        Index("ix_rule_items_rule_set_category", "rule_set_id", "category"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    rule_set_id: Mapped[UUID] = mapped_column(ForeignKey("rule_sets.id", ondelete="CASCADE"))
    rule_code: Mapped[str] = mapped_column(String(64))
    category: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(16))
    applies_to: Mapped[str] = mapped_column(String(16))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=true())
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class Paper(Base):
    __tablename__ = "papers"
    __table_args__ = (
        CheckConstraint("file_ext IN ('docx', 'pdf')", name="ck_papers_file_ext"),
        CheckConstraint("parse_status IN ('success', 'failed')", name="ck_papers_parse_status"),
        Index("ix_papers_sha256", "sha256"),
        Index("ix_papers_parsed_ir", "parsed_ir", postgresql_using="gin"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    file_name: Mapped[str] = mapped_column(String(255))
    file_ext: Mapped[str] = mapped_column(String(16))
    file_size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(CHAR(64))
    storage_path: Mapped[str] = mapped_column(Text)
    page_count: Mapped[int | None] = mapped_column(Integer)
    detected_title: Mapped[str | None] = mapped_column(String(512))
    parse_status: Mapped[str] = mapped_column(String(16))
    parse_error: Mapped[str | None] = mapped_column(Text)
    parsed_ir: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    ir_doc_id: Mapped[str | None] = mapped_column(String(96))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CheckBatch(Base):
    __tablename__ = "check_batches"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')",
            name="ck_check_batches_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(128))
    rule_set_id: Mapped[UUID] = mapped_column(ForeignKey("rule_sets.id"))
    total_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    pass_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    fail_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    error_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CheckRun(Base):
    __tablename__ = "check_runs"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    batch_id: Mapped[UUID | None] = mapped_column(ForeignKey("check_batches.id", ondelete="SET NULL"))
    paper_id: Mapped[UUID] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"))
    rule_set_id: Mapped[UUID] = mapped_column(ForeignKey("rule_sets.id"))
    spec_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("spec_snapshots.id"))
    artifact_doc_id: Mapped[str | None] = mapped_column(String(96))
    rulebook_summary: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    workspace_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("paper_versions.id", name="fk_check_runs_workspace_version", use_alter=True)
    )
    verdict: Mapped[str] = mapped_column(String(16))
    score: Mapped[Decimal] = mapped_column(Numeric(5, 2), server_default=text("100.00"))
    error_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    warning_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    passed_rules_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    skipped_rules_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    duration_ms: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("verdict IN ('pass', 'fail', 'error')", name="ck_check_runs_verdict"),
        UniqueConstraint("workspace_version_id", "spec_snapshot_id", name="uq_run_version_snapshot"),
        Index("ix_check_runs_batch_verdict", batch_id, verdict),
        Index("ix_check_runs_paper_checked_at", paper_id, checked_at.desc()),
        Index("ix_check_runs_rule_set_verdict", rule_set_id, verdict),
    )


class SealedWorkspaceRun(Base):
    __tablename__ = "sealed_workspace_runs"
    run_id: Mapped[UUID] = mapped_column(ForeignKey("check_runs.id"), primary_key=True)


class CheckViolation(Base):
    __tablename__ = "check_violations"
    __table_args__ = (
        CheckConstraint("severity IN ('error', 'warning')", name="ck_check_violations_severity"),
        Index("ix_check_violations_run_severity", "check_run_id", "severity"),
        Index("ix_check_violations_rule_code", "rule_code"),
        Index("ix_check_violations_location", "location", postgresql_using="gin"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    check_run_id: Mapped[UUID] = mapped_column(ForeignKey("check_runs.id", ondelete="CASCADE"))
    rule_item_id: Mapped[UUID | None] = mapped_column(ForeignKey("rule_items.id", ondelete="SET NULL"))
    rule_code: Mapped[str] = mapped_column(String(64))
    category: Mapped[str] = mapped_column(String(32))
    rule_name: Mapped[str] = mapped_column(String(128))
    severity: Mapped[str] = mapped_column(String(16))
    location: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    expected: Mapped[str] = mapped_column(Text)
    actual: Mapped[str] = mapped_column(Text)
    message: Mapped[str] = mapped_column(Text)


class RevisionSession(Base):
    __tablename__ = "revision_sessions"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    check_run_id: Mapped[UUID] = mapped_column(ForeignKey("check_runs.id", ondelete="CASCADE"))
    paper_id: Mapped[UUID] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"))
    rule_set_id: Mapped[UUID] = mapped_column(ForeignKey("rule_sets.id"))
    target_file_name: Mapped[str] = mapped_column(String(255))
    working_docx_path: Mapped[str | None] = mapped_column(Text)
    annotated_pdf_path: Mapped[str | None] = mapped_column(Text)
    annotated_page_mode: Mapped[str | None] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    comparison_ready: Mapped[bool] = mapped_column(Boolean, server_default=false())
    llm_used: Mapped[bool] = mapped_column(Boolean, server_default=false())
    llm_model: Mapped[str | None] = mapped_column(String(64))
    verdict: Mapped[str] = mapped_column(String(16))
    score: Mapped[Decimal] = mapped_column(Numeric(5, 2), server_default=text("100.00"))
    error_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    warning_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    original_error_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    current_ir: Mapped[dict[str, Any]] = mapped_column(JSONB)
    current_violations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    rulebook: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    changes: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    modified_paragraphs: Mapped[list[int]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("verdict IN ('pass', 'fail', 'error')", name="ck_revision_sessions_verdict"),
        CheckConstraint("annotated_page_mode IN ('issues_only', 'full')", name="ck_revision_sessions_page_mode"),
        Index("ix_revision_sessions_run_updated", check_run_id, updated_at.desc()),
    )


class RevisionFeedback(Base):
    __tablename__ = "revision_feedbacks"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("revision_sessions.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    author: Mapped[str] = mapped_column(String(16))
    rule_code: Mapped[str | None] = mapped_column(String(64))
    paragraph_index: Mapped[int | None] = mapped_column(Integer)
    instruction: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("author IN ('user', 'agent')", name="ck_revision_feedbacks_author"),
        Index("ix_revision_feedbacks_session_created", session_id, created_at),
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('student', 'mentor', 'secretary')", name="ck_users_role"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    setup_digest: Mapped[str | None] = mapped_column(String(64))
    setup_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    auth_revision: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    display_name: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16))
    student_no: Mapped[str | None] = mapped_column(String(32), unique=True)
    department: Mapped[str | None] = mapped_column(String(128))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ClassGroup(Base):
    __tablename__ = "class_groups"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'archived')", name="ck_class_groups_status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(128))
    mentor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    invite_code: Mapped[str] = mapped_column(String(32), unique=True)
    invite_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ClassMembership(Base):
    __tablename__ = "class_memberships"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'removed')", name="ck_class_memberships_status"),
        UniqueConstraint("class_id", "student_id", name="uq_class_memberships_class_student"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    class_id: Mapped[UUID] = mapped_column(ForeignKey("class_groups.id", ondelete="CASCADE"))
    student_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(16), server_default="active")
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SpecSnapshot(Base):
    __tablename__ = "spec_snapshots"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    source_rule_set_id: Mapped[UUID | None] = mapped_column(ForeignKey("rule_sets.id", ondelete="SET NULL"))
    code: Mapped[str] = mapped_column(String(64))
    version: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(128))
    degree_level: Mapped[str] = mapped_column(String(32))
    manual_checklist: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    rules_payload: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    sha256: Mapped[str] = mapped_column(CHAR(64))
    agent_constraints: Mapped[str] = mapped_column(Text, server_default="", default="")
    constraints_confirmed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    constraints_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PaperTask(Base):
    __tablename__ = "paper_tasks"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'published', 'closed', 'completed', 'archived')",
                        name="ck_paper_tasks_status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    academic_term: Mapped[str | None] = mapped_column(String(64))
    degree_level: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), server_default="draft")
    source_rule_set_id: Mapped[UUID] = mapped_column(ForeignKey("rule_sets.id"))
    active_spec_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("spec_snapshots.id"))
    target_class_ids: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    submit_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    review_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submission_policy: Mapped[dict[str, Any]] = mapped_column(JSONB)
    rubric_config: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    template_files: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PaperWorkspace(Base):
    __tablename__ = "paper_workspaces"
    __table_args__ = (
        CheckConstraint("status IN ('in_progress', 'submitted', 'revision_requested', 'reviewed')",
                        name="ck_paper_workspaces_status"),
        UniqueConstraint("task_id", "student_id", name="uq_paper_workspaces_task_student"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("paper_tasks.id"))
    student_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    class_id: Mapped[UUID | None] = mapped_column(ForeignKey("class_groups.id"))
    mentor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(24), server_default="in_progress")
    latest_version_no: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    latest_valid_version_id: Mapped[UUID | None] = mapped_column(Uuid)
    claimed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class GuidanceHistory(Base):
    __tablename__ = "guidance_history"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("paper_workspaces.id"), index=True)
    class_id: Mapped[UUID] = mapped_column(ForeignKey("class_groups.id"))
    mentor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    removed_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PaperVersion(Base):
    __tablename__ = "paper_versions"
    __table_args__ = (
        CheckConstraint("analysis_status IN ('pending', 'running', 'completed', 'failed')",
                        name="ck_paper_versions_analysis_status"),
        UniqueConstraint("workspace_id", "version_no", name="uq_paper_versions_workspace_no"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("paper_workspaces.id", ondelete="CASCADE"))
    version_no: Mapped[int] = mapped_column(Integer)
    paper_id: Mapped[UUID] = mapped_column(ForeignKey("papers.id"))
    spec_snapshot_id: Mapped[UUID] = mapped_column(ForeignKey("spec_snapshots.id"))
    analysis_status: Mapped[str] = mapped_column(String(16), server_default="pending")
    check_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("check_runs.id"))
    artifact_doc_id: Mapped[str | None] = mapped_column(String(96))
    render_doc_id: Mapped[str | None] = mapped_column(String(96))
    rulebook_summary: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    parse_error: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    ai_assisted: Mapped[bool | None] = mapped_column(Boolean)
    is_void: Mapped[bool] = mapped_column(Boolean, server_default=false())
    uploaded_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TaskMaterial(Base):
    __tablename__ = "task_materials"
    __table_args__ = (
        CheckConstraint("(kind='template' AND class_id IS NULL AND sha256 IS NOT NULL) OR "
                        "(kind='advice' AND class_id IS NOT NULL AND body IS NOT NULL)", name="ck_material_kind"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("paper_tasks.id"), index=True)
    author_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    class_id: Mapped[UUID | None] = mapped_column(ForeignKey("class_groups.id"))
    kind: Mapped[str] = mapped_column(String(16))
    body: Mapped[str | None] = mapped_column(Text)
    file_name: Mapped[str | None] = mapped_column(String(255))
    sha256: Mapped[str | None] = mapped_column(CHAR(64))
    media_type: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Issue(Base):
    __tablename__ = "issues"
    __table_args__ = (
        UniqueConstraint("workspace_id", "automatic_key", name="uq_issue_identity"),
        CheckConstraint("(source='auto' AND automatic_key IS NOT NULL AND rule_code IS NOT NULL) OR "
                        "(source='manual' AND automatic_key IS NULL AND rule_code IS NULL)", name="ck_issue_source"),
        CheckConstraint("status IN ('open','pending_confirmation','awaiting_review','closed')", name="ck_issue_status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("paper_workspaces.id"))
    source: Mapped[str] = mapped_column(String(12))
    automatic_key: Mapped[str | None] = mapped_column(Text)
    rule_code: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24))
    remaining: Mapped[int | None] = mapped_column(Integer)
    anchor: Mapped[dict[str, Any]] = mapped_column(JSONB)
    ai_assisted: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IssueEvent(Base):
    __tablename__ = "issue_events"
    __table_args__ = (
        UniqueConstraint("issue_id", "automatic_run_id", name="uq_issue_auto_run"),
        CheckConstraint("resolution IS NULL OR (action = 'respond' AND resolution IN ('changed','not_changed'))",
                        name="ck_issue_events_resolution"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    issue_id: Mapped[UUID] = mapped_column(ForeignKey("issues.id"))
    version_id: Mapped[UUID] = mapped_column(ForeignKey("paper_versions.id"))
    run_id: Mapped[UUID | None] = mapped_column(ForeignKey("check_runs.id"))
    automatic_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("check_runs.id"))
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(24))
    message: Mapped[str] = mapped_column(Text)
    remaining: Mapped[int | None] = mapped_column(Integer)
    anchor: Mapped[dict[str, Any]] = mapped_column(JSONB)
    resolution: Mapped[str | None] = mapped_column(Text)
    ai_assisted: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommentImport(Base):
    """One file of opinions drafted by a mentor's local agent. Students never see it."""
    __tablename__ = "comment_imports"
    __table_args__ = (CheckConstraint("item_count >= 1", name="ck_comment_imports_item_count"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("paper_workspaces.id"), index=True)
    version_id: Mapped[UUID] = mapped_column(ForeignKey("paper_versions.id"))
    mentor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    file_name: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(CHAR(64))
    format: Mapped[str] = mapped_column(String(32))
    item_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommentDraft(Base):
    """A new opinion, or a reply to an existing one, that the mentor has yet to approve or reject."""
    __tablename__ = "comment_drafts"
    __table_args__ = (
        UniqueConstraint("import_id", "seq", name="uq_comment_drafts_import_seq"),
        UniqueConstraint("issue_id", name="uq_comment_drafts_issue"),
        UniqueConstraint("event_id", name="uq_comment_drafts_event"),
        CheckConstraint(
            "(reply_to_issue_id IS NULL AND anchor IS NOT NULL AND locate_status IS NOT NULL"
            " AND title IS NOT NULL AND category IS NOT NULL) OR "
            "(reply_to_issue_id IS NOT NULL AND anchor IS NULL AND locate_status IS NULL"
            " AND title IS NULL AND category IS NULL)", name="ck_comment_drafts_kind"),
        CheckConstraint("locate_status IS NULL OR locate_status IN ('located','unlocated')",
                        name="ck_comment_drafts_locate_status"),
        CheckConstraint("review_status IN ('pending','approved','rejected')", name="ck_comment_drafts_review_status"),
        CheckConstraint(
            "(review_status = 'approved' AND (issue_id IS NULL) <> (event_id IS NULL)) OR "
            "(review_status <> 'approved' AND issue_id IS NULL AND event_id IS NULL)",
            name="ck_comment_drafts_approved_result"),
        CheckConstraint(
            "(issue_id IS NULL OR reply_to_issue_id IS NULL) AND (event_id IS NULL OR reply_to_issue_id IS NOT NULL)",
            name="ck_comment_drafts_result_kind"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    import_id: Mapped[UUID] = mapped_column(ForeignKey("comment_imports.id"))
    seq: Mapped[int] = mapped_column(Integer)
    reply_to_issue_id: Mapped[UUID | None] = mapped_column(ForeignKey("issues.id"))
    anchor: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    locate_status: Mapped[str | None] = mapped_column(String(16))
    title: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(Text)
    review_status: Mapped[str] = mapped_column(String(16), server_default="pending", default="pending")
    issue_id: Mapped[UUID | None] = mapped_column(ForeignKey("issues.id"))
    event_id: Mapped[int | None] = mapped_column(ForeignKey("issue_events.id"))
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FormalSubmission(Base):
    __tablename__ = "formal_submissions"
    __table_args__ = (
        CheckConstraint("sequence >= 1", name="ck_formal_submissions_sequence"),
        CheckConstraint("file_ext IN ('docx', 'pdf')", name="ck_formal_submissions_file_ext"),
        UniqueConstraint("workspace_id", "sequence", name="uq_formal_submission_sequence"),
        UniqueConstraint("workspace_id", "version_id", "confirmation", name="uq_formal_submission_confirmation"),
        Index("ix_formal_submissions_task_workspace", "task_id", "workspace_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("paper_workspaces.id"), index=True)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("paper_tasks.id"), index=True)
    student_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    sequence: Mapped[int] = mapped_column(Integer)
    version_id: Mapped[UUID] = mapped_column(ForeignKey("paper_versions.id"))
    run_id: Mapped[UUID | None] = mapped_column(ForeignKey("check_runs.id"))
    spec_snapshot_id: Mapped[UUID] = mapped_column(ForeignKey("spec_snapshots.id"))
    confirmation: Mapped[str] = mapped_column(CHAR(64))
    file_name: Mapped[str] = mapped_column(String(255))
    file_ext: Mapped[str] = mapped_column(String(16))
    file_size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(CHAR(64))
    is_overdue: Mapped[bool] = mapped_column(Boolean, server_default=false())
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    submitted_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FinalReview(Base):
    __tablename__ = "final_reviews"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'submitted')", name="ck_final_reviews_status"),
        CheckConstraint(
            "verdict IS NULL OR verdict IN ('approved', 'revision_requested', 'rejected')",
            name="ck_final_reviews_verdict",
        ),
        CheckConstraint(
            "status = 'draft' OR (verdict IS NOT NULL AND submitted_at IS NOT NULL)",
            name="ck_final_reviews_submitted_verdict",
        ),
        CheckConstraint("round_no >= 1", name="ck_final_reviews_round_no"),
        UniqueConstraint("submission_id", "round_no", "reviewer_id", name="uq_final_review_submission_round_reviewer"),
        Index("ix_final_reviews_task_reviewer", "task_id", "reviewer_id"),
        Index("ix_final_reviews_assignment_id", "assignment_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("paper_workspaces.id"), index=True)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("paper_tasks.id"), index=True)
    submission_id: Mapped[UUID] = mapped_column(ForeignKey("formal_submissions.id"))
    reviewer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    round_no: Mapped[int] = mapped_column(Integer, server_default=text("1"), default=1)
    assignment_id: Mapped[UUID | None] = mapped_column(ForeignKey("review_assignments.id"))
    status: Mapped[str] = mapped_column(String(16), server_default="draft")
    verdict: Mapped[str | None] = mapped_column(String(24))
    scores: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    weighted_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    comment: Mapped[str] = mapped_column(Text, server_default="")
    excerpts: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    ai_assisted: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ReviewRound(Base):
    __tablename__ = "review_rounds"
    __table_args__ = (
        CheckConstraint("round_no >= 1", name="ck_review_rounds_round_no"),
        CheckConstraint("mode IN ('mentor_default', 'single_blind', 'double_blind', 'arbitration')",
                        name="ck_review_rounds_mode"),
        CheckConstraint("reviewers_per_paper BETWEEN 1 AND 5", name="ck_review_rounds_reviewers_per_paper"),
        CheckConstraint("status IN ('draft', 'locked', 'completed')", name="ck_review_rounds_status"),
        UniqueConstraint("task_id", "round_no", name="uq_review_rounds_task_round_no"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("paper_tasks.id"), index=True)
    round_no: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(24))
    reviewers_per_paper: Mapped[int] = mapped_column(Integer, server_default=text("1"), default=1)
    consensus_policy: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"), default=dict)
    reviewer_pool_ids: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"), default=list)
    draw_seed: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), server_default="draft", default="draft")
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ReviewAssignment(Base):
    __tablename__ = "review_assignments"
    __table_args__ = (
        CheckConstraint("status IN ('assigned', 'in_progress', 'submitted', 'recused')",
                        name="ck_review_assignments_status"),
        UniqueConstraint("round_id", "blind_code", name="uq_review_assignments_round_blind_code"),
        UniqueConstraint("round_id", "submission_id", "reviewer_id", name="uq_review_assignments_round_sub_reviewer"),
        Index("ix_review_assignments_task_reviewer", "task_id", "reviewer_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    round_id: Mapped[UUID] = mapped_column(ForeignKey("review_rounds.id"), index=True)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("paper_tasks.id"))
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("paper_workspaces.id"))
    submission_id: Mapped[UUID] = mapped_column(ForeignKey("formal_submissions.id"), index=True)
    reviewer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    blind_code: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), server_default="assigned", default="assigned")
    recused_reason: Mapped[str | None] = mapped_column(Text)
    assigned_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ReviewDrawAuditLog(Base):
    __tablename__ = "review_draw_audit_logs"
    __table_args__ = (
        CheckConstraint(
            "action IN ('create_round', 'preview_draw', 'lock_draw', 'recuse', 'reassign')",
            name="ck_review_draw_audit_action",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("paper_tasks.id"))
    round_id: Mapped[UUID] = mapped_column(ForeignKey("review_rounds.id"), index=True)
    assignment_id: Mapped[UUID | None] = mapped_column(ForeignKey("review_assignments.id"))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(Text, server_default="", default="")
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"), default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TaskSpecUpgrade(Base):
    __tablename__ = "task_spec_upgrades"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("paper_tasks.id"), index=True)
    previous_snapshot_id: Mapped[UUID] = mapped_column(ForeignKey("spec_snapshots.id"))
    new_snapshot_id: Mapped[UUID] = mapped_column(ForeignKey("spec_snapshots.id"))
    summary: Mapped[str] = mapped_column(Text, server_default="")
    diff_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    upgraded_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SubmissionGraceGrant(Base):
    __tablename__ = "submission_grace_grants"
    __table_args__ = (
        Index("ix_grace_grants_task_student", "task_id", "student_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("paper_tasks.id"))
    workspace_id: Mapped[UUID | None] = mapped_column(ForeignKey("paper_workspaces.id"))
    student_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    granted_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(Text)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    consumed_submission_id: Mapped[UUID | None] = mapped_column(ForeignKey("formal_submissions.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TaskAuditLog(Base):
    __tablename__ = "task_audit_logs"
    __table_args__ = (
        CheckConstraint(
            "action IN ('extend_deadline', 'close', 'complete', 'archive', 'reopen', "
            "'grant_grace', 'revoke_grace', 'spec_upgrade')",
            name="ck_task_audit_action",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("paper_tasks.id"), index=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(32))
    target_student_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text, server_default="")
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FormatCheckResult(Base):
    """What the format checks found in one version. One row for each version of the checks."""
    __tablename__ = "format_check_results"
    __table_args__ = (
        UniqueConstraint("version_id", "checker_version", name="uq_format_check_results_version_checker"),
        CheckConstraint("status IN ('running','completed','failed')", name="ck_format_check_results_status"),
        CheckConstraint("(status = 'completed') = (items IS NOT NULL)", name="ck_format_check_results_items"),
        CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name="ck_format_check_results_error"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    version_id: Mapped[UUID] = mapped_column(ForeignKey("paper_versions.id"))
    file_sha256: Mapped[str] = mapped_column(CHAR(64))
    checker_version: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    error: Mapped[str | None] = mapped_column(Text)
    items: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FormatCheckBatch(Base):
    __tablename__ = "format_check_batches"
    __table_args__ = (Index("ix_format_check_batches_task_mentor", "task_id", "mentor_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("paper_tasks.id"))
    mentor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    checker_version: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FormatCheckBatchItem(Base):
    """One student in a batch, and the version that was to be checked when the mentor started it."""
    __tablename__ = "format_check_batch_items"
    __table_args__ = (
        UniqueConstraint("batch_id", "student_id", name="uq_format_check_batch_items_student"),
        CheckConstraint("mode IS NULL OR mode IN ('draft','final')", name="ck_format_check_batch_items_mode"),
        CheckConstraint("outcome IN ('pending','checked','uncheckable','no_paper')",
                        name="ck_format_check_batch_items_outcome"),
        CheckConstraint("coalesce(mode = 'final', false) = (submission_id IS NOT NULL)",
                        name="ck_format_check_batch_items_final"),
        CheckConstraint("(outcome = 'checked') = (result_id IS NOT NULL)", name="ck_format_check_batch_items_result"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    batch_id: Mapped[UUID] = mapped_column(ForeignKey("format_check_batches.id"))
    student_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    workspace_id: Mapped[UUID | None] = mapped_column(ForeignKey("paper_workspaces.id"))
    version_id: Mapped[UUID | None] = mapped_column(ForeignKey("paper_versions.id"), index=True)
    submission_id: Mapped[UUID | None] = mapped_column(ForeignKey("formal_submissions.id"))
    mode: Mapped[str | None] = mapped_column(String(8))
    outcome: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(Text)
    result_id: Mapped[UUID | None] = mapped_column(ForeignKey("format_check_results.id"))
