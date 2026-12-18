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

export interface RuleItem {
  id: string;
  rule_set_id: string;
  rule_code: string;
  category: string;
  name: string;
  description: string;
  severity: 'error' | 'warning';
  applies_to: 'docx' | 'pdf' | 'both';
  params: Record<string, unknown>;
  enabled: boolean;
  sort_order: number;
}

export interface SpecTemplate {
  id: string;
  code: string;
  version: string;
  name: string;
  description: string | null;
  degree_level: DegreeLevel;
  is_default: boolean;
  is_active: boolean;
  rule_count: number;
  created_at: string;
  updated_at: string;
}

export interface SpecTemplateDetail extends SpecTemplate {
  manual_checklist: string[];
  rule_items: RuleItem[];
}

export interface SpecSnapshot {
  id: string;
  source_rule_set_id: string | null;
  code: string;
  version: string;
  name: string;
  degree_level: string;
  sha256: string;
  rule_count: number;
  rules_payload: RuleItem[];
  manual_checklist: string[];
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
  review_deadline: string | null;
  submission_policy?: SubmissionPolicy | null;
  claimed_workspace_id: string | null;
  published_at: string | null;
}

export interface RulebookEntry {
  rule_code: string;
  rule_name?: string;
  category?: string;
  tier?: string;
  severity?: string;
  status?: string;
  total_count?: number;
  affected_pages?: number[];
  summary?: string;
}

export interface VersionSummary {
  id: string;
  version_no: number;
  file_name: string;
  file_ext: 'docx' | 'pdf';
  spec_snapshot_id: string;
  analysis_status: 'pending' | 'running' | 'completed' | 'failed';
  verdict: 'pass' | 'fail' | 'error' | null;
  score: number | null;
  error_count: number;
  warning_count: number;
  parse_error: string | null;
  rulebook_summary: RulebookEntry[];
  note: string | null;
  created_at: string;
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
  needs_rejudge?: boolean;
  latest_version_no: number;
  latest_valid_version_id: string | null;
  versions: VersionSummary[];
}

