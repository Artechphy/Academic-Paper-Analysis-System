export type UserRole = 'student' | 'mentor' | 'secretary';

export type DegreeLevel = 'bachelor' | 'master' | 'doctor' | 'course' | 'general';

export interface Account {
  id: string;
  username: string;
  display_name: string;
  role: UserRole;
  student_no: string | null;
  department: string | null;
}

export interface LoginResponse {
  access_token: string;
  token_type: 'bearer';
  user: Account;
}

export interface ClassGroup {
  id: string;
  name: string;
  mentor_id: string;
  mentor_name: string;
  invite_code: string;
  invite_expires_at: string | null;
  status: 'active' | 'archived';
  member_count: number;
}

export interface ImportMembersResult {
  added_count: number;
  skipped_count: number;
  errors: string[];
}

export interface SpecTemplate {
  id: string;
  code: string;
  version: string;
  name: string;
  description: string | null;
  degree_level: DegreeLevel;
  is_default: boolean;
  /** Whether a task may use it. The format checks follow the master's specification only. */
  publishable: boolean;
  is_active: boolean;
  manual_checklist: string[];
  agent_constraints: string;
  created_at: string;
  updated_at: string;
}

export interface SpecSnapshot {
  id: string;
  source_rule_set_id: string | null;
  code: string;
  version: string;
  name: string;
  degree_level: string;
  sha256: string;
  manual_checklist: string[];
  agent_constraints: string;
  created_at: string;
}

export interface PaperTask {
  id: string;
  title: string;
  description: string | null;
  academic_term: string | null;
  degree_level: DegreeLevel;
  status: 'draft' | 'published' | 'closed' | 'completed' | 'archived';
  source_rule_set_id: string;
  active_spec_snapshot_id: string | null;
  active_spec_version: string | null;
  target_class_ids: string[];
  submit_deadline: string;
  submission_policy?: SubmissionPolicy | null;
  claimed_workspace_id: string | null;
  published_at: string | null;
}

export interface VersionSummary {
  id: string;
  version_no: number;
  file_name: string;
  file_ext: 'docx' | 'pdf';
  spec_snapshot_id: string;
  analysis_status: 'pending' | 'running' | 'completed' | 'failed';
  parse_error: string | null;
  note: string | null;
  /** Null for versions uploaded before students had to declare it. */
  ai_assisted: boolean | null;
  created_at: string;
}

export interface VersionUpload {
  file: File;
  note: string;
  aiAssisted: boolean;
}

export interface WorkspaceSummary {
  id: string;
  task_id: string;
  task_title: string;
  student_id: string;
  student_name: string;
  class_id: string | null;
  mentor_id: string | null;
  reviewer_id: string | null;
  status: 'in_progress' | 'submitted' | 'revision_requested' | 'reviewed';
  active_spec_snapshot_id: string | null;
  spec_changed: boolean;
  latest_version_no: number;
  latest_valid_version_id: string | null;
  versions: VersionSummary[];
}

export interface DocumentParagraph {
  index: number;
  section: string | null;
  page_no: number | null;
  role?: string | null;
  object_kind?: string | null;
  text: string;
  is_heading: boolean;
  heading_level: number | null;
  normalized_bbox?: NormalizedBbox | null;
  annotatable?: boolean;
}

export interface NormalizedBbox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface RenderSummary {
  paragraph_pages?: Record<number, number>;
  pagination_source?: 'saved' | 'flow';
  render_doc_id: string | null;
  page_count: number;
  pages: number[];
  block_counts: {
    paragraph?: number;
    table?: number;
    figure?: number;
    formula?: number;
  };
}

export interface VersionDetail extends VersionSummary {
  paragraphs: DocumentParagraph[];
  ir_summary: {
    page_count?: number | null;
    stats?: Record<string, unknown>;
  } | null;
  render_summary?: RenderSummary | null;
  preview_pdf_ready?: boolean;
  preview_page_count?: number | null;
}

export interface PendingGuidance {
  workspace_id: string;
  student_name: string;
  student_no: string | null;
  task_title: string;
  candidates: Pick<ClassGroup, 'id' | 'name' | 'mentor_name'>[];
}

export interface SubmissionPolicy {
  formats: ('docx' | 'pdf')[];
  mode: 'soft';
  allow_resubmit: boolean;
}

export interface TaskMaterial {
  id: string;
  file_name: string | null;
  author: string;
  created_at: string;
}

export interface TaskMaterials {
  task: PaperTask & {
    submission_policy: SubmissionPolicy;
  };
  snapshot: Pick<SpecSnapshot, 'id' | 'name' | 'version' | 'sha256' | 'manual_checklist' | 'agent_constraints'> | null;
  templates: TaskMaterial[];
}

