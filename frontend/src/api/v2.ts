import type {
  Account,
  BlindConsensusSummary,
  BlindReviewItem,
  BlindReviewQueueResponse,
  CommentDraft,
  CommentImport,
  CreateIssuePayload,
  DraftDecision,
  DashboardStageFilter,
  DrawPreviewResponse,
  FinalReview,
  FinalVerdict,
  FileJob,
  FormalSubmission,
  FormatCheckBatch,
  FormatCheckMode,
  FormatCheckResult,
  GraceGrant,
  IssueAction,
  ReviewDrawAuditLog,
  ReviewExcerpt,
  ReviewQueueDetail,
  ReviewQueueResponse,
  ReviewRoundItem,
  ReviewRoundMode,
  ReviewRoundsResponse,
  RoleTodosResponse,
  RubricDimension,
  SpecUpgradeRecord,
  SpecUpgradeResponse,
  SubmissionPreview,
  TaskAuditLog,
  TaskConsensusResponse,
  TaskDashboardResponse,
  WorkspaceIssue,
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
  RenderBlockKind,
  RenderBlocksPage,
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

async function downloadPackage(path: string): Promise<{ blob: Blob; filename: string }> {
  const response = await fetch(`/api/v2${path}`, { headers: { Authorization: `Bearer ${getStoredToken()}` } });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(
      response.status,
      typeof body?.detail === 'string' ? body.detail : `下载包生成失败 (${response.status})`,
    );
  }
  const encoded = response.headers.get('Content-Disposition')?.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  return { blob: await response.blob(), filename: encoded ? decodeURIComponent(encoded) : '下载包.zip' };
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
async function makeFile(path: string, body: object | null, signal: AbortSignal, onProgress?: (job: FileJob) => void) {
  const get = (target: string, init?: RequestInit) =>
    fetch(`/api/v2${target}`, {
      ...init, signal, headers: { Authorization: `Bearer ${getStoredToken()}`, 'Content-Type': 'application/json' },
    });
  const check = async (response: Response) => {
    if (response.ok) return response;
    const problem = await response.json().catch(() => null);
    throw new ApiError(response.status, typeof problem?.detail === 'string' ? problem.detail : `生成失败 (${response.status})`);
  };
  let response = await check(await get(path, { method: 'POST', body: body && JSON.stringify(body) }));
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
  startFormatCheck(workspaceId: string, versionId: string, mode: FormatCheckMode) {
    return request<FormatCheckResult>(`${formatCheckPath(workspaceId, versionId)}?mode=${mode}`, { method: 'POST' });
  },
  getFormatCheck(workspaceId: string, versionId: string, mode: FormatCheckMode) {
    return request<FormatCheckResult>(`${formatCheckPath(workspaceId, versionId)}?mode=${mode}`);
  },
  makeFormatCheckPdf(workspaceId: string, versionId: string, mode: FormatCheckMode, signal: AbortSignal) {
    return makeFile(`${formatCheckPath(workspaceId, versionId)}/pdf`, { mode }, signal);
  },
  startFormatCheckBatch(taskId: string) {
    return request<FormatCheckBatch>(`/tasks/${taskId}/format-check-batches`, { method: 'POST' });
  },
  latestFormatCheckBatch(taskId: string) {
    return request<FormatCheckBatch>(`/tasks/${taskId}/format-check-batches/latest`);
  },
  makeFormatCheckPackage(batchId: string, signal: AbortSignal, onProgress: (job: FileJob) => void) {
    return makeFile(`/format-check-batches/${batchId}/package`, null, signal, onProgress);
  },
  issueSetup(data: {
    action: 'create' | 'reset'; role: 'student' | 'mentor'; username: string;
    student_no: string | null; display_name: string;
  }) {
    return request<{code: string; expires_at: string}>('/auth/setup-codes', {
      method: 'POST', body: JSON.stringify(data),
    });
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
    degree_level: DegreeLevel;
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
  publishMaterial(id: string, kind: 'templates' | 'advice', body: FormData) {
    return request<TaskMaterial>(`/tasks/${id}/materials/${kind}`, { method: 'POST', body });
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
    review_deadline?: string;
    submission_policy?: SubmissionPolicy;
    rubric_config?: RubricDimension[];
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
    form.append('responses', JSON.stringify(upload.responses));
    form.append('expected_issue_ids', JSON.stringify(upload.expectedIssueIds));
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
  listIssues(workspaceId: string) {
    return request<WorkspaceIssue[]>(`/workspaces/${workspaceId}/issues`);
  },
  listCommentImports(workspaceId: string) {
    return request<CommentImport[]>(`/workspaces/${workspaceId}/comment-imports`);
  },
  importComments(workspaceId: string, versionId: string, file: File) {
    const form = new FormData();
    form.append('file', file);
    return request<CommentImport>(`/workspaces/${workspaceId}/versions/${versionId}/comment-imports`, {
      method: 'POST', body: form,
    });
  },
  decideCommentDraft(draftId: string, data: DraftDecision) {
    return request<CommentDraft>(`/comment-drafts/${draftId}/decision`, {
      method: 'POST', body: JSON.stringify(data),
    });
  },
  createIssue(workspaceId: string, data: CreateIssuePayload) {
    return request<WorkspaceIssue>(`/workspaces/${workspaceId}/issues`, {
      method: 'POST', body: JSON.stringify(data),
    });
  },
  createQuestion(workspaceId: string, data: CreateIssuePayload) {
    return request<WorkspaceIssue>(`/workspaces/${workspaceId}/questions`, {
      method: 'POST', body: JSON.stringify(data),
    });
  },
  sourcePdfUrl(workspaceId: string, versionId: string) {
    return `/api/v2/workspaces/${workspaceId}/versions/${versionId}/source-pdf`;
  },
  async exportVersionAnnotatedPdf(
    workspaceId: string,
    versionId: string,
    options: {
      pageMode?: 'issues_only' | 'full';
      signal?: AbortSignal;
      onStatus?: (status: 'queued' | 'running') => void;
    } = {},
  ): Promise<{ blob: Blob; filename: string | null }> {
    const parseFilename = (res: Response): string | null => {
      const disposition = res.headers.get('Content-Disposition') ?? '';
      const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
      if (utf8Match?.[1]) {
        try {
          return decodeURIComponent(utf8Match[1]);
        } catch {
          return null;
        }
      }
      return null;
    };

    const sleepWithSignal = (ms: number, signal?: AbortSignal) =>
      new Promise<void>((resolve, reject) => {
        if (signal?.aborted) {
          reject(new DOMException('Aborted', 'AbortError'));
          return;
        }
        const timer = window.setTimeout(() => {
          signal?.removeEventListener('abort', onAbort);
          resolve();
        }, ms);
        const onAbort = () => {
          window.clearTimeout(timer);
          reject(new DOMException('Aborted', 'AbortError'));
        };
        signal?.addEventListener('abort', onAbort, { once: true });
      });

    const baseUrl = `/api/v2/workspaces/${workspaceId}/versions/${versionId}/annotated-pdf`;
    const response = await fetch(baseUrl, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${getStoredToken()}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ page_mode: options.pageMode ?? 'issues_only' }),
      signal: options.signal,
    });

    if (response.status === 200) {
      return { blob: await response.blob(), filename: parseFilename(response) };
    }

    if (response.status === 202) {
      const queued = (await response.json()) as {
        job_id: string;
        status: 'queued' | 'running' | 'completed' | 'failed';
        export_name?: string;
      };
      options.onStatus?.(queued.status === 'running' ? 'running' : 'queued');
      const jobUrl = `${baseUrl}/jobs/${encodeURIComponent(queued.job_id)}`;
      const maxAttempts = 200;
      for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
        await sleepWithSignal(600, options.signal);
        const statusRes = await fetch(jobUrl, {
          headers: { Authorization: `Bearer ${getStoredToken()}` },
          signal: options.signal,
        });
        if (!statusRes.ok) {
          let detail = `查询批注版导出进度失败 (${statusRes.status})`;
          try {
            const parsed = (await statusRes.json()) as { detail?: string };
            if (parsed.detail) detail = parsed.detail;
          } catch {
            // ignore
          }
          throw new ApiError(statusRes.status, detail);
        }
        const jobState = (await statusRes.json()) as {
          status: 'queued' | 'running' | 'completed' | 'failed';
          error?: string | null;
          export_name?: string;
        };
        if (jobState.status === 'completed') {
          const dlRes = await fetch(`${jobUrl}/download`, {
            headers: { Authorization: `Bearer ${getStoredToken()}` },
            signal: options.signal,
          });
          if (!dlRes.ok) {
            throw new ApiError(dlRes.status, `下载批注版 PDF 失败 (${dlRes.status})`);
          }
          return {
            blob: await dlRes.blob(),
            filename: parseFilename(dlRes) ?? jobState.export_name ?? queued.export_name ?? null,
          };
        }
        if (jobState.status === 'failed') {
          throw new ApiError(409, jobState.error || '批注版 PDF 生成失败');
        }
        options.onStatus?.(jobState.status);
      }
      throw new ApiError(504, '批注版 PDF 生成超时，请稍后重试');
    }

    let detail = `导出批注版 PDF 失败 (${response.status})`;
    try {
      const parsed = (await response.json()) as { detail?: string };
      if (parsed.detail) detail = parsed.detail;
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(response.status, detail);
  },
  downloadStudentPackage(workspaceId: string, versionId: string) {
    return downloadPackage(`/workspaces/${workspaceId}/package?version_id=${versionId}`);
  },
  downloadReviewPackage(workspaceId: string, versionId: string) {
    return downloadPackage(`/workspaces/${workspaceId}/review-package?version_id=${versionId}`);
  },
  downloadBlindPackage(assignmentId: string) {
    return downloadPackage(`/blind-reviews/${assignmentId}/package`);
  },
  workspaceEventsUrl(workspaceId: string) {
    return `/api/v2/workspaces/${workspaceId}/events/stream`;
  },
  issueEvent(workspaceId: string, id: string, version_id: string, action: Exclude<IssueAction, 'respond'>, message: string) {
    return request<WorkspaceIssue>(`/workspaces/${workspaceId}/issues/${id}/events`, {
      method: 'POST', body: JSON.stringify({ version_id, action, message }),
    });
  },
  getVersion(workspaceId: string, versionId: string) {
    return request<VersionDetail>(`/workspaces/${workspaceId}/versions/${versionId}`);
  },
  listVersionBlocks(
    workspaceId: string,
    versionId: string,
    params: {
      page?: number;
      section?: string;
      kind?: RenderBlockKind;
      limit?: number;
      offset?: number;
    } = {},
    signal?: AbortSignal,
  ) {
    const query = new URLSearchParams();
    if (params.page !== undefined) query.set('page', String(params.page));
    if (params.section) query.set('section', params.section);
    if (params.kind) query.set('kind', params.kind);
    if (params.limit !== undefined) query.set('limit', String(params.limit));
    if (params.offset !== undefined) query.set('offset', String(params.offset));
    const qs = query.toString();
    return request<RenderBlocksPage>(
      `/workspaces/${workspaceId}/versions/${versionId}/blocks${qs ? `?${qs}` : ''}`,
      { signal },
    );
  },
  async fetchVersionAsset(
    workspaceId: string,
    versionId: string,
    sha256: string,
    signal?: AbortSignal,
  ): Promise<Blob> {
    const token = getStoredToken();
    const headers = new Headers();
    if (token) {
      headers.set('Authorization', `Bearer ${token}`);
    }
    const response = await fetch(
      `/api/v2/workspaces/${workspaceId}/versions/${versionId}/assets/${sha256}`,
      { headers, signal },
    );
    if (!response.ok) {
      throw new ApiError(response.status, `渲染资产加载失败 (${response.status})`);
    }
    return response.blob();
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
  listWorkspaceReviews(workspaceId: string) {
    return request<FinalReview[]>(`/workspaces/${workspaceId}/reviews`);
  },
  listReviewQueue(params: { task_id?: string; status?: 'all' | 'pending' | 'reviewed' } = {}) {
    const query = new URLSearchParams();
    if (params.task_id) query.set('task_id', params.task_id);
    if (params.status) query.set('status', params.status);
    const qs = query.toString();
    return request<ReviewQueueResponse>(`/review-queue${qs ? `?${qs}` : ''}`);
  },
  getReviewQueueDetail(submissionId: string) {
    return request<ReviewQueueDetail>(`/review-queue/${submissionId}`);
  },
  saveReviewDraft(
    submissionId: string,
    payload: {
      verdict?: FinalVerdict | null;
      scores: Record<string, number | null>;
      comment: string;
      excerpts: ReviewExcerpt[];
    },
  ) {
    return request<FinalReview>(`/submissions/${submissionId}/review/draft`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },
  submitFinalReview(
    submissionId: string,
    payload: {
      verdict: FinalVerdict;
      scores: Record<string, number>;
      ai_assisted: boolean;
      comment: string;
      excerpts: ReviewExcerpt[];
      create_issue?: boolean;
    },
  ) {
    return request<{
      review: FinalReview;
      workspace_status: WorkspaceSummary['status'];
      next_pending_submission_id: string | null;
    }>(`/submissions/${submissionId}/review/submit`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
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
  // Spec upgrades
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
  // P3.2 Task lifecycle, grace grants, audit logs
  updateTaskLifecycle(
    taskId: string,
    payload: {
      submit_deadline?: string;
      review_deadline?: string;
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
  // P3.3 Role todos
  getTodos() {
    return request<RoleTodosResponse>('/todos');
  },
  // V2.1-S3 / S4 Multi-round blind review draw, consensus & arbitration
  listReviewRounds(taskId: string) {
    return request<ReviewRoundsResponse>(`/tasks/${taskId}/review-rounds`);
  },
  getTaskReviewConsensus(taskId: string) {
    return request<TaskConsensusResponse>(`/tasks/${taskId}/review-rounds/consensus`);
  },
  createReviewRound(
    taskId: string,
    payload: {
      mode: ReviewRoundMode;
      reviewers_per_paper: number;
      reviewer_pool_ids?: string[];
      target_submission_ids?: string[];
      draw_seed?: string | null;
      consensus_policy?: Record<string, unknown>;
    },
  ) {
    return request<ReviewRoundItem>(`/tasks/${taskId}/review-rounds`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  previewReviewDraw(taskId: string, roundId: string) {
    return request<DrawPreviewResponse>(`/tasks/${taskId}/review-rounds/${roundId}/preview-draw`, {
      method: 'POST',
    });
  },
  lockReviewDraw(taskId: string, roundId: string) {
    return request<ReviewRoundItem>(`/tasks/${taskId}/review-rounds/${roundId}/lock`, {
      method: 'POST',
    });
  },
  listRoundAuditLogs(taskId: string, roundId: string) {
    return request<ReviewDrawAuditLog[]>(`/tasks/${taskId}/review-rounds/${roundId}/audit-logs`);
  },
  recuseAssignment(assignmentId: string, reason: string) {
    return request<{ assignment_id: string; blind_code: string; status: string }>(
      `/review-assignments/${assignmentId}/recuse`,
      { method: 'POST', body: JSON.stringify({ reason }) },
    );
  },
  reassignBlindReviewer(assignmentId: string, new_reviewer_id: string, reason: string) {
    return request<{ previous_assignment_id: string; assignment: ReviewRoundItem['assignments'][number] }>(
      `/review-assignments/${assignmentId}/reassign`,
      { method: 'POST', body: JSON.stringify({ new_reviewer_id, reason }) },
    );
  },
  listBlindReviewQueue(params: { task_id?: string; status?: 'all' | 'pending' | 'reviewed' } = {}) {
    const query = new URLSearchParams();
    if (params.task_id) query.set('task_id', params.task_id);
    if (params.status) query.set('status', params.status);
    const qs = query.toString();
    return request<BlindReviewQueueResponse>(`/blind-reviews/queue${qs ? `?${qs}` : ''}`);
  },
  getBlindReviewDetail(assignmentId: string) {
    return request<BlindReviewItem>(`/blind-reviews/${assignmentId}`);
  },
  saveBlindReviewDraft(
    assignmentId: string,
    payload: {
      verdict?: FinalVerdict | null;
      scores: Record<string, number | null>;
      comment: string;
      excerpts: ReviewExcerpt[];
    },
  ) {
    return request<BlindReviewItem>(`/blind-reviews/${assignmentId}/draft`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },
  submitBlindReview(
    assignmentId: string,
    payload: {
      verdict: FinalVerdict;
      scores: Record<string, number>;
      ai_assisted: boolean;
      comment: string;
      excerpts: ReviewExcerpt[];
    },
  ) {
    return request<{
      assignment: BlindReviewItem;
      next_pending_assignment_id: string | null;
      consensus?: BlindConsensusSummary;
    }>(
      `/blind-reviews/${assignmentId}/submit`,
      { method: 'POST', body: JSON.stringify(payload) },
    );
  },
  blindSourcePdfUrl(assignmentId: string) {
    return `/api/v2/blind-reviews/${assignmentId}/source-pdf`;
  },
  async downloadBlindOriginal(assignmentId: string): Promise<Blob> {
    const response = await fetch(`/api/v2/blind-reviews/${assignmentId}/original`, {
      headers: { Authorization: `Bearer ${getStoredToken()}` },
    });
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      throw new ApiError(
        response.status,
        typeof body?.detail === 'string' ? body.detail : `脱敏原件下载失败 (${response.status})`,
      );
    }
    return response.blob();
  },
};