export interface ViolationItem {
  id: string;
  rule_code: string;
  category: string;
  rule_name: string;
  severity: 'error' | 'warning';
  location: {
    page?: number;
    paragraph_index?: number;
    section?: string;
    excerpt?: string;
    confidence?: 'exact' | 'heuristic' | 'low';
    confidence_note?: string;
  };
  expected: string;
  actual: string;
  message: string;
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

export type RenderBlockKind = 'paragraph' | 'table' | 'figure' | 'formula';

export interface RenderImage {
  asset_sha256?: string;
  asset_mime?: string;
  asset_width?: number;
  asset_height?: number;
  fallback_reason?: string;
  occurrence_id?: string;
}

interface RenderObject extends RenderImage {
  paragraph_indices?: number[];
  caption_paragraph_index?: number;
  caption_position?: 'above' | 'below' | 'unknown';
  association_status?: string;
  extraction_method?: string;
}

export interface RenderTableCell {
  content?: ({rows: RenderTableCell[][]} | {text: string; images: RenderImage[]})[];
  images?: RenderImage[];
  text: string;
  row_index: number;
  col_index: number;
  rowspan: number;
  colspan: number;
  is_header: boolean;
}

export interface RenderTableDetail extends RenderObject {
  rows: RenderTableCell[][];
  row_count: number;
  col_count: number;
}

export interface RenderFigureDetail extends RenderObject {
  source_type?: string;
  subfigure_count?: number;
  members?: RenderImage[];
}

export interface RenderFormulaDetail {
  number?: string;
  ocr_text?: string | null;
  asset_sha256?: string;
  asset_mime?: string;
  asset_width?: number;
  asset_height?: number;
}

export interface NormalizedBbox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface RenderBlock {
  block_id: string;
  kind: RenderBlockKind;
  page_no: number | null;
  order: number;
  section_key: string | null;
  paragraph_index: number | null;
  text: string | null;
  is_heading: boolean | null;
  heading_level: number | null;
  caption: string | null;
  bbox: number[] | null;
  normalized_bbox?: NormalizedBbox | null;
  table: RenderTableDetail | null;
  figure: RenderFigureDetail | null;
  formula: RenderFormulaDetail | null;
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

export interface RenderBlocksPage {
  version_id: string;
  render_doc_id: string | null;
  page: number | null;
  total: number;
  page_count: number;
  pages: number[];
  items: RenderBlock[];
}

export interface VersionDetail extends VersionSummary {
  run_id: string | null;
  current_run_id: string | null;
  upload_snapshot_id: string;
  runs: { id: string; name: string; sha256: string; checked_at: string }[];
  violations: ViolationItem[];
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
  kind: 'template' | 'advice';
  body: string | null;
  file_name: string | null;
  author: string;
  class_name: string | null;
  class_id: string | null;
  created_at: string;
}

export interface TaskMaterials {
  task: PaperTask & {
    submission_policy: SubmissionPolicy;
    rubric_config: {id: string; label: string; weight: number}[];
  };
  snapshot: Pick<SpecSnapshot, 'id' | 'name' | 'version' | 'sha256' | 'manual_checklist' | 'rules_payload'> | null;
  templates: TaskMaterial[];
  advice: TaskMaterial[];
}

export interface IssueAnchor {
  anchor_kind?: 'paragraph' | 'pdf_bbox';
  coord_space?: 'source_pdf' | 'docx_preview_pdf';
  authored_by_role?: 'student' | 'mentor';
  version_id: string;
  run_id: string;
  paragraph_index?: number | null;
  page?: number | null;
  section?: string | null;
  excerpt?: string | null;
  bbox?: NormalizedBbox | number[] | null;
  normalized_bbox?: NormalizedBbox | null;
  quads?: [number, number, number, number][];
}

export type CreateIssuePayload =
  | {
      anchor_kind?: 'paragraph';
      version_id: string;
      run_id: string;
      paragraph_index: number;
      category: string;
      title: string;
      body: string;
    }
  | {
      anchor_kind: 'pdf_bbox';
      version_id: string;
      run_id: string;
      page: number;
      bbox: NormalizedBbox;
      quads?: [number, number, number, number][];
      excerpt?: string;
      paragraph_index?: number | null;
      category: string;
      title: string;
      body: string;
    };

export type IssueAction = 'comment' | 'request_review' | 'close' | 'reopen';
export type WorkspaceEventKind =
  | 'issue_created'
  | 'issue_event'
  | 'version_uploaded'
  | 'analysis_completed'
  | 'analysis_failed'
  | 'rejudge_completed'
  | 'review_finalized';

export interface WorkspaceRealtimeEvent {
  event_id: string;
  workspace_id: string;
  kind: WorkspaceEventKind;
  entity_id: string | null;
  version_id: string | null;
  action: IssueAction | null;
  actor_id: string | null;
  ts: string;
}

export interface WorkspaceResyncEvent {
  workspace_id: string;
  reason: 'cursor_expired' | 'subscriber_overflow' | 'listener_reconnected';
  ts: string;
}

export type RealtimeConnectionState = 'connecting' | 'live' | 'reconnecting' | 'error';

export interface WorkspaceIssue {
  id: string;
  source: 'manual' | 'auto';
  status: 'open' | 'awaiting_review' | 'pending_confirmation' | 'closed';
  title: string;
  body: string;
  category: string;
  rule_code: string | null;
  remaining: number | null;
  anchor: IssueAnchor;
  events: {
    id: number;
    version_no: number;
    version_id: string;
    run_id: string;
    action: IssueAction | 'create' | 'update' | 'uncertain';
    message: string;
    author: string;
    role?: string;
    created_at: string;
    remaining: number | null;
    anchor: IssueAnchor;
  }[];
}

export interface RubricDimension {
  id: string;
  label: string;
  weight: number;
}

export interface SubmissionSnapshot {
  version_id: string;
  version_no: number;
  run_id: string;
  spec_snapshot_id: string;
  spec_version: string;
  spec_name: string;
  spec_sha256: string;
  file_name: string;
  file_ext: 'docx' | 'pdf';
  file_size: number;
  file_sha256: string;
  verdict: 'pass' | 'fail' | 'error';
  score: number;
  error_count: number;
  warning_count: number;
  auto_open: number;
  manual_open: number;
  auto_issues: { id: string; rule_code: string | null; title: string; status: string; remaining: number | null }[];
  manual_issues: { id: string; title: string; category: string; status: string }[];
  rubric_config: RubricDimension[];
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

export interface SubmissionPreview {
  version_id: string;
  version_no: number;
  run_id: string;
  spec_snapshot_id: string;
  spec_version: string;
  spec_name: string;
  file_name: string;
  file_ext: 'docx' | 'pdf';
  file_size: number;
  file_sha256: string;
  verdict: 'pass' | 'fail' | 'error';
  score: number;
  error_count: number;
  warning_count: number;
  auto_open: number;
  manual_open: number;
  rubric_config: RubricDimension[];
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
  blind_review_mode?: 'single_blind' | 'double_blind' | 'arbitration' | null;
  blind_self_checklist?: string[];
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
  run_id: string;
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

export type FinalVerdict = 'approved' | 'revision_requested' | 'rejected';

export interface ReviewExcerpt {
  paragraph_index?: number | null;
  page?: number | null;
  text: string;
}

export interface FinalReview {
  id: string;
  workspace_id?: string;
  task_id?: string;
  submission_id: string;
  sequence?: number;
  round_no?: number;
  review_mode?: string;
  reviewer_id: string | null;
  reviewer_name?: string | null;
  status: 'draft' | 'submitted';
  verdict: FinalVerdict | null;
  scores: Record<string, number>;
  weighted_score: number | null;
  comment: string;
  excerpts: ReviewExcerpt[];
  submitted_at: string | null;
  created_at?: string;
  updated_at: string;
}

export interface CarriedDraft {
  submission_id: string;
  sequence: number;
  verdict: FinalVerdict | null;
  scores: Record<string, number>;
  weighted_score: number | null;
  comment: string;
  excerpts: ReviewExcerpt[];
  updated_at: string;
}

export interface ReviewQueueItem {
  workspace_id: string;
  task_id: string;
  task_title: string;
  student_id: string;
  student_name: string;
  student_no: string | null;
  class_id: string | null;
  class_name: string | null;
  workspace_status: WorkspaceSummary['status'];
  submission: FormalSubmission;
  review_state: 'unstarted' | 'draft' | 'submitted';
  review: FinalReview | null;
  carried_draft: CarriedDraft | null;
  resubmitted_since_draft: boolean;
  rubric_config: RubricDimension[];
  history_count: number;
}

export interface ReviewQueueResponse {
  counts: {
    total: number;
    pending: number;
    draft: number;
    reviewed: number;
  };
  items: ReviewQueueItem[];
}

export interface ReviewQueueDetail {
  submission: FormalSubmission;
  is_latest_submission: boolean;
  workspace: {
    id: string;
    task_id: string;
    task_title: string;
    student_id: string;
    student_name: string;
    student_no: string | null;
    class_id: string | null;
    class_name: string | null;
    status: WorkspaceSummary['status'];
  };
  review: FinalReview | null;
  carried_draft: CarriedDraft | null;
  resubmitted_since_draft: boolean;
  previous_reviews: FinalReview[];
  previous_submissions: FormalSubmission[];
  issues_summary: {
    auto_open: number;
    auto_closed: number;
    manual_open: number;
    manual_closed: number;
    items: {
      id: string;
      source: 'auto' | 'manual';
      rule_code: string | null;
      title: string;
      category: string;
      status: string;
      remaining: number | null;
      anchor: IssueAnchor;
    }[];
  };
  rubric_config: RubricDimension[];
  next_pending_submission_id: string | null;
}

export type ConsensusStatus =
  | 'not_applicable'
  | 'pending'
  | 'agreed'
  | 'disputed'
  | 'arbitrated';

export type DashboardStageFilter =
  | 'all'
  | 'unclaimed'
  | 'not_submitted'
  | 'submitted'
  | 'pending_review'
  | 'draft_review'
  | 'disputed'
  | 'arbitrated'
  | 'reviewed'
  | 'approved'
  | 'revision_requested'
  | 'rejected';

export interface TaskDashboardRow {
  student_id: string;
  student_no: string | null;
  student_name: string;
  class_id: string | null;
  class_name: string | null;
  mentor_id: string | null;
  mentor_name: string | null;
  reviewer_id: string | null;
  reviewer_name: string | null;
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
  auto_verdict: 'pass' | 'fail' | 'error' | null;
  auto_score: number | null;
  error_count: number | null;
  manual_open: number | null;
  review_status: 'not_ready' | 'pending' | 'draft' | 'disputed' | 'reviewed';
  review_verdict: FinalVerdict | null;
  weighted_score: number | null;
  review_comment: string | null;
  reviewed_at: string | null;
  round_no?: number | null;
  round_mode?: ReviewRoundMode | null;
  effective_reviewer_count?: number;
  submitted_review_count?: number;
  consensus_status?: ConsensusStatus;
  dispute_reason?: string | null;
  score_spread?: number | null;
  arbitration_triggered?: boolean;
  arbitration_round_no?: number | null;
  reviewer_summary?: string;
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
    review_deadline: string | null;
    active_spec_version: string | null;
  };
  summary: {
    total_students: number;
    claimed_count: number;
    unclaimed_count: number;
    submitted_count: number;
    not_submitted_count: number;
    overdue_count: number;
    compliance: {
      pass: number;
      fail: number;
      error: number;
      unsubmitted: number;
    };
    review_progress: {
      not_ready: number;
      pending: number;
      draft: number;
      disputed?: number;
      reviewed: number;
    };
    multi_round?: {
      total_rounds: number;
      agreed_count: number;
      disputed_count: number;
      arbitrated_count: number;
    };
    verdicts: {
      approved: number;
      revision_requested: number;
      rejected: number;
    };
    mentor_progress: {
      reviewer_id: string;
      reviewer_name: string;
      total: number;
      submitted: number;
      pending: number;
      draft: number;
      reviewed: number;
    }[];
  };
  filters: {
    classes: { id: string; name: string }[];
    mentors: { id: string; name: string }[];
  };
  rows: TaskDashboardRow[];
}

export interface SpecDiffChange {
  rule_code: string;
  rule_name: string;
  changes: Record<string, { before: unknown; after: unknown }>;
}

export interface SpecUpgradeDiff {
  previous_version: string;
  new_version: string;
  added: { rule_code: string; rule_name: string; severity?: string; enabled?: boolean }[];
  removed: { rule_code: string; rule_name: string }[];
  changed: SpecDiffChange[];
  checklist_added: string[];
  checklist_removed: string[];
  total_changes: number;
  has_changes: boolean;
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
  previous_snapshot: Omit<SpecSnapshot, 'rules_payload'>;
  new_snapshot: Omit<SpecSnapshot, 'rules_payload'>;
  diff: SpecUpgradeDiff;
  pending_rejudge_count: number;
}

export interface BatchRejudgeResponse {
  task_id: string;
  spec_snapshot_id: string;
  spec_version: string;
  total_eligible: number;
  rejudged_count: number;
  skipped_count: number;
  failed_count: number;
  items: {
    workspace_id: string;
    student_name: string;
    version_id: string;
    version_no: number;
    status: 'rejudged' | 'skipped' | 'failed';
    run_id?: string;
    verdict?: string;
    error_count?: number;
    error?: string;
  }[];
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

export interface DocxAssistantSession {
  id: string;
  check_run_id: string;
  paper_id: string;
  rule_set_id: string;
  file_name: string;
  target_file_name: string;
  file_ext: 'docx' | 'pdf';
  editable: boolean;
  version: number;
  verdict: 'pass' | 'fail' | 'error';
  score: number;
  error_count: number;
  warning_count: number;
  original_error_count: number;
  current_paragraphs: { index: number; text: string; role?: string; page_no?: number | null }[];
  rulebook: RulebookEntry[];
  changes: { paragraph_index: number; before_text?: string; after_text?: string; summary?: string }[];
  modified_paragraphs: number[];
  updated_at: string;
}

export type ReviewRoundMode = 'mentor_default' | 'single_blind' | 'double_blind' | 'arbitration';

export interface ReviewRoundAssignment {
  id: string;
  submission_id: string;
  workspace_id: string;
  reviewer_id: string;
  reviewer_name: string;
  blind_code: string;
  status: 'assigned' | 'in_progress' | 'submitted' | 'recused';
  recused_reason: string | null;
  assigned_at: string;
}

export interface ReviewRoundItem {
  id: string;
  task_id: string;
  round_no: number;
  mode: ReviewRoundMode;
  reviewers_per_paper: number;
  consensus_policy: Record<string, unknown>;
  reviewer_pool_ids: string[];
  draw_seed: string;
  status: 'draft' | 'locked' | 'completed';
  created_by: string;
  locked_at: string | null;
  created_at: string;
  updated_at: string;
  counts: {
    total: number;
    assigned: number;
    in_progress: number;
    submitted: number;
    recused: number;
  };
  assignments: ReviewRoundAssignment[];
}

export interface ReviewRoundsResponse {
  task_id: string;
  available_reviewers: {
    id: string;
    username: string;
    display_name: string;
    department: string | null;
  }[];
  rounds: ReviewRoundItem[];
}

export interface DrawPreviewResponse {
  round_id: string;
  draw_seed: string;
  solvable: boolean;
  total_submissions: number;
  assignments: {
    submission_id: string;
    blind_code: string;
    reviewer_id: string;
    reviewer_name: string;
  }[];
  workload: {
    reviewer_id: string;
    reviewer_name: string;
    round_assigned: number;
    historical_assigned: number;
  }[];
  conflicts: {
    submission_id: string;
    required: number;
    eligible_count: number;
    excluded_reasons: Record<string, string[]>;
  }[];
}

export interface ReviewDrawAuditLog {
  id: string;
  task_id: string;
  round_id: string;
  assignment_id: string | null;
  actor_id: string;
  actor_name: string;
  action: 'create_round' | 'preview_draw' | 'lock_draw' | 'recuse' | 'reassign';
  reason: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface BlindReviewItem {
  assignment_id: string;
  round_id: string;
  round_no: number;
  mode: ReviewRoundMode;
  blind_code: string;
  status: 'assigned' | 'in_progress' | 'submitted' | 'recused';
  task_id: string;
  task_title: string;
  submission_id: string;
  submission_sequence: number;
  submitted_at: string | null;
  is_overdue: boolean;
  file_ext: 'docx' | 'pdf';
  file_size: number;
  spec_version: string | null;
  spec_name: string | null;
  auto_verdict: 'pass' | 'fail' | 'error' | null;
  auto_score: number | null;
  error_count: number;
  warning_count: number;
  auto_issues: {
    id: string;
    rule_code: string | null;
    title: string;
    status: string;
    remaining: number | null;
  }[];
  rubric_config: RubricDimension[];
  review_state: 'unstarted' | 'draft' | 'submitted';
  review: {
    id: string;
    round_no: number;
    status: 'draft' | 'submitted';
    verdict: FinalVerdict | null;
    scores: Record<string, number>;
    weighted_score: number | null;
    comment: string;
    excerpts: ReviewExcerpt[];
    submitted_at: string | null;
    updated_at: string | null;
  } | null;
  assigned_at: string | null;
}

export interface BlindReviewQueueResponse {
  counts: {
    total: number;
    pending: number;
    draft: number;
    reviewed: number;
  };
  items: BlindReviewItem[];
}

export interface BlindConsensusSummary {
  round_no: number | null;
  round_mode: ReviewRoundMode | null;
  effective_reviewer_count: number;
  submitted_review_count: number;
  consensus_status: ConsensusStatus;
  arbitration_triggered: boolean;
  final_verdict: FinalVerdict | null;
}

export interface SubmissionConsensusItem {
  submission_id: string;
  workspace_id: string | null;
  workspace_status?: WorkspaceSummary['status'] | null;
  student_name: string;
  student_no: string | null;
  submission_sequence: number;
  round_no: number | null;
  round_mode: ReviewRoundMode | null;
  effective_reviewer_count: number;
  submitted_review_count: number;
  consensus_status: ConsensusStatus;
  dispute_reason: string | null;
  score_spread: number | null;
  arbitration_triggered: boolean;
  arbitration_round_no: number | null;
  final_verdict: FinalVerdict | null;
  final_weighted_score: number | null;
  finalized_at: string | null;
  reviewer_summary: string;
  reviewer_breakdown: {
    round_no: number;
    round_mode: ReviewRoundMode;
    assignment_id: string;
    blind_code: string;
    reviewer_id: string;
    reviewer_name: string;
    status: string;
    verdict: FinalVerdict | null;
    weighted_score: number | null;
    comment: string | null;
    submitted_at: string | null;
  }[];
}

export interface TaskConsensusResponse {
  task_id: string;
  counts: {
    total_submissions: number;
    not_applicable: number;
    pending: number;
    agreed: number;
    disputed: number;
    arbitrated: number;
  };
  items: SubmissionConsensusItem[];
}
