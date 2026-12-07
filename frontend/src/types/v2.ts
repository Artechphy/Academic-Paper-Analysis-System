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
  };
  expected: string;
  actual: string;
  message: string;
}

export interface DocumentParagraph {
  index: number;
  section: string | null;
  page_no: number | null;
  text: string;
  is_heading: boolean;
  heading_level: number | null;
}

export interface VersionDetail extends VersionSummary {
  violations: ViolationItem[];
  paragraphs: DocumentParagraph[];
  ir_summary: {
    page_count?: number | null;
    stats?: Record<string, unknown>;
  } | null;
}
