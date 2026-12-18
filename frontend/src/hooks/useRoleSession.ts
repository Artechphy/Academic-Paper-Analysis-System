import { useCallback, useEffect, useState } from 'react';
import { ApiError, apiV2, getStoredToken, setStoredToken } from '../api/v2';
import type { ActiveView } from '../components/AppSidebar';
import type {
  Account,
  ClassGroup,
  PaperTask,
  RoleTodosResponse,
  RuleItem,
  SpecTemplate,
  SpecTemplateDetail,
  WorkspaceSummary,
} from '../types/v2';

const VIEW_STORAGE_KEY = 'paper_platform_v2_view';

export function useRoleSession(notify: (msg: string) => void) {
  const [user, setUser] = useState<Account | null>(null);
  const [authChecking, setAuthChecking] = useState(true);
  const [view, setView] = useState<ActiveView>('student-home');
  const [classes, setClasses] = useState<ClassGroup[]>([]);
  const [selectedClassId, setSelectedClassId] = useState<string | null>(null);
  const [classMembers, setClassMembers] = useState<Account[]>([]);
  const [tasks, setTasks] = useState<PaperTask[]>([]);
  const [templates, setTemplates] = useState<SpecTemplate[]>([]);
  const [selectedTemplateDetail, setSelectedTemplateDetail] = useState<SpecTemplateDetail | null>(null);
  const [workspaces, setWorkspaces] = useState<WorkspaceSummary[]>([]);
  const [pendingReviewsCount, setPendingReviewsCount] = useState(0);
  const [todos, setTodos] = useState<RoleTodosResponse | null>(null);
  const [loadingTodos, setLoadingTodos] = useState(false);

  const refreshTodos = useCallback(async () => {
    setLoadingTodos(true);
    try {
      setTodos(await apiV2.getTodos());
    } catch {
      // Keep previous todos on transient failure.
    } finally {
      setLoadingTodos(false);
    }
  }, []);

  const loadRoleData = useCallback(async (account: Account) => {
    const [clsList, taskList, todoData] = await Promise.all([
      apiV2.listClasses(),
      apiV2.listTasks(),
      apiV2.getTodos().catch(() => null),
    ]);
    setClasses(clsList);
    setTasks(taskList);
    if (todoData) setTodos(todoData);

    if (account.role === 'secretary') {
      setTemplates(await apiV2.listSpecTemplates());
      setWorkspaces([]);
      return;
    }

    setWorkspaces(await apiV2.listWorkspaces());
    if (account.role === 'mentor') {
      if (clsList[0]) setSelectedClassId((prev) => prev ?? clsList[0].id);
      apiV2
        .listReviewQueue({ status: 'pending' })
        .then((q) => setPendingReviewsCount(q.counts.pending))
        .catch(() => {});
    }
  }, []);

  useEffect(() => {
    if (user && view !== 'workspace-reader') sessionStorage.setItem(VIEW_STORAGE_KEY, view);
  }, [user, view]);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setAuthChecking(false);
      return;
    }
    apiV2
      .me()
      .then((account) => {
        setUser(account);
        const saved = sessionStorage.getItem(VIEW_STORAGE_KEY) as ActiveView | null;
        const allowed: Record<Account['role'], ActiveView[]> = {
          student: ['student-home', 'student-tasks'],
          mentor: ['mentor-home', 'mentor-classes', 'mentor-review-queue'],
          secretary: ['secretary-home', 'secretary-tasks', 'secretary-dashboard', 'secretary-specs'],
        };
        const fallback: ActiveView =
          account.role === 'secretary' ? 'secretary-home' : account.role === 'mentor' ? 'mentor-home' : 'student-home';
        setView(saved && allowed[account.role].includes(saved) ? saved : fallback);
        return loadRoleData(account);
      })
      .catch(() => setStoredToken(null))
      .finally(() => setAuthChecking(false));
  }, [loadRoleData]);

  useEffect(() => {
    if (!user || user.role !== 'mentor' || !selectedClassId) return;
    let current = true;
    setClassMembers([]);
    apiV2
      .listClassMembers(selectedClassId)
      .then((members) => { if (current) setClassMembers(members); })
      .catch(() => { if (current) notify('成员名单加载失败'); });
    return () => { current = false; };
  }, [user, selectedClassId, notify]);

  const handleAuthenticated = useCallback(
    async (account: Account) => {
      setUser(account);
      setView(account.role === 'secretary' ? 'secretary-home' : account.role === 'mentor' ? 'mentor-home' : 'student-home');
      try {
        await loadRoleData(account);
      } catch (err) {
        notify(err instanceof ApiError ? err.message : '加载数据失败');
      }
    },
    [loadRoleData, notify],
  );

  const clearSession = useCallback(() => {
    setStoredToken(null);
    sessionStorage.removeItem(VIEW_STORAGE_KEY);
    setUser(null);
    setWorkspaces([]);
    setClasses([]);
    setSelectedClassId(null);
    setClassMembers([]);
    setTasks([]);
    setTemplates([]);
    setPendingReviewsCount(0);
    setTodos(null);
  }, []);

  const handleToggleRule = useCallback(
    async (templateId: string, rule: RuleItem) => {
      try {
        const updated = await apiV2.patchTemplateRule(templateId, rule.id, { enabled: !rule.enabled });
        setSelectedTemplateDetail((prev) =>
          prev && prev.id === templateId
            ? { ...prev, rule_items: prev.rule_items.map((r) => (r.id === updated.id ? updated : r)) }
            : prev,
        );
        notify(`已${updated.enabled ? '启用' : '停用'}规则 ${updated.rule_code}`);
      } catch (err) {
        notify(err instanceof ApiError ? err.message : '更新规则失败');
      }
    },
    [notify],
  );

  return {
    user,
    authChecking,
    view,
    setView,
    classes,
    setClasses,
    selectedClassId,
    setSelectedClassId,
    classMembers,
    setClassMembers,
    tasks,
    setTasks,
    templates,
    selectedTemplateDetail,
    setSelectedTemplateDetail,
    workspaces,
    setWorkspaces,
    pendingReviewsCount,
    setPendingReviewsCount,
    todos,
    loadingTodos,
    refreshTodos,
    loadRoleData,
    handleAuthenticated,
    clearSession,
    handleToggleRule,
  };
}