/** A place in a version, to scroll to. */
/** Where a finding is: on a page of the preview, or only in a paragraph when there is no preview. */
export interface PaperFocus {
  version_id: string;
  paragraph_index: number | null;
  place: FormatCheckPlace | null;
}

export type WorkspaceEventKind =
  | 'issue_created'
  | 'issue_event'
  | 'version_uploaded'
  | 'analysis_completed'
  | 'analysis_failed'
  | 'review_finalized';

export interface WorkspaceRealtimeEvent {
  event_id: string;
  workspace_id: string;
  kind: WorkspaceEventKind;
  entity_id: string | null;
  version_id: string | null;
  action: string | null;
  actor_id: string | null;
  ts: string;
}

export interface WorkspaceResyncEvent {
  workspace_id: string;
  reason: 'cursor_expired' | 'subscriber_overflow' | 'listener_reconnected';
  ts: string;
}

export type RealtimeConnectionState = 'connecting' | 'live' | 'reconnecting' | 'error';

export interface SubmissionSnapshot {
  version_id: string;
  version_no: number;
  spec_snapshot_id: string;
  uploaded_spec_snapshot_id: string;
  spec_version: string;
  spec_name: string;
  spec_sha256: string;
  file_name: string;
  file_ext: 'docx' | 'pdf';
  file_size: number;
  file_sha256: string;
  submission_policy: SubmissionPolicy;
  is_overdue?: boolean;
  grace_grant?: {
    id: string;
    granted_by?: string;
    granted_by_name?: string | null;
    expires_at: string;
    reason: string;
  } | null;
}

export interface SubmissionSpecChanges extends SpecUpgradeDiff {
  summaries: string[];
}

export interface SubmissionPreview {
  version_id: string;
  version_no: number;
  spec_snapshot_id: string;
  uploaded_spec_snapshot_id: string;
  spec_changes: SubmissionSpecChanges | null;
  spec_version: string;
  spec_name: string;
  file_name: string;
  file_ext: 'docx' | 'pdf';
  file_size: number;
  file_sha256: string;
  submission_policy: SubmissionPolicy;
  submit_deadline: string;
  is_overdue: boolean;
  grace_grant?: {
    id: string;
    granted_by?: string;
    granted_by_name?: string | null;
    expires_at: string;
    reason: string;
  } | null;
  /** The self-check of this version as a final paper. Null when it was not checked. It never blocks submitting. */
  format_check: {
    status: 'running' | 'completed' | 'failed';
    error: string | null;
    remaining: number | null;
    spots: number | null;
    problems: { title: string; count: number }[];
  } | null;
  next_sequence: number;
  confirmation: string;
  snapshot: SubmissionSnapshot;
}

export interface FormalSubmission {
  id: string;
  workspace_id: string;
  task_id: string;
  student_id: string;
  sequence: number;
  version_id: string;
  spec_snapshot_id: string;
  confirmation: string;
  file_name: string;
  file_ext: 'docx' | 'pdf';
  file_size: number;
  sha256: string;
  is_overdue: boolean;
  snapshot: SubmissionSnapshot;
  submitted_by: string;
  submitted_at: string;
}

/** The only source for what a page shows as the result. Do not derive it from single reviews. */
export type DashboardStageFilter = 'all' | 'unclaimed' | 'not_submitted' | 'submitted';

export interface TaskDashboardRow {
  student_id: string;
  student_no: string | null;
  student_name: string;
  class_id: string | null;
  class_name: string | null;
  mentor_id: string | null;
  mentor_name: string | null;
  workspace_id: string | null;
  workspace_status: WorkspaceSummary['status'] | null;
  claimed: boolean;
  claimed_at: string | null;
  submission_status: 'unclaimed' | 'not_submitted' | 'submitted';
  submission_id: string | null;
  submission_sequence: number | null;
  submitted_at: string | null;
  is_overdue: boolean;
  file_name: string | null;
  spec_version: string | null;
  active_grace_grant?: {
    id: string;
    expires_at: string;
    reason: string;
  } | null;
}

export interface TaskDashboardResponse {
  task: {
    id: string;
    title: string;
    status: PaperTask['status'];
    degree_level: DegreeLevel;
    submit_deadline: string;
    active_spec_version: string | null;
  };
  summary: {
    total_students: number;
    claimed_count: number;
    unclaimed_count: number;
    submitted_count: number;
    not_submitted_count: number;
    overdue_count: number;
  };
  filters: {
    classes: { id: string; name: string }[];
    mentors: { id: string; name: string }[];
  };
  rows: TaskDashboardRow[];
}

