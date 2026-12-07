import type {
  Account,
  ClassGroup,
  DegreeLevel,
  ImportMembersResult,
  LoginResponse,
  PaperTask,
  RuleItem,
  SpecSnapshot,
  SpecTemplate,
  SpecTemplateDetail,
  VersionDetail,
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

export const apiV2 = {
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
  getSpecTemplate(templateId: string) {
    return request<SpecTemplateDetail>(`/spec-templates/${templateId}`);
  },
  cloneSpecTemplate(payload: {
    code: string;
    version: string;
    name: string;
    degree_level: DegreeLevel;
    source_rule_set_id: string;
  }) {
    return request<SpecTemplateDetail>('/spec-templates', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  patchTemplateRule(templateId: string, ruleItemId: string, patch: Partial<Pick<RuleItem, 'enabled' | 'severity' | 'params'>>) {
    return request<RuleItem>(`/spec-templates/${templateId}/rules/${ruleItemId}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    });
  },
  getSpecSnapshot(snapshotId: string) {
    return request<SpecSnapshot>(`/spec-snapshots/${snapshotId}`);
  },
  listTasks() {
    return request<PaperTask[]>('/tasks');
  },
  createTask(payload: {
    title: string;
    description?: string;
    academic_term?: string;
    degree_level: DegreeLevel;
    source_rule_set_id: string;
    target_class_ids: string[];
    submit_deadline: string;
  }) {
    return request<PaperTask>('/tasks', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  publishTask(taskId: string) {
    return request<PaperTask>(`/tasks/${taskId}/publish`, { method: 'POST' });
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
  uploadVersion(workspaceId: string, file: File, note?: string) {
    const form = new FormData();
    form.append('file', file);
    if (note?.trim()) {
      form.append('note', note.trim());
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
  getVersion(workspaceId: string, versionId: string) {
    return request<VersionDetail>(`/workspaces/${workspaceId}/versions/${versionId}`);
  },
};
