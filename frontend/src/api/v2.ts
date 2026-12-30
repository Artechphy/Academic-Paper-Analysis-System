import type {
  Account,
  DashboardStageFilter,
  FileJob,
  FormalSubmission,
  FormatCheckBatch,
  FormatCheckResult,
  GraceGrant,
  RoleTodosResponse,
  SpecUpgradeRecord,
  SpecUpgradeResponse,
  SubmissionPreview,
  TaskAuditLog,
  TaskDashboardResponse,
  ClassGroup,
  ConfirmedConstraints,
  DegreeLevel,
  ImportMembersResult,
  LoginResponse,
  PaperTask,
  SubmissionPolicy,
  TaskMaterial,
  TaskMaterials,
  PendingGuidance,
  SpecSnapshot,
  SpecTemplate,
  VersionDetail,
  VersionUpload,
  WorkspaceSummary,
} from '../types/v2';

const TOKEN_KEY = 'paper_platform_v2_token';

export function getStoredToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    sessionStorage.setItem(TOKEN_KEY, token);
  } else {
    sessionStorage.removeItem(TOKEN_KEY);
  }
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const response = await fetch(`/api/v2${path}`, { ...init, headers });
  if (!response.ok) {
    let detail = `请求失败 (${response.status})`;
    try {
      const data = await response.json();
      if (typeof data?.detail === 'string') {
        detail = data.detail;
      } else if (Array.isArray(data?.detail) && data.detail[0]?.msg) {
        detail = data.detail[0].msg;
      }
    } catch {
      // Ignore non-JSON error payloads.
    }
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

/** Ask for a file. It comes back at once if it was made before, otherwise after its job is done. */
async function makeFile(path: string, signal: AbortSignal, onProgress?: (job: FileJob) => void) {
  const get = (target: string, init?: RequestInit) =>
    fetch(`/api/v2${target}`, {
      ...init, signal, headers: { Authorization: `Bearer ${getStoredToken()}`, 'Content-Type': 'application/json' },
    });
  const check = async (response: Response) => {
    if (response.ok) return response;
    const problem = await response.json().catch(() => null);
    throw new ApiError(response.status, typeof problem?.detail === 'string' ? problem.detail : `生成失败 (${response.status})`);
  };
  let response = await check(await get(path, { method: 'POST' }));
  if (response.status === 202) {
    let job = (await response.json()) as FileJob;
    while (job.status === 'queued' || job.status === 'running') {
      onProgress?.(job);
      await new Promise((resolve) => window.setTimeout(resolve, 1000));
      job = (await (await check(await get(`${path}/jobs/${job.job_id}`))).json()) as FileJob;
    }
    if (job.status === 'failed') throw new ApiError(503, job.error ?? '生成失败，请重试');
    response = await check(await get(`${path}/jobs/${job.job_id}/download`));
  }
  const encoded = response.headers.get('Content-Disposition')?.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  return { blob: await response.blob(), filename: encoded ? decodeURIComponent(encoded) : '下载文件' };
}

const formatCheckPath = (workspaceId: string, versionId: string) =>
  `/workspaces/${workspaceId}/versions/${versionId}/format-check`;

export const apiV2 = {
  startFormatCheck(workspaceId: string, versionId: string) {
    return request<FormatCheckResult>(formatCheckPath(workspaceId, versionId), { method: 'POST' });
  },
  getFormatCheck(workspaceId: string, versionId: string) {
    return request<FormatCheckResult>(formatCheckPath(workspaceId, versionId));
  },
  makeFormatCheckPdf(workspaceId: string, versionId: string, signal: AbortSignal) {
    return makeFile(`${formatCheckPath(workspaceId, versionId)}/pdf`, signal);
  },
  startFormatCheckBatch(taskId: string) {
    return request<FormatCheckBatch>(`/tasks/${taskId}/format-check-batches`, { method: 'POST' });
  },
  latestFormatCheckBatch(taskId: string) {
    return request<FormatCheckBatch>(`/tasks/${taskId}/format-check-batches/latest`);
  },
  makeFormatCheckPackage(batchId: string, signal: AbortSignal, onProgress: (job: FileJob) => void) {
    return makeFile(`/format-check-batches/${batchId}/package`, signal, onProgress);
  },
  issueSetup(data: {
    action: 'create' | 'reset'; role: 'student' | 'mentor'; username: string;
    student_no: string | null; display_name: string;
  }) {
    return request<{code: string; expires_at: string}>('/auth/setup-codes', {
      method: 'POST', body: JSON.stringify(data),
    });
  },
  setAccountActive(data: {
    active: boolean; role: 'student' | 'mentor'; username: string; student_no: string | null; display_name: string;
  }) {
    return request<{active: boolean}>('/auth/account-state', { method: 'POST', body: JSON.stringify(data) });
  },
  setPassword(username: string, code: string, password: string) {
    return request<{updated: boolean}>('/auth/set-password', {
      method: 'POST', body: JSON.stringify({ username, code, password }),
    });
  },
  login(username: string, password: string) {
    return request<LoginResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    });
  },
  me() {
    return request<Account>('/auth/me');
  },
  listClasses() {
    return request<ClassGroup[]>('/classes');
  },
  createClass(name: string) {
    return request<ClassGroup>('/classes', {
      method: 'POST',
      body: JSON.stringify({ name }),
    });
  },
  joinClass(invite_code: string) {
    return request<ClassGroup>('/classes/join', {
      method: 'POST',
      body: JSON.stringify({ invite_code }),
    });
  },
  listGuidance() {
    return request<PendingGuidance[]>('/guidance');
  },
  assignGuidance(workspaceId: string, class_id: string) {
    return request<{workspace_id: string; class_id: string}>(`/guidance/${workspaceId}`, {
      method: 'PUT', body: JSON.stringify({ class_id }),
    });
  },
  resetInvite(classId: string) {
    return request<ClassGroup>(`/classes/${classId}/reset-invite`, { method: 'POST' });
  },
  removeMember(classId: string, studentId: string) {
    return request<{removed: boolean}>(`/classes/${classId}/members/${studentId}`, { method: 'DELETE' });
  },
  listClassMembers(classId: string) {
    return request<Account[]>(`/classes/${classId}/members`);
  },
  importClassMembers(classId: string, students: { student_no: string; username: string; display_name: string }[]) {
    return request<ImportMembersResult>(`/classes/${classId}/members/import`, {
      method: 'POST',
      body: JSON.stringify({ students }),
    });
  },
  listSpecTemplates() {
    return request<SpecTemplate[]>('/spec-templates');
  },
  cloneSpecTemplate(payload: {
    code: string;
    version: string;
    name: string;
    source_rule_set_id: string;
  }) {
    return request<SpecTemplate>('/spec-templates', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  getSpecSnapshot(snapshotId: string) {
    return request<SpecSnapshot>(`/spec-snapshots/${snapshotId}`);
  },
  listTasks() {
    return request<PaperTask[]>('/tasks');
  },
  materials(id: string) {
    return request<TaskMaterials>(`/tasks/${id}/materials`);
  },
  publishTemplate(id: string, body: FormData) {
    return request<TaskMaterial>(`/tasks/${id}/materials/templates`, { method: 'POST', body });
  },
  async materialFile(taskId: string, id: string) {
    const response = await fetch(`/api/v2/tasks/${taskId}/materials/${id}/file`, {
      headers: { Authorization: `Bearer ${getStoredToken()}` },
    });
    if (!response.ok) throw new ApiError(response.status, '附件不可用，请刷新资料并检查权限');
    return response.blob();
  },
  createTask(payload: {
    title: string;
    description?: string;
    academic_term?: string;
    degree_level: DegreeLevel;
    source_rule_set_id: string;
    target_class_ids: string[];
    submit_deadline: string;
    submission_policy?: SubmissionPolicy;
  }) {
    return request<PaperTask>('/tasks', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  publishTask(taskId: string, payload: ConfirmedConstraints) {
    return request<PaperTask>(`/tasks/${taskId}/publish`, { method: 'POST', body: JSON.stringify(payload) });
  },
  claimTask(taskId: string) {
    return request<WorkspaceSummary>(`/tasks/${taskId}/claim`, { method: 'POST' });
  },
  listWorkspaces() {
    return request<WorkspaceSummary[]>('/workspaces');
  },
  getWorkspace(workspaceId: string) {
    return request<WorkspaceSummary>(`/workspaces/${workspaceId}`);
  },
  uploadVersion(workspaceId: string, upload: VersionUpload) {
    const form = new FormData();
    form.append('file', upload.file);
    form.append('ai_assisted', String(upload.aiAssisted));
    if (upload.note.trim()) {
      form.append('note', upload.note.trim());
    }
    return request<{
      version_id: string;
      version_no: number;
      spec_snapshot_id: string;
      analysis_status: string;
    }>(`/workspaces/${workspaceId}/versions`, {
      method: 'POST',
      body: form,
    });
  },
  reanalyzeVersion(workspaceId: string, versionId: string) {
    return request<{ version_id: string; version_no: number }>(
      `/workspaces/${workspaceId}/versions/${versionId}/reanalyze`, { method: 'POST' },
    );
  },
  sourcePdfUrl(workspaceId: string, versionId: string) {
    return `/api/v2/workspaces/${workspaceId}/versions/${versionId}/source-pdf`;
  },
  workspaceEventsUrl(workspaceId: string) {
    return `/api/v2/workspaces/${workspaceId}/events/stream`;
  },
  getVersion(workspaceId: string, versionId: string) {
    return request<VersionDetail>(`/workspaces/${workspaceId}/versions/${versionId}`);
  },
  previewSubmission(workspaceId: string, versionId: string) {
    return request<SubmissionPreview>(
      `/workspaces/${workspaceId}/submissions/preview?version_id=${encodeURIComponent(versionId)}`,
    );
  },
  confirmSubmission(workspaceId: string, versionId: string, confirmation: string) {
    return request<FormalSubmission>(`/workspaces/${workspaceId}/submissions`, {
      method: 'POST',
      body: JSON.stringify({ version_id: versionId, confirmation }),
    });
  },
  listSubmissions(workspaceId: string) {
    return request<FormalSubmission[]>(`/workspaces/${workspaceId}/submissions`);
  },
  async downloadSubmissionOriginal(workspaceId: string, submissionId: string): Promise<Blob> {
    const response = await fetch(
      `/api/v2/workspaces/${workspaceId}/submissions/${submissionId}/original`,
      { headers: { Authorization: `Bearer ${getStoredToken()}` } },
    );
    if (!response.ok) {
      throw new ApiError(response.status, `正式交付原件下载失败 (${response.status})`);
    }
    return response.blob();
  },
  getTaskDashboard(
    taskId: string,
    params: { class_id?: string; mentor_id?: string; stage?: DashboardStageFilter; q?: string } = {},
  ) {
    const query = new URLSearchParams();
    if (params.class_id) query.set('class_id', params.class_id);
    if (params.mentor_id) query.set('mentor_id', params.mentor_id);
    if (params.stage && params.stage !== 'all') query.set('stage', params.stage);
    if (params.q?.trim()) query.set('q', params.q.trim());
    const qs = query.toString();
    return request<TaskDashboardResponse>(`/tasks/${taskId}/dashboard${qs ? `?${qs}` : ''}`);
  },
  async exportTaskDashboard(
    taskId: string,
    format: 'csv' | 'xlsx',
    params: { class_id?: string; mentor_id?: string; stage?: DashboardStageFilter; q?: string } = {},
  ): Promise<Blob> {
    const query = new URLSearchParams({ format });
    if (params.class_id) query.set('class_id', params.class_id);
    if (params.mentor_id) query.set('mentor_id', params.mentor_id);
    if (params.stage && params.stage !== 'all') query.set('stage', params.stage);
    if (params.q?.trim()) query.set('q', params.q.trim());
    const response = await fetch(`/api/v2/tasks/${taskId}/dashboard/export?${query.toString()}`, {
      headers: { Authorization: `Bearer ${getStoredToken()}` },
    });
    if (!response.ok) {
      throw new ApiError(response.status, `导出汇总失败 (${response.status})`);
    }
    return response.blob();
  },
  upgradeTaskSpec(
    taskId: string,
    payload: {
      version: string;
      summary: string;
      base?: 'current_snapshot' | 'template';
      source_rule_set_id?: string | null;
      manual_checklist?: string[] | null;
    } & ConfirmedConstraints,
  ) {
    return request<SpecUpgradeResponse>(`/tasks/${taskId}/spec-upgrades`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  listTaskSpecUpgrades(taskId: string) {
    return request<SpecUpgradeRecord[]>(`/tasks/${taskId}/spec-upgrades`);
  },
  updateTaskLifecycle(
    taskId: string,
    payload: {
      submit_deadline?: string;
      status?: 'published' | 'closed' | 'completed' | 'archived';
      reason?: string;
    },
  ) {
    return request<PaperTask>(`/tasks/${taskId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },
  createGraceGrant(taskId: string, payload: { student_id: string; expires_at: string; reason: string }) {
    return request<GraceGrant>(`/tasks/${taskId}/grace-grants`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  listGraceGrants(taskId: string) {
    return request<GraceGrant[]>(`/tasks/${taskId}/grace-grants`);
  },
  revokeGraceGrant(taskId: string, grantId: string) {
    return request<GraceGrant>(`/tasks/${taskId}/grace-grants/${grantId}`, { method: 'DELETE' });
  },
  listTaskAuditLogs(taskId: string) {
    return request<TaskAuditLog[]>(`/tasks/${taskId}/audit-logs`);
  },
  getTodos() {
    return request<RoleTodosResponse>('/todos');
  },
};