export interface SpecUpgradeDiff {
  previous_version: string | null;
  new_version: string | null;
  checklist_added: string[];
  checklist_removed: string[];
  constraints_added: string[];
  constraints_removed: string[];
}

export interface ConfirmedConstraints {
  agent_constraints: string;
  constraints_confirmed: boolean;
}

export interface SpecUpgradeRecord {
  id: string;
  task_id: string;
  previous_snapshot_id: string;
  previous_version: string | null;
  new_snapshot_id: string;
  new_version: string | null;
  summary: string;
  diff: SpecUpgradeDiff;
  upgraded_by: string;
  upgraded_by_name: string | null;
  created_at: string;
}

export interface SpecUpgradeResponse {
  upgrade: SpecUpgradeRecord;
  previous_snapshot: SpecSnapshot;
  new_snapshot: SpecSnapshot;
  diff: SpecUpgradeDiff;
}

export interface GraceGrant {
  id: string;
  task_id: string;
  workspace_id: string | null;
  student_id: string;
  student_name: string | null;
  student_no: string | null;
  granted_by: string;
  granted_by_name: string | null;
  expires_at: string;
  reason: string;
  status: 'active' | 'consumed' | 'expired' | 'revoked';
  revoked_at: string | null;
  revoked_by: string | null;
  revoked_by_name: string | null;
  consumed_submission_id: string | null;
  created_at: string;
}

export interface TaskAuditLog {
  id: string;
  task_id: string;
  action: 'extend_deadline' | 'close' | 'complete' | 'archive' | 'reopen' | 'grant_grace' | 'revoke_grace' | 'spec_upgrade';
  actor_id: string;
  actor_name: string | null;
  target_student_id: string | null;
  target_student_name: string | null;
  reason: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface RoleTodoItem {
  id: string;
  kind: string;
  priority: 'high' | 'normal' | 'low';
  title: string;
  why: string;
  context: string;
  action_label: string;
  completion_hint: string;
  outcome_hint: string;
  task_id: string | null;
  workspace_id: string | null;
  submission_id: string | null;
  issue_id: string | null;
  meta: Record<string, unknown>;
}

export interface RoleTodosResponse {
  role: UserRole;
  summary: Record<string, number>;
  items: RoleTodoItem[];
}

export type FormatCheckMode = 'draft' | 'final';

export interface FormatCheckPlace {
  page_no: number;
  bbox: NormalizedBbox;
}

/** One place where something is wrong. */
export interface FormatCheckSpot {
  message: string;
  evidence: string[];
  section: string | null;
  paragraph_index: number | null;
  /** Null when the place is not certain, or when there is no preview. */
  place?: FormatCheckPlace | null;
}

/** All places with the same kind of error. */
export interface FormatCheckIssue {
  kind: string;
  spots: FormatCheckSpot[];
}

export interface FormatCheckItem {
  check: string;
  title: string;
  status: 'passed' | 'issues' | 'unreadable' | 'not_applicable';
  reason: string | null;
  issues: FormatCheckIssue[];
}

export interface FormatCheckCounts {
  /** Kinds of errors, and the places where they are. */
  remaining: number | null;
  spots: number | null;
  /** The next three are only given for what was formally submitted. */
  passed: number | null;
  checked: number | null;
  percent: number | null;
}

export interface FormatCheckResult extends FormatCheckCounts {
  status: 'running' | 'completed' | 'failed';
  error: string | null;
  mode: FormatCheckMode;
  checker_version: string;
  finished_at: string | null;
  scope: string;
  items: FormatCheckItem[];
  not_checked: { check: string; title: string; reason: string }[];
}

export interface FormatCheckRow extends FormatCheckCounts {
  student: { id: string; name: string; student_no: string | null };
  class_name: string;
  submitted: boolean;
  workspace_id: string | null;
  version_id: string | null;
  version_no: number | null;
  file_name: string | null;
  mode: FormatCheckMode | null;
  outcome: 'pending' | 'checked' | 'uncheckable' | 'no_paper';
  reason: string | null;
  not_checked: { check: string; title: string; reason: string }[];
  stale: boolean;
}

export interface FormatCheckBatch {
  id: string;
  task_id: string;
  created_at: string;
  running: boolean;
  total: number;
  done: number;
  rows: FormatCheckRow[];
  added_students: string[];
  scope: string;
}

export interface FileJob {
  job_id: string;
  status: 'queued' | 'running' | 'completed' | 'failed';
  error: string | null;
  export_name: string;
  done: number;
  total: number;
}
