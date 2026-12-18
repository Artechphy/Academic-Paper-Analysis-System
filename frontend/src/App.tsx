import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import {
  BarChart3,
  BookOpen,
  ClipboardCheck,
  ClipboardList,
  Download,
  FileText,
  Home,
  KeyRound,
  Loader2,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  SlidersHorizontal,
  Upload,
  Users,
  X,
} from 'lucide-react';
import { ApiError, apiV2, getStoredToken, setStoredToken } from './api/v2';
import { subscribeWorkspaceEvents } from './api/workspaceStream';
import { AnnotatedPreviewView } from './components/AnnotatedPreviewView';
import { BlindRoundsDialog } from './components/BlindRoundsDialog';
import { DocxAssistantDialog } from './components/DocxAssistantDialog';
import { LoginView } from './components/LoginView';
import { ModalDialog } from './components/ModalDialog';
import { ReviewQueueView } from './components/ReviewQueueView';
import { RoleTodoHomeView } from './components/RoleTodoHomeView';
import { SecretaryDashboardView } from './components/SecretaryDashboardView';
import { SpecDiffDialog, SpecUpgradeDialog } from './components/SpecUpgradeDialog';
import { FormalSubmitDialog } from './components/SubmissionPanel';
import { TaskManageDialog } from './components/TaskLifecycleDialogs';
import {
  CreateTaskForm,
  MentorClassesView,
  SecretarySpecsView,
  SecretaryTasksView,
  SnapshotInspectBody,
  StudentTasksView,
} from './components/RoleViews';
import { WorkspaceInspector, WorkspaceReaderView } from './components/WorkspaceReaderView';
import type {
  Account,
  ClassGroup,
  DegreeLevel,
  FinalReview,
  FormalSubmission,
  PaperTask,
  RealtimeConnectionState,
  RoleTodoItem,
  RoleTodosResponse,
  RuleItem,
  SpecSnapshot,
  SpecTemplate,
  SpecTemplateDetail,
  VersionDetail,
  WorkspaceIssue,
  WorkspaceSummary,
  IssueAnchor,
} from './types/v2';

type ActiveView =
  | 'student-home'
  | 'student-tasks'
  | 'workspace-reader'
  | 'mentor-home'
  | 'mentor-classes'
  | 'mentor-review-queue'
  | 'secretary-home'
  | 'secretary-tasks'
  | 'secretary-dashboard'
  | 'secretary-specs';

const VIEW_STORAGE_KEY = 'paper_platform_v2_view';

const ROLE_LABEL: Record<Account['role'], string> = {
  student: '学生',
  mentor: '导师',
  secretary: '教秘',
};

export default function App() {
  const [user, setUser] = useState<Account | null>(null);
  const [authChecking, setAuthChecking] = useState(true);

  const [view, setView] = useState<ActiveView>('student-home');
  const [workspaceModule, setWorkspaceModule] = useState<'report' | 'annotated'>('report');
  const [annotatedSubMode, setAnnotatedSubMode] = useState<'annotated_pdf' | 'interactive'>('interactive');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [inspectorCollapsed, setInspectorCollapsed] = useState(false);

  const [classes, setClasses] = useState<ClassGroup[]>([]);
  const [selectedClassId, setSelectedClassId] = useState<string | null>(null);
  const [classMembers, setClassMembers] = useState<Account[]>([]);
  const [tasks, setTasks] = useState<PaperTask[]>([]);
  const [templates, setTemplates] = useState<SpecTemplate[]>([]);
  const [selectedTemplateDetail, setSelectedTemplateDetail] = useState<SpecTemplateDetail | null>(null);
  const [workspaces, setWorkspaces] = useState<WorkspaceSummary[]>([]);

  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(null);
  const [activeSnapshot, setActiveSnapshot] = useState<SpecSnapshot | null>(null);
  const [selectedVersionId, selectVersion] = useState<string | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [runRefresh, setRunRefresh] = useState(0);
  const [issueAnchor, setIssueAnchor] = useState<IssueAnchor | null>(null);
  const [draftIndex, setDraftIndex] = useState<number | null>(null);
  const [workspaceIssues, setWorkspaceIssues] = useState<WorkspaceIssue[]>([]);
  const [issuesRefresh, setIssuesRefresh] = useState(0);
  const [realtimeState, setRealtimeState] = useState<RealtimeConnectionState>('connecting');
  const [activeIssueId, setActiveIssueId] = useState<string | null>(null);
  const [issueSelectTick, setIssueSelectTick] = useState(0);
  const selectedVersionIdRef = useRef<string | null>(null);
  const selectedRunIdRef = useRef<string | null>(null);
  selectedVersionIdRef.current = selectedVersionId;
  selectedRunIdRef.current = selectedRunId;
  function setSelectedVersionId(id: string | null) {
    setIssueAnchor(null);
    setDraftIndex(null);
    setActiveIssueId(null);
    selectVersion(id);
    setSelectedRunId(null);
  }
  const [versionDetail, setVersionDetail] = useState<VersionDetail | null>(null);
  const [loadingVersion, setLoadingVersion] = useState(false);
  const [activeViolationId, setActiveViolationId] = useState<string | null>(null);

  function draftAt(index: number | null) {
    setDraftIndex(index);
    setInspectorCollapsed(false);
    setActiveViolationId(null);
    setIssueAnchor(index !== null && versionDetail?.run_id
      ? { version_id: versionDetail.id, run_id: versionDetail.run_id, paragraph_index: index } : null);
  }

  function locateIssue(anchor: IssueAnchor, issueId?: string) {
    if (anchor.version_id !== selectedVersionId) {
      setSelectedVersionId(anchor.version_id);
      setSelectedRunId(anchor.run_id);
    } else if (anchor.run_id && anchor.run_id !== selectedRunId) {
      setSelectedRunId(anchor.run_id);
    }
    setActiveViolationId(null);
    setActiveIssueId(issueId ?? null);
    setIssueAnchor({ ...anchor });
    setAnnotatedSubMode('interactive');
    setWorkspaceModule('annotated');
    if (window.matchMedia('(max-width: 759px)').matches) setInspectorCollapsed(true);
  }

  function handleSelectPdfIssue(issue: WorkspaceIssue) {
    setActiveViolationId(null);
    setActiveIssueId(issue.id);
    setIssueSelectTick((n) => n + 1);
    setIssueAnchor({ ...issue.anchor });
    setInspectorCollapsed(false);
  }

  function handlePdfIssueCreated(created: WorkspaceIssue) {
    setWorkspaceIssues((prev) => [created, ...prev.filter((i) => i.id !== created.id)]);
    setActiveViolationId(null);
    setActiveIssueId(created.id);
    setIssueSelectTick((n) => n + 1);
    setIssueAnchor({ ...created.anchor });
    setInspectorCollapsed(false);
    setIssuesRefresh((n) => n + 1);
  }

  function selectViolation(id: string | null) {
    setIssueAnchor(null);
    setActiveIssueId(null);
    setActiveViolationId(id);
    if (id !== null) setWorkspaceModule('report');
  }

  const [busyTaskId, setBusyTaskId] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // Dialog states
  const [joinOpen, setJoinOpen] = useState(false);
  const [inviteCode, setInviteCode] = useState('');
  const [createClassOpen, setCreateClassOpen] = useState(false);
  const [newClassName, setNewClassName] = useState('');
  const [importClassId, setImportClassId] = useState<string | null>(null);
  const [importText, setImportText] = useState('');
  const [createTaskOpen, setCreateTaskOpen] = useState(false);
  const [cloneSpecOpen, setCloneSpecOpen] = useState(false);
  const [cloneCode, setCloneCode] = useState('');
  const [cloneName, setCloneName] = useState('');
  const [cloneDegree, setCloneDegree] = useState<DegreeLevel>('bachelor');
  const [cloneSourceId, setCloneSourceId] = useState('');
  const [inspectSnapshot, setInspectSnapshot] = useState<SpecSnapshot | null>(null);
  const [snapshotOpen, setSnapshotOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadNote, setUploadNote] = useState('');
  const [uploading, setUploading] = useState(false);
  const [submitOpen, setSubmitOpen] = useState(false);
  const [submissions, setSubmissions] = useState<FormalSubmission[]>([]);
  const [workspaceReviews, setWorkspaceReviews] = useState<FinalReview[]>([]);
  const [pendingReviewsCount, setPendingReviewsCount] = useState<number>(0);
  const [dashboardTaskId, setDashboardTaskId] = useState<string | null>(null);
  const [todos, setTodos] = useState<RoleTodosResponse | null>(null);
  const [loadingTodos, setLoadingTodos] = useState(false);
  const [upgradeTask, setUpgradeTask] = useState<PaperTask | null>(null);
  const [manageTask, setManageTask] = useState<PaperTask | null>(null);
  const [blindRoundsTask, setBlindRoundsTask] = useState<PaperTask | null>(null);
  const [blindRoundsMode, setBlindRoundsMode] = useState<'double_blind' | 'single_blind' | 'arbitration' | 'mentor_default'>('double_blind');
  const [blindRoundsTargets, setBlindRoundsTargets] = useState<string[]>([]);
  const [dashboardRefreshTick, setDashboardRefreshTick] = useState(0);
  const [specDiffOpen, setSpecDiffOpen] = useState(false);
  const [docxAssistantOpen, setDocxAssistantOpen] = useState(false);
  const [annotatedPageMode, setAnnotatedPageMode] = useState<'issues_only' | 'full'>('issues_only');
  const [downloadingAnnotatedVersionId, setDownloadingAnnotatedVersionId] = useState<string | null>(null);

  const drawerRef = useRef<HTMLDialogElement>(null);

  const notify = useCallback((message: string) => {
    setToast(message);
  }, []);

  const handleDownloadAnnotatedPdf = useCallback(
    async (target: { id: string; version_no: number; file_name: string; run_id?: string | null }) => {
      if (!activeWorkspaceId || downloadingAnnotatedVersionId !== null) return;
      setDownloadingAnnotatedVersionId(target.id);
      try {
        const { blob, filename } = await apiV2.exportVersionAnnotatedPdf(activeWorkspaceId, target.id, {
          pageMode: annotatedPageMode,
          runId: target.run_id ?? undefined,
        });
        const stem = target.file_name.replace(/\.(docx|pdf)$/i, '');
        const resolvedName = filename || `${stem}_v${target.version_no}_批注版.pdf`;
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement('a');
        anchor.href = url;
        anchor.download = resolvedName;
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
        notify(`已下载 v${target.version_no} 批注版 PDF`);
      } catch (err) {
        notify(err instanceof ApiError ? err.message : `导出 v${target.version_no} 批注版 PDF 失败`);
      } finally {
        setDownloadingAnnotatedVersionId(null);
      }
    },
    [activeWorkspaceId, annotatedPageMode, downloadingAnnotatedVersionId, notify],
  );

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 2600);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const refreshTodos = useCallback(async () => {
    setLoadingTodos(true);
    try {
      setTodos(await apiV2.getTodos());
    } catch {
      // Keep previous todos if refresh fails transiently.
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
      const tplList = await apiV2.listSpecTemplates();
      setTemplates(tplList);
      setWorkspaces([]);
      if (tplList[0]) {
        setCloneSourceId((prev) => prev || tplList[0].id);
      }
      return;
    }

    const wsList = await apiV2.listWorkspaces();
    setWorkspaces(wsList);
    if (account.role === 'mentor') {
      if (clsList[0]) {
        setSelectedClassId((prev) => prev ?? clsList[0].id);
      }
      apiV2
        .listReviewQueue({ status: 'pending' })
        .then((q) => setPendingReviewsCount(q.counts.pending))
        .catch(() => {});
    }
  }, []);

  // Persist non-ephemeral view selection so mentor review queue restores across refresh (UX-05)
  useEffect(() => {
    if (!user) return;
    if (view !== 'workspace-reader') {
      sessionStorage.setItem(VIEW_STORAGE_KEY, view);
    }
  }, [user, view]);

  // Restore session on reload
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
        const allowedByRole: Record<Account['role'], ActiveView[]> = {
          student: ['student-home', 'student-tasks'],
          mentor: ['mentor-home', 'mentor-classes', 'mentor-review-queue'],
          secretary: ['secretary-home', 'secretary-tasks', 'secretary-dashboard', 'secretary-specs'],
        };
        const fallback: ActiveView =
          account.role === 'secretary'
            ? 'secretary-home'
            : account.role === 'mentor'
              ? 'mentor-home'
              : 'student-home';
        setView(saved && allowedByRole[account.role].includes(saved) ? saved : fallback);
        return loadRoleData(account);
      })
      .catch(() => {
        setStoredToken(null);
      })
      .finally(() => setAuthChecking(false));
  }, [loadRoleData]);

  // Load class members when mentor selects a class
  useEffect(() => {
    if (!user || user.role !== 'mentor' || !selectedClassId) return;
    let current = true;
    setClassMembers([]);
    apiV2.listClassMembers(selectedClassId)
      .then((members) => { if (current) setClassMembers(members); })
      .catch(() => { if (current) notify('成员名单加载失败'); });
    return () => { current = false; };
  }, [user, selectedClassId]);

  const activeWorkspace = workspaces.find((w) => w.id === activeWorkspaceId) ?? null;

  // Load snapshot metadata when opening workspace
  useEffect(() => {
    if (!activeWorkspace?.active_spec_snapshot_id) {
      setActiveSnapshot(null);
      return;
    }
    apiV2
      .getSpecSnapshot(activeWorkspace.active_spec_snapshot_id)
      .then(setActiveSnapshot)
      .catch(() => setActiveSnapshot(null));
  }, [activeWorkspace?.active_spec_snapshot_id]);

  // Load formal submissions and published final reviews for active workspace
  const loadWorkspaceDelivery = useCallback((workspaceId: string) => {
    Promise.all([
      apiV2.listSubmissions(workspaceId).catch(() => [] as FormalSubmission[]),
      apiV2.listWorkspaceReviews(workspaceId).catch(() => [] as FinalReview[]),
    ]).then(([subs, revs]) => {
      setSubmissions(subs);
      setWorkspaceReviews(revs);
    });
  }, []);

  useEffect(() => {
    if (!activeWorkspaceId) {
      setSubmissions([]);
      setWorkspaceReviews([]);
      setWorkspaceIssues([]);
      setActiveIssueId(null);
      return;
    }
    loadWorkspaceDelivery(activeWorkspaceId);
  }, [activeWorkspaceId, loadWorkspaceDelivery]);

  useEffect(() => {
    if (!activeWorkspaceId) return;
    let live = true;
    apiV2
      .listIssues(activeWorkspaceId)
      .then((rows) => {
        if (live) setWorkspaceIssues(rows);
      })
      .catch(() => {
        if (live) setWorkspaceIssues([]);
      });
    return () => {
      live = false;
    };
  }, [activeWorkspaceId, selectedVersionId, versionDetail?.run_id, issuesRefresh]);

  // Load version detail + auto-poll while pending/running
  useEffect(() => {
    if (!activeWorkspaceId || !selectedVersionId) {
      setVersionDetail(null);
      return;
    }
    let cancelled = false;
    let pollTimer: number | null = null;

    async function fetchVersion(initial: boolean) {
      if (initial) setLoadingVersion(true);
      try {
        const detail = await apiV2.getVersion(activeWorkspaceId!, selectedVersionId!, selectedRunId);
        if (cancelled) return;
        setVersionDetail(detail);
        if (detail.analysis_status === 'pending' || detail.analysis_status === 'running') {
          pollTimer = window.setTimeout(() => fetchVersion(false), 1200);
        } else {
          // Refresh workspace summary so version status & latest_valid_version_id stay in sync.
          const updated = await apiV2.getWorkspace(activeWorkspaceId!);
          if (!cancelled) {
            setWorkspaces((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
          }
        }
      } catch (err) {
        if (!cancelled) {
          notify(err instanceof ApiError ? err.message : '加载版本详情失败');
        }
      } finally {
        if (!cancelled && initial) setLoadingVersion(false);
      }
    }

    fetchVersion(true);
    return () => {
      cancelled = true;
      if (pollTimer !== null) window.clearTimeout(pollTimer);
    };
  }, [activeWorkspaceId, selectedVersionId, selectedRunId, runRefresh, notify]);

  // Real-time workspace synchronization over authenticated SSE (V2.1-S2 / REQ-011@v1)
  useEffect(() => {
    if (view !== 'workspace-reader' || !activeWorkspaceId || !user || user.role === 'secretary') {
      return;
    }
    let disposed = false;
    let issuesBusy = false;
    let issuesQueued = false;
    let workspaceBusy = false;
    let workspaceQueued = false;

    const refreshIssues = async () => {
      if (issuesBusy) {
        issuesQueued = true;
        return;
      }
      issuesBusy = true;
      try {
        do {
          issuesQueued = false;
          const rows = await apiV2.listIssues(activeWorkspaceId);
          if (!disposed) {
            setWorkspaceIssues(rows);
          }
        } while (issuesQueued && !disposed);
      } catch {
        // Keep current issue state on transient failure; next event or resync will recover.
      } finally {
        issuesBusy = false;
      }
    };

    const refreshWorkspaceSnapshot = async (targetVersionId: string | null) => {
      if (workspaceBusy) {
        workspaceQueued = true;
        return;
      }
      workspaceBusy = true;
      try {
        do {
          workspaceQueued = false;
          const updated = await apiV2.getWorkspace(activeWorkspaceId);
          if (disposed) return;
          setWorkspaces((prev) =>
            prev.some((w) => w.id === updated.id)
              ? prev.map((w) => (w.id === updated.id ? updated : w))
              : [updated, ...prev]
          );
          const currentVersionId = selectedVersionIdRef.current;
          if (!currentVersionId && targetVersionId) {
            selectVersion(targetVersionId);
          } else if (currentVersionId && (!targetVersionId || targetVersionId === currentVersionId)) {
            const detail = await apiV2.getVersion(
              activeWorkspaceId,
              currentVersionId,
              selectedRunIdRef.current,
            );
            if (!disposed) {
              setVersionDetail(detail);
            }
          }
        } while (workspaceQueued && !disposed);
      } catch {
        // Transient fetch errors will recover on subsequent event or resync.
      } finally {
        workspaceBusy = false;
      }
    };

    const fullResync = () => {
      void refreshIssues();
      void refreshWorkspaceSnapshot(null);
      loadWorkspaceDelivery(activeWorkspaceId);
    };

    const unsubscribe = subscribeWorkspaceEvents(activeWorkspaceId, {
      onStateChange: (state) => {
        if (!disposed) setRealtimeState(state);
      },
      onEvent: (event) => {
        if (disposed) return;
        if (event.kind === 'issue_created' || event.kind === 'issue_event') {
          void refreshIssues();
          return;
        }
        if (event.kind === 'review_finalized') {
          void refreshWorkspaceSnapshot(null);
          void loadWorkspaceDelivery(activeWorkspaceId);
          return;
        }
        void refreshWorkspaceSnapshot(event.version_id);
        void refreshIssues();
      },
      onResync: () => {
        if (!disposed) fullResync();
      },
    });

    return () => {
      disposed = true;
      unsubscribe();
    };
  }, [view, activeWorkspaceId, user, loadWorkspaceDelivery]);

  async function handleAuthenticated(account: Account) {
    setUser(account);
    setView(
      account.role === 'secretary'
        ? 'secretary-home'
        : account.role === 'mentor'
          ? 'mentor-home'
          : 'student-home'
    );
    try {
      await loadRoleData(account);
    } catch (err) {
      notify(err instanceof ApiError ? err.message : '加载数据失败');
    }
  }

  function handleLogout() {
    setStoredToken(null);
    sessionStorage.removeItem(VIEW_STORAGE_KEY);
    setUser(null);
    setWorkspaces([]);
    setClasses([]);
    setSelectedClassId(null);
    setClassMembers([]);
    setTasks([]);
    setTemplates([]);
    setActiveWorkspaceId(null);
    setSelectedVersionId(null);
    setVersionDetail(null);
    setSubmissions([]);
    setWorkspaceReviews([]);
    setPendingReviewsCount(0);
    setDashboardTaskId(null);
    setTodos(null);
    setUpgradeTask(null);
    setManageTask(null);
    setBlindRoundsTask(null);
    setSpecDiffOpen(false);
    setDocxAssistantOpen(false);
  }

  function openWorkspace(workspaceId: string) {
    const ws = workspaces.find((w) => w.id === workspaceId);
    if (workspaceId !== activeWorkspaceId) setVersionDetail(null);
    setActiveWorkspaceId(workspaceId);
    setActiveViolationId(null);
    if (ws && ws.versions.length > 0) {
      setSelectedVersionId(ws.versions[ws.versions.length - 1].id);
    } else {
      setSelectedVersionId(null);
    }
    setView('workspace-reader');
    drawerRef.current?.close();
    apiV2
      .getWorkspace(workspaceId)
      .then((fresh) => {
        setWorkspaces((prev) =>
          prev.some((item) => item.id === fresh.id)
            ? prev.map((item) => (item.id === fresh.id ? fresh : item))
            : [fresh, ...prev]
        );
        if (!ws && fresh.versions.length > 0) {
          setSelectedVersionId(fresh.versions[fresh.versions.length - 1].id);
        }
      })
      .catch(() => {});
  }

  async function handleClaimTask(taskId: string) {
    setBusyTaskId(taskId);
    try {
      const ws = await apiV2.claimTask(taskId);
      setWorkspaces((prev) => [ws, ...prev.filter((item) => item.id !== ws.id)]);
      setTasks((prev) =>
        prev.map((t) => (t.id === taskId ? { ...t, claimed_workspace_id: ws.id } : t))
      );
      setActiveWorkspaceId(ws.id);
      setSelectedVersionId(null);
      setView('workspace-reader');
      refreshTodos();
      notify('已认领任务并创建个人论文工作空间');
    } catch (err) {
      notify(err instanceof ApiError ? err.message : '认领失败');
    } finally {
      setBusyTaskId(null);
    }
  }

  async function handleJoinClass(e: FormEvent) {
    e.preventDefault();
    if (!inviteCode.trim() || !user) return;
    try {
      await apiV2.joinClass(inviteCode.trim());
      setJoinOpen(false);
      setInviteCode('');
      await loadRoleData(user);
      notify('已加入指导班级');
    } catch (err) {
      notify(err instanceof ApiError ? err.message : '加入班级失败');
    }
  }

  async function handleCreateClass(e: FormEvent) {
    e.preventDefault();
    if (!newClassName.trim() || !user) return;
    try {
      const created = await apiV2.createClass(newClassName.trim());
      setCreateClassOpen(false);
      setNewClassName('');
      await loadRoleData(user);
      setSelectedClassId(created.id);
      setView('mentor-classes');
      notify(`已创建班级「${created.name}」`);
    } catch (err) {
      notify(err instanceof ApiError ? err.message : '创建班级失败');
    }
  }

  async function handleImportMembers(e: FormEvent) {
    e.preventDefault();
    if (!importClassId || !importText.trim() || !user) return;
    const rows = importText
      .trim()
      .split(/\r?\n/)
      .map((line) => line.split(',').map((s) => s.trim()))
      .filter((parts) => parts.length >= 3 && parts[0] !== 'student_no')
      .map(([student_no, username, display_name]) => ({ student_no, username, display_name }));
    if (rows.length === 0) {
      notify('请按「学号,账号,姓名」格式每行输入一位学生');
      return;
    }
    try {
      const res = await apiV2.importClassMembers(importClassId, rows);
      setImportClassId(null);
      setImportText('');
      await loadRoleData(user);
      setSelectedClassId(importClassId);
      if (importClassId === selectedClassId) setClassMembers(await apiV2.listClassMembers(importClassId));
      notify(`导入完成：新增 ${res.added_count} 人，跳过 ${res.skipped_count} 人`);
    } catch (err) {
      notify(err instanceof ApiError ? err.message : '名单导入失败');
    }
  }

  async function handlePublishTask(taskId: string) {
    setBusyTaskId(taskId);
    try {
      const updated = await apiV2.publishTask(taskId);
      setTasks((prev) => prev.map((t) => (t.id === taskId ? updated : t)));
      refreshTodos();
      notify('任务已发布并固化不可变规范快照');
    } catch (err) {
      notify(err instanceof ApiError ? err.message : '发布失败');
    } finally {
      setBusyTaskId(null);
    }
  }

  function handleTodoAction(item: RoleTodoItem) {
    if (item.kind === 'claim_task' && item.task_id) {
      handleClaimTask(item.task_id);
      return;
    }
    if (item.kind === 'review_queue') {
      setView('mentor-review-queue');
      return;
    }
    if (item.kind === 'assign_guidance' || item.kind === 'publish_task') {
      setView('secretary-tasks');
      return;
    }
    if (item.kind === 'task_board' && item.task_id) {
      setDashboardTaskId(item.task_id);
      setView('secretary-dashboard');
      return;
    }
    if (item.workspace_id) {
      openWorkspace(item.workspace_id);
      return;
    }
    if (user?.role === 'student') setView('student-tasks');
    else if (user?.role === 'mentor') setView('mentor-classes');
    else setView('secretary-tasks');
  }

  async function handleUploadVersion(e?: FormEvent, sourceId?: string) {
    e?.preventDefault();
    if (!activeWorkspaceId || (!sourceId && !uploadFile) || uploading) return;
    setUploading(true);
    try {
      const accepted = sourceId
        ? await apiV2.reanalyzeDocx(activeWorkspaceId, sourceId)
        : await apiV2.uploadVersion(activeWorkspaceId, uploadFile!, uploadNote);
      const updated = await apiV2.getWorkspace(activeWorkspaceId);
      setWorkspaces((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
      setActiveViolationId(null);
      setSelectedVersionId(accepted.version_id);
      setUploadOpen(false);
      setUploadFile(null);
      setUploadNote('');
      notify(`已受理 v${accepted.version_no}，后台正在执行格式分析`);
    } catch (err) {
      notify(err instanceof ApiError ? err.message : '上传失败');
    } finally {
      setUploading(false);
    }
  }

  async function handleCloneTemplate(e: FormEvent) {
    e.preventDefault();
    if (!cloneCode.trim() || !cloneName.trim() || !cloneSourceId || !user) return;
    try {
      const created = await apiV2.cloneSpecTemplate({
        code: cloneCode.trim(),
        version: '1.0.0',
        name: cloneName.trim(),
        degree_level: cloneDegree,
        source_rule_set_id: cloneSourceId,
      });
      setCloneSpecOpen(false);
      setCloneCode('');
      setCloneName('');
      await loadRoleData(user);
      setSelectedTemplateDetail(created);
      notify(`已创建规范模板「${created.name}」`);
    } catch (err) {
      notify(err instanceof ApiError ? err.message : '创建模板失败');
    }
  }

  async function handleToggleRule(templateId: string, rule: RuleItem) {
    try {
      const updated = await apiV2.patchTemplateRule(templateId, rule.id, { enabled: !rule.enabled });
      setSelectedTemplateDetail((prev) =>
        prev && prev.id === templateId
          ? { ...prev, rule_items: prev.rule_items.map((r) => (r.id === updated.id ? updated : r)) }
          : prev
      );
      notify(`已${updated.enabled ? '启用' : '停用'}规则 ${updated.rule_code}`);
    } catch (err) {
      notify(err instanceof ApiError ? err.message : '更新规则失败');
    }
  }

  if (authChecking) {
    return (
      <main className="login-stage">
        <div className="empty-state">正在恢复登录状态…</div>
      </main>
    );
  }

  if (!user) {
    return <LoginView onAuthenticated={handleAuthenticated} />;
  }

  const hasInspector = view === 'workspace-reader' && activeWorkspace !== null;

  const sidebarContent = (
    <div className="sidebar-scroll scroller">
      <div>
        <div className="nav-group-label">工作台</div>
        <div className="nav-list">
          {user.role === 'student' && (
            <>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'student-home' ? 'page' : undefined}
                onClick={() => {
                  setView('student-home');
                  refreshTodos();
                  drawerRef.current?.close();
                }}
              >
                <Home size={15} strokeWidth={1.65} />
                <span className="nav-item-text">今日待办</span>
                <span className="nav-item-meta mono">{todos?.items.length ?? 0}</span>
              </button>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'student-tasks' ? 'page' : undefined}
                onClick={() => {
                  setView('student-tasks');
                  drawerRef.current?.close();
                }}
              >
                <ClipboardList size={15} strokeWidth={1.65} />
                <span className="nav-item-text">任务与班级</span>
                <span className="nav-item-meta mono">{tasks.length}</span>
              </button>
            </>
          )}
          {user.role === 'mentor' && (
            <>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'mentor-home' ? 'page' : undefined}
                onClick={() => {
                  setView('mentor-home');
                  refreshTodos();
                  drawerRef.current?.close();
                }}
              >
                <Home size={15} strokeWidth={1.65} />
                <span className="nav-item-text">今日待办</span>
                <span className="nav-item-meta mono">{todos?.items.length ?? 0}</span>
              </button>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'mentor-classes' ? 'page' : undefined}
                onClick={() => {
                  setView('mentor-classes');
                  drawerRef.current?.close();
                }}
              >
                <Users size={15} strokeWidth={1.65} />
                <span className="nav-item-text">班级与学生进度</span>
                <span className="nav-item-meta mono">{classes.length}</span>
              </button>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'mentor-review-queue' ? 'page' : undefined}
                onClick={() => {
                  setView('mentor-review-queue');
                  drawerRef.current?.close();
                }}
              >
                <ClipboardCheck size={15} strokeWidth={1.65} />
                <span className="nav-item-text">终评队列</span>
                <span className="nav-item-meta mono">{pendingReviewsCount}</span>
              </button>
            </>
          )}
          {user.role === 'secretary' && (
            <>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'secretary-home' ? 'page' : undefined}
                onClick={() => {
                  setView('secretary-home');
                  refreshTodos();
                  drawerRef.current?.close();
                }}
              >
                <Home size={15} strokeWidth={1.65} />
                <span className="nav-item-text">任务概览</span>
                <span className="nav-item-meta mono">{todos?.items.length ?? 0}</span>
              </button>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'secretary-tasks' ? 'page' : undefined}
                onClick={() => {
                  setView('secretary-tasks');
                  drawerRef.current?.close();
                }}
              >
                <ClipboardList size={15} strokeWidth={1.65} />
                <span className="nav-item-text">论文任务管理</span>
                <span className="nav-item-meta mono">{tasks.length}</span>
              </button>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'secretary-dashboard' ? 'page' : undefined}
                onClick={() => {
                  setView('secretary-dashboard');
                  drawerRef.current?.close();
                }}
              >
                <BarChart3 size={15} strokeWidth={1.65} />
                <span className="nav-item-text">实时汇总看板</span>
              </button>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'secretary-specs' ? 'page' : undefined}
                onClick={() => {
                  setView('secretary-specs');
                  drawerRef.current?.close();
                }}
              >
                <SlidersHorizontal size={15} strokeWidth={1.65} />
                <span className="nav-item-text">规范配置库</span>
                <span className="nav-item-meta mono">{templates.length}</span>
              </button>
            </>
          )}
        </div>
      </div>

      {user.role !== 'secretary' && workspaces.length > 0 && (
        <div>
          <div className="nav-group-label">论文工作空间</div>
          <div className="nav-list">
            {workspaces.map((ws) => (
              <button
                key={ws.id}
                type="button"
                className="nav-item"
                data-active={view === 'workspace-reader' && activeWorkspaceId === ws.id ? 'true' : undefined}
                onClick={() => openWorkspace(ws.id)}
              >
                <FileText size={14} strokeWidth={1.65} />
                <span className="nav-item-text">
                  {user.role === 'mentor' ? `${ws.student_name} · ${ws.task_title}` : ws.task_title}
                </span>
                <span className="nav-item-meta mono">v{ws.latest_version_no}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {view === 'workspace-reader' && activeWorkspace && activeWorkspace.versions.length > 0 && (
        <div>
          <div className="nav-group-label">版本链</div>
          <div className="nav-list">
            {[...activeWorkspace.versions].reverse().map((v) => {
              const tone =
                v.analysis_status === 'failed' || v.verdict === 'error'
                  ? 'danger'
                  : v.verdict === 'pass'
                    ? 'ok'
                    : v.verdict === 'fail'
                      ? 'warn'
                      : 'muted';
              const isDownloadingThis = downloadingAnnotatedVersionId === v.id;
              return (
                <div key={v.id} className="version-nav-row">
                  <button
                    type="button"
                    className="nav-item"
                    data-active={selectedVersionId === v.id ? 'true' : undefined}
                    onClick={() => {
                      setSelectedVersionId(v.id);
                      setActiveViolationId(null);
                      drawerRef.current?.close();
                    }}
                  >
                    <span className="status-dot" data-tone={tone} />
                    <span className="nav-item-text mono">
                      v{v.version_no} · {v.file_name}
                    </span>
                  </button>
                  {user.role === 'student' && v.analysis_status === 'completed' && (
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={`下载 v${v.version_no} 批注版 PDF`}
                      title={`下载 v${v.version_no} 批注版 PDF`}
                      disabled={downloadingAnnotatedVersionId !== null}
                      onClick={() =>
                        handleDownloadAnnotatedPdf({
                          id: v.id,
                          version_no: v.version_no,
                          file_name: v.file_name,
                          run_id: selectedVersionId === v.id ? versionDetail?.run_id : null,
                        })
                      }
                    >
                      {isDownloadingThis ? (
                        <Loader2 size={14} strokeWidth={1.65} className="spin-icon" aria-hidden="true" />
                      ) : (
                        <Download size={14} strokeWidth={1.65} aria-hidden="true" />
                      )}
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );

  return (
    <div
      className="ws-shell"
      data-has-inspector={hasInspector ? 'true' : 'false'}
      data-sidebar-collapsed={sidebarCollapsed ? 'true' : 'false'}
      data-inspector-collapsed={inspectorCollapsed ? 'true' : 'false'}
    >
      <aside className="ws-sidebar" aria-label="侧栏导航">
        <div className="sidebar-head">
          <div className="ws-brand">
            <span className="ws-brand-mark" aria-hidden="true">
              <BookOpen size={13} strokeWidth={1.8} />
            </span>
            <span className="ws-brand-name">论文协作台</span>
          </div>
          <button
            type="button"
            className="icon-btn desktop-sidebar-toggle"
            aria-label="收起侧栏"
            onClick={() => setSidebarCollapsed(true)}
          >
            <PanelLeftClose size={15} strokeWidth={1.65} />
          </button>
        </div>

        {sidebarContent}

        <div className="sidebar-foot">
          <div className="user-chip">
            <span className={`avatar ${user.role === 'mentor' ? 'avatar-mentor' : ''}`}>
              {user.display_name.slice(0, 1)}
            </span>
            <div className="user-meta">
              <div className="user-name">{user.display_name}</div>
              <div className="user-sub">
                {ROLE_LABEL[user.role]}
                {user.student_no ? ` · ${user.student_no}` : ''}
              </div>
            </div>
          </div>
          <button type="button" className="icon-btn" aria-label="退出登录" onClick={handleLogout}>
            <LogOut size={15} strokeWidth={1.65} />
          </button>
        </div>
      </aside>

      <main className="ws-main">
        <header className="ws-topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="icon-btn mobile-menu-btn"
              aria-label="打开导航抽屉"
              onClick={() => drawerRef.current?.showModal()}
            >
              <Menu size={16} strokeWidth={1.65} />
            </button>
            {sidebarCollapsed && (
              <button
                type="button"
                className="icon-btn desktop-sidebar-toggle"
                aria-label="展开侧栏"
                onClick={() => setSidebarCollapsed(false)}
              >
                <PanelLeftOpen size={15} strokeWidth={1.65} />
              </button>
            )}
            <div className="breadcrumb">
              <span className="breadcrumb-prefix">{ROLE_LABEL[user.role]}端</span>
              <span className="breadcrumb-prefix">/</span>
              <span className="breadcrumb-doc">
                {view === 'workspace-reader' && activeWorkspace
                  ? activeWorkspace.task_title
                  : view === 'student-home' || view === 'mentor-home'
                    ? '今日待办'
                    : view === 'secretary-home'
                      ? '任务概览'
                      : view === 'student-tasks'
                        ? '任务与班级'
                        : view === 'mentor-classes'
                          ? '班级与学生进度'
                          : view === 'mentor-review-queue'
                            ? '连续终评队列'
                            : view === 'secretary-tasks'
                              ? '论文任务管理'
                              : view === 'secretary-dashboard'
                                ? '实时汇总看板'
                                : '规范配置库'}
              </span>
            </div>

            {view === 'workspace-reader' && versionDetail && (
              <>
                <span className="topbar-sep" />
                <span className="version-pill mono">v{versionDetail.version_no}</span>
              </>
            )}
          </div>

          {view === 'workspace-reader' && activeWorkspace && (
            <div
              className="topbar-module-tabs"
              role="tablist"
              aria-label="论文工作区模块切换"
              onKeyDown={(e) => {
                if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
                  e.preventDefault();
                  const next = workspaceModule === 'report' ? 'annotated' : 'report';
                  setWorkspaceModule(next);
                  const el = document.getElementById(next === 'report' ? 'ws-tab-report' : 'ws-tab-annotated');
                  el?.focus();
                } else if (e.key === 'Home') {
                  e.preventDefault();
                  setWorkspaceModule('report');
                  document.getElementById('ws-tab-report')?.focus();
                } else if (e.key === 'End') {
                  e.preventDefault();
                  setWorkspaceModule('annotated');
                  document.getElementById('ws-tab-annotated')?.focus();
                }
              }}
            >
              <button
                id="ws-tab-report"
                type="button"
                role="tab"
                className="topbar-tab"
                aria-selected={workspaceModule === 'report'}
                aria-controls="ws-panel-report"
                tabIndex={workspaceModule === 'report' ? 0 : -1}
                onClick={() => setWorkspaceModule('report')}
              >
                检测报告
              </button>
              <button
                id="ws-tab-annotated"
                type="button"
                role="tab"
                className="topbar-tab"
                aria-selected={workspaceModule === 'annotated'}
                aria-controls="ws-panel-annotated"
                tabIndex={workspaceModule === 'annotated' ? 0 : -1}
                onClick={() => setWorkspaceModule('annotated')}
              >
                批注版预览
              </button>
            </div>
          )}

          <div className="topbar-right">
            {view === 'workspace-reader' && versionDetail && (
              <div className="dual-spine" aria-label="双轨状态概要">
                <span className="spine-segment">
                  <span className="status-dot" data-tone="auto" />
                  <span>
                    自动检测{' '}
                    {versionDetail.analysis_status === 'failed' || versionDetail.verdict === 'error'
                      ? '失败'
                      : `${versionDetail.error_count} 错误`}
                  </span>
                </span>
                <span className="topbar-sep" />
                {(() => {
                  const latestPublished = workspaceReviews.find((r) => r.status === 'submitted');
                  const latestSub = submissions[0];
                  if (latestPublished && (!latestSub || latestPublished.submission_id === latestSub.id)) {
                    const tone =
                      latestPublished.verdict === 'approved'
                        ? 'ok'
                        : latestPublished.verdict === 'revision_requested'
                          ? 'warn'
                          : 'danger';
                    const label =
                      latestPublished.verdict === 'approved'
                        ? '终评 通过'
                        : latestPublished.verdict === 'revision_requested'
                          ? '终评 退回修改'
                          : '终评 不通过';
                    return (
                      <span className="spine-segment">
                        <span className="status-dot" data-tone={tone} />
                        <span>{label}</span>
                      </span>
                    );
                  }
                  if (latestSub) {
                    return (
                      <span className="spine-segment">
                        <span className="status-dot" data-tone="auto" />
                        <span>终评 已提交(#{latestSub.sequence})</span>
                      </span>
                    );
                  }
                  return (
                    <span className="spine-segment">
                      <span className="status-dot" data-tone="muted" />
                      <span>终评 待提交</span>
                    </span>
                  );
                })()}
              </div>
            )}

            {(view === 'student-home' || view === 'student-tasks') && (
              <button type="button" className="cta-primary" onClick={() => setJoinOpen(true)}>
                <KeyRound size={13} strokeWidth={1.65} />
                <span className="cta-label-text">加入班级</span>
              </button>
            )}
            {view === 'workspace-reader' && user.role === 'student' && activeWorkspace && (
              <button type="button" className="cta-primary" onClick={() => setUploadOpen(true)}>
                <Upload size={13} strokeWidth={1.65} />
                <span className="cta-label-text">上传新版本</span>
              </button>
            )}
            {view === 'mentor-home' && (
              pendingReviewsCount > 0 ? (
                <button type="button" className="cta-primary" onClick={() => setView('mentor-review-queue')}>
                  <ClipboardCheck size={13} strokeWidth={1.65} />
                  <span className="cta-label-text">进入终评队列</span>
                </button>
              ) : (
                <button type="button" className="cta-primary" onClick={() => setCreateClassOpen(true)}>
                  <Plus size={13} strokeWidth={1.65} />
                  <span className="cta-label-text">新建班级</span>
                </button>
              )
            )}
            {view === 'mentor-classes' && (
              <button type="button" className="cta-primary" onClick={() => setCreateClassOpen(true)}>
                <Plus size={13} strokeWidth={1.65} />
                <span className="cta-label-text">新建班级</span>
              </button>
            )}
            {(view === 'secretary-home' || view === 'secretary-tasks') && (
              <button type="button" className="cta-primary" onClick={() => setCreateTaskOpen(true)}>
                <Plus size={13} strokeWidth={1.65} />
                <span className="cta-label-text">新建论文任务</span>
              </button>
            )}
            {view === 'secretary-specs' && (
              <button type="button" className="cta-primary" onClick={() => setCloneSpecOpen(true)}>
                <Plus size={13} strokeWidth={1.65} />
                <span className="cta-label-text">克隆新规范</span>
              </button>
            )}

            {hasInspector && (
              <button
                type="button"
                className="icon-btn"
                aria-label={inspectorCollapsed ? '展开右侧检查器' : '收起右侧检查器'}
                onClick={() => setInspectorCollapsed((v) => !v)}
              >
                {inspectorCollapsed ? (
                  <PanelRightOpen size={15} strokeWidth={1.65} />
                ) : (
                  <PanelRightClose size={15} strokeWidth={1.65} />
                )}
              </button>
            )}
          </div>
        </header>

        <div
          className="doc-scroller scroller"
          data-full-bleed={view === 'workspace-reader' && workspaceModule === 'annotated' ? 'true' : undefined}
        >
          {(view === 'student-home' || view === 'mentor-home' || view === 'secretary-home') && (
            <RoleTodoHomeView
              role={user.role}
              todos={todos}
              loading={loadingTodos}
              busyTaskId={busyTaskId}
              onRefresh={refreshTodos}
              onAct={handleTodoAction}
            />
          )}

          {view === 'student-tasks' && (
            <StudentTasksView
              classes={classes}
              tasks={tasks}
              workspaces={workspaces}
              busyTaskId={busyTaskId}
              onClaimTask={handleClaimTask}
              onOpenWorkspace={openWorkspace}
              onOpenJoinClass={() => setJoinOpen(true)}
            />
          )}

          {view === 'workspace-reader' && activeWorkspace && workspaceModule === 'report' && (
            <div id="ws-panel-report" role="tabpanel" aria-labelledby="ws-tab-report">
              <WorkspaceReaderView
                workspace={activeWorkspace}
                task={tasks.find((t) => t.id === activeWorkspace.task_id) ?? null}
                snapshot={activeSnapshot}
                selectedVersionId={selectedVersionId}
                versionDetail={versionDetail}
                loadingVersion={loadingVersion}
                realtimeState={realtimeState}
                issueAnchor={issueAnchor}
                issues={workspaceIssues}
                canUpload={user.role === 'student'}
                submissions={submissions}
                workspaceReviews={workspaceReviews}
                onOpenSubmit={() => setSubmitOpen(true)}
                onOpenSpecDiff={() => setSpecDiffOpen(true)}
                onOpenDocxAssistant={() => setDocxAssistantOpen(true)}
                onOpenAnnotatedPreview={() => {
                  setAnnotatedSubMode('annotated_pdf');
                  setWorkspaceModule('annotated');
                }}
                onOpenInteractiveReader={() => {
                  setAnnotatedSubMode('interactive');
                  setWorkspaceModule('annotated');
                }}
                onSelectIssue={handleSelectPdfIssue}
                onIssueCreated={handlePdfIssueCreated}
                onNotify={notify}
                onSelectRun={(id) => {
                  setIssueAnchor(null);
                  setDraftIndex(null);
                  setSelectedRunId(id);
                  setActiveViolationId(null);
                }}
                onRejudge={async (vid) => {
                  setUploading(true);
                  try {
                    await apiV2.rejudgeVersion(activeWorkspace.id, vid);
                    setSelectedRunId(null);
                    setActiveViolationId(null);
                    setRunRefresh((n) => n + 1);
                    notify('已按当前规范重判，论文版本不变');
                  } catch (err) {
                    notify(err instanceof ApiError ? err.message : '重判失败');
                  } finally {
                    setUploading(false);
                  }
                }}
                onSelectVersion={(vid) => {
                  setSelectedVersionId(vid);
                  setActiveViolationId(null);
                }}
                onOpenUpload={() => setUploadOpen(true)}
                onReanalyze={(id) => handleUploadVersion(undefined, id)}
                reanalyzing={uploading}
                activeViolationId={activeViolationId}
                onSelectViolation={selectViolation}
              />
            </div>
          )}

          {view === 'workspace-reader' && activeWorkspace && workspaceModule === 'annotated' && (
            <div
              id="ws-panel-annotated"
              role="tabpanel"
              aria-labelledby="ws-tab-annotated"
              className="annotated-tabpanel"
            >
              <AnnotatedPreviewView
                workspace={activeWorkspace}
                selectedVersionId={selectedVersionId}
                versionDetail={versionDetail}
                loadingVersion={loadingVersion}
                canUpload={user.role === 'student'}
                issues={workspaceIssues}
                activeIssueId={activeIssueId}
                issueAnchor={issueAnchor}
                annotatedPageMode={annotatedPageMode}
                onChangeAnnotatedPageMode={setAnnotatedPageMode}
                subMode={annotatedSubMode}
                onChangeSubMode={setAnnotatedSubMode}
                downloadingAnnotatedVersionId={downloadingAnnotatedVersionId}
                onDownloadAnnotatedPdf={handleDownloadAnnotatedPdf}
                onSelectVersion={(vid) => {
                  setSelectedVersionId(vid);
                  setActiveViolationId(null);
                }}
                onOpenUpload={() => setUploadOpen(true)}
                onSelectIssue={handleSelectPdfIssue}
                onIssueCreated={handlePdfIssueCreated}
                onNotify={notify}
              />
            </div>
          )}

          {view === 'mentor-classes' && (
            <MentorClassesView
              tasks={tasks}
              classes={classes}
              selectedClassId={selectedClassId}
              members={classMembers}
              workspaces={workspaces}
              onSelectClass={setSelectedClassId}
              onResetInvite={async (group) => {
                if (!window.confirm(`重置「${group.name}」邀请码？旧码立即失效，新码有效期 7 天。`)) return;
                try {
                  const updated = await apiV2.resetInvite(group.id);
                  setClasses((rows) => rows.map((row) => row.id === updated.id ? updated : row));
                  notify('已重置邀请码');
                } catch (err) {
                  notify(err instanceof ApiError ? err.message : '重置失败');
                }
              }}
              onRemoveMember={async (group, student) => {
                if (!window.confirm(`将${student.display_name}移出「${group.name}」？将撤销本班指导权限，保留论文和版本记录。`)) return;
                try {
                  await apiV2.removeMember(group.id, student.id);
                  setClassMembers((rows) => rows.filter((row) => row.id !== student.id));
                  await loadRoleData(user);
                  notify('已移出成员');
                } catch (err) {
                  notify(err instanceof ApiError ? err.message : '操作或刷新失败，请核对名单');
                }
              }}
              onCopyInvite={(code) => {
                navigator.clipboard?.writeText(code).catch(() => {});
                notify(`已复制邀请码 ${code}`);
              }}
              onOpenImport={(cid) => setImportClassId(cid)}
              onOpenWorkspace={openWorkspace}
            />
          )}

          {view === 'mentor-review-queue' && (
            <ReviewQueueView
              onOpenWorkspace={openWorkspace}
              onNotify={notify}
              onQueueCountChange={setPendingReviewsCount}
            />
          )}

          {view === 'secretary-tasks' && (
            <SecretaryTasksView
              tasks={tasks}
              busyTaskId={busyTaskId}
              onPublishTask={handlePublishTask}
              onOpenDashboard={(tid) => {
                setDashboardTaskId(tid);
                setView('secretary-dashboard');
              }}
              onOpenSpecUpgrade={(t) => setUpgradeTask(t)}
              onOpenTaskManage={(t) => setManageTask(t)}
              onOpenBlindRounds={(t) => {
                setBlindRoundsMode('double_blind');
                setBlindRoundsTargets([]);
                setBlindRoundsTask(t);
              }}
              onInspectSnapshot={async (snapshotId) => {
                setInspectSnapshot(null);
                setSnapshotOpen(true);
                try {
                  setInspectSnapshot(await apiV2.getSpecSnapshot(snapshotId));
                } catch (err) {
                  notify(err instanceof ApiError ? err.message : '加载快照失败');
                }
              }}
            />
          )}

          {view === 'secretary-dashboard' && (
            <SecretaryDashboardView
              tasks={tasks}
              selectedTaskId={dashboardTaskId}
              refreshSignal={dashboardRefreshTick}
              onSelectTask={setDashboardTaskId}
              onOpenSpecUpgrade={(t) => setUpgradeTask(t)}
              onOpenTaskManage={(t) => setManageTask(t)}
              onOpenBlindRounds={(t, opts) => {
                setBlindRoundsMode(opts?.mode ?? 'double_blind');
                setBlindRoundsTargets(opts?.targetSubmissionIds ?? []);
                setBlindRoundsTask(t);
              }}
              onNotify={notify}
            />
          )}

          {view === 'secretary-specs' && (
            <SecretarySpecsView
              templates={templates}
              selectedDetail={selectedTemplateDetail}
              onSelectTemplate={async (tid) => {
                try {
                  setSelectedTemplateDetail(await apiV2.getSpecTemplate(tid));
                } catch (err) {
                  notify(err instanceof ApiError ? err.message : '加载模板详情失败');
                }
              }}
              onRuleSaved={(updated) => {
                setSelectedTemplateDetail((prev) => prev && ({
                  ...prev, rule_items: prev.rule_items.map((item) => item.id === updated.id ? updated : item),
                }));
                notify('规则已更新，已发布的快照保持不变');
              }}
              onToggleRule={handleToggleRule}
            />
          )}
        </div>
      </main>

      {hasInspector && (
        <aside className="ws-inspector" aria-label="自动检测检查器">
          <div className="inspector-head">
            <span className="inspector-title">
              <span className="status-dot" data-tone="auto" />
              自动格式检测（辅助）
            </span>
            <button
              type="button"
              className="icon-btn"
              aria-label="收起检查器"
              onClick={() => setInspectorCollapsed(true)}
            >
              <X size={14} strokeWidth={1.65} />
            </button>
          </div>
          <WorkspaceInspector
            key={activeWorkspace.id}
            discussion={{
              workspace: activeWorkspace,
              mentor: user.role === 'mentor',
              draftIndex,
              onDraft: draftAt,
              onLocate: locateIssue,
              issues: workspaceIssues,
              activeIssueId,
              issueSelectTick,
              onIssuesRefresh: () => setIssuesRefresh((n) => n + 1),
            }}
            versionDetail={versionDetail}
            activeViolationId={activeViolationId}
            onSelectViolation={selectViolation}
          />
        </aside>
      )}

      {/* Mobile Navigation Drawer */}
      <dialog
        ref={drawerRef}
        className="ws-drawer"
        aria-label="移动端导航"
        {...({ closedby: 'any' } as Record<string, string>)}
      >
        <div className="ws-drawer-head">
          <span className="ws-drawer-title">论文协作台</span>
          <button
            type="button"
            className="icon-btn"
            aria-label="关闭导航"
            onClick={() => drawerRef.current?.close()}
          >
            <X size={16} strokeWidth={1.65} />
          </button>
        </div>
        <div className="ws-drawer-body scroller">{sidebarContent}</div>
      </dialog>

      {/* Dialogs */}
      <ModalDialog open={joinOpen} title="凭邀请码加入班级" onClose={() => setJoinOpen(false)}>
        <form onSubmit={handleJoinClass} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="form-field">
            <label htmlFor="invite-code-input">班级邀请码</label>
            <input
              id="invite-code-input"
              className="form-input mono"
              placeholder="输入导师提供的班级邀请码"
              value={inviteCode}
              onChange={(e) => setInviteCode(e.target.value)}
              required
            />
          </div>
          <div className="dialog-actions">
            <button type="button" className="btn-subtle" onClick={() => setJoinOpen(false)}>
              取消
            </button>
            <button type="submit" className="cta-primary">
              加入班级
            </button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog open={createClassOpen} title="新建指导班级" onClose={() => setCreateClassOpen(false)}>
        <form onSubmit={handleCreateClass} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="form-field">
            <label htmlFor="class-name-input">班级名称</label>
            <input
              id="class-name-input"
              className="form-input"
              placeholder="例如：2027 届软件工程毕业论文指导组"
              value={newClassName}
              onChange={(e) => setNewClassName(e.target.value)}
              required
            />
          </div>
          <div className="dialog-actions">
            <button type="button" className="btn-subtle" onClick={() => setCreateClassOpen(false)}>
              取消
            </button>
            <button type="submit" className="cta-primary">
              创建并生成邀请码
            </button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={importClassId !== null}
        title="批量导入学生名单"
        onClose={() => setImportClassId(null)}
      >
        <form onSubmit={handleImportMembers} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="form-field">
            <label htmlFor="import-csv-input">每行一位学生（学号,账号,姓名）</label>
            <textarea
              id="import-csv-input"
              className="form-input mono"
              rows={5}
              placeholder={'20220103,stu_wang,王磊\n20220104,stu_zhao,赵敏'}
              value={importText}
              onChange={(e) => setImportText(e.target.value)}
              required
            />
          </div>
          <div className="dialog-actions">
            <button type="button" className="btn-subtle" onClick={() => setImportClassId(null)}>
              取消
            </button>
            <button type="submit" className="cta-primary">
              确认导入
            </button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog open={createTaskOpen} title="新建论文任务" onClose={() => setCreateTaskOpen(false)}>
        <CreateTaskForm
          templates={templates}
          classes={classes}
          onCancel={() => setCreateTaskOpen(false)}
          onSubmit={async (payload) => {
            try {
              const created = await apiV2.createTask(payload);
              setTasks((prev) => [created, ...prev]);
              setCreateTaskOpen(false);
              setView('secretary-tasks');
              refreshTodos();
              notify(`已创建任务草稿「${created.title}」`);
            } catch (err) {
              notify(err instanceof ApiError ? err.message : '创建任务失败');
            }
          }}
        />
      </ModalDialog>

      <ModalDialog open={cloneSpecOpen} title="克隆创建新规范模板" onClose={() => setCloneSpecOpen(false)}>
        <form onSubmit={handleCloneTemplate} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="form-field">
            <label htmlFor="clone-source">基于已有模板克隆</label>
            <select
              id="clone-source"
              className="form-input"
              value={cloneSourceId}
              onChange={(e) => setCloneSourceId(e.target.value)}
              required
            >
              {templates.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name} (v{t.version})
                </option>
              ))}
            </select>
          </div>
          <div className="form-field">
            <label htmlFor="clone-code">模板编号</label>
            <input
              id="clone-code"
              className="form-input mono"
              placeholder="例如：cs-bachelor-2027"
              value={cloneCode}
              onChange={(e) => setCloneCode(e.target.value)}
              required
            />
          </div>
          <div className="form-field">
            <label htmlFor="clone-name">模板名称</label>
            <input
              id="clone-name"
              className="form-input"
              placeholder="例如：计算机学院 2027 本科论文规范"
              value={cloneName}
              onChange={(e) => setCloneName(e.target.value)}
              required
            />
          </div>
          <div className="form-field">
            <label htmlFor="clone-degree">适用论文类型</label>
            <select
              id="clone-degree"
              className="form-input"
              value={cloneDegree}
              onChange={(e) => setCloneDegree(e.target.value as DegreeLevel)}
            >
              <option value="bachelor">本科毕业论文</option>
              <option value="master">硕士学位论文</option>
              <option value="doctor">博士学位论文</option>
              <option value="course">课程论文</option>
              <option value="general">通用规范</option>
            </select>
          </div>
          <div className="dialog-actions">
            <button type="button" className="btn-subtle" onClick={() => setCloneSpecOpen(false)}>
              取消
            </button>
            <button type="submit" className="cta-primary">
              创建模板
            </button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog open={snapshotOpen} title="已冻结规范快照（只读）" onClose={() => setSnapshotOpen(false)}>
        <SnapshotInspectBody snapshot={inspectSnapshot} />
        <div className="dialog-actions">
          <button type="button" className="btn-subtle" onClick={() => setSnapshotOpen(false)}>
            关闭
          </button>
        </div>
      </ModalDialog>

      <ModalDialog open={uploadOpen} title="上传新论文版本" onClose={() => setUploadOpen(false)}>
        <form onSubmit={handleUploadVersion} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="form-field">
            <label htmlFor="paper-file-input">选择论文原件（.docx 或 .pdf）</label>
            <input
              id="paper-file-input"
              type="file"
              accept=".docx,.pdf"
              className="form-input"
              onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
              required
            />
          </div>
          <div className="form-field">
            <label htmlFor="paper-note-input">版本说明（可选）</label>
            <input
              id="paper-note-input"
              className="form-input"
              placeholder="例如：修订第三章图题与参考文献编号"
              value={uploadNote}
              onChange={(e) => setUploadNote(e.target.value)}
            />
          </div>
          <div className="dialog-actions">
            <button type="button" className="btn-subtle" onClick={() => setUploadOpen(false)}>
              取消
            </button>
            <button type="submit" className="cta-primary" disabled={uploading || !uploadFile}>
              <Upload size={13} strokeWidth={1.65} />
              <span>{uploading ? '上传中…' : '上传并自动检测'}</span>
            </button>
          </div>
        </form>
      </ModalDialog>

      <BlindRoundsDialog
        task={blindRoundsTask}
        initialMode={blindRoundsMode}
        initialTargetSubmissionIds={blindRoundsTargets}
        onChanged={() => setDashboardRefreshTick((n) => n + 1)}
        onClose={() => setBlindRoundsTask(null)}
        onNotify={notify}
      />

      {activeWorkspace && (
        <FormalSubmitDialog
          open={submitOpen}
          workspaceId={activeWorkspace.id}
          versionId={selectedVersionId}
          onClose={() => setSubmitOpen(false)}
          onNotify={notify}
          onSubmitted={async (created) => {
            notify(`已完成第 #${created.sequence} 次正式交付，已进入导师终评队列`);
            loadWorkspaceDelivery(activeWorkspace.id);
            refreshTodos();
            try {
              const updated = await apiV2.getWorkspace(activeWorkspace.id);
              setWorkspaces((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
            } catch {
              // ignore refresh error
            }
          }}
        />
      )}

      {activeWorkspace && (
        <SpecDiffDialog
          open={specDiffOpen}
          taskId={activeWorkspace.task_id}
          onClose={() => setSpecDiffOpen(false)}
          canRejudge={
            user.role === 'student' &&
            Boolean(versionDetail) &&
            versionDetail?.id === activeWorkspace.latest_valid_version_id &&
            (activeWorkspace.status === 'in_progress' || activeWorkspace.status === 'revision_requested') &&
            Boolean(activeWorkspace.active_spec_snapshot_id) &&
            activeWorkspace.active_spec_snapshot_id !== versionDetail?.spec_snapshot_id
          }
          rejudging={uploading}
          onRejudgeNow={async () => {
            if (!versionDetail) return;
            setUploading(true);
            try {
              await apiV2.rejudgeVersion(activeWorkspace.id, versionDetail.id);
              setSelectedRunId(null);
              setActiveViolationId(null);
              setRunRefresh((n) => n + 1);
              setSpecDiffOpen(false);
              refreshTodos();
              notify('已按新规范完成免重传重判，原稿版本不变');
            } catch (err) {
              notify(err instanceof ApiError ? err.message : '重判失败');
            } finally {
              setUploading(false);
            }
          }}
        />
      )}

      {activeWorkspace && user.role === 'student' && (
        <DocxAssistantDialog
          open={docxAssistantOpen}
          workspaceId={activeWorkspace.id}
          versionId={selectedVersionId}
          versionNo={versionDetail?.version_no ?? null}
          onClose={() => setDocxAssistantOpen(false)}
          onNotify={notify}
          onImportedVersion={async (accepted) => {
            try {
              const updated = await apiV2.getWorkspace(activeWorkspace.id);
              setWorkspaces((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
              setSelectedVersionId(accepted.version_id);
              refreshTodos();
              notify(`已自独立 DOCX 辅助副本导入为 v${accepted.version_no}，原版本保持不变`);
            } catch (err) {
              notify(err instanceof ApiError ? err.message : '刷新工作空间失败');
            }
          }}
        />
      )}

      {user.role === 'secretary' && (
        <>
          <SpecUpgradeDialog
            open={upgradeTask !== null}
            task={upgradeTask}
            onClose={() => setUpgradeTask(null)}
            onUpgraded={() => {
              if (user) loadRoleData(user);
            }}
            onNotify={notify}
          />
          <TaskManageDialog
            open={manageTask !== null}
            task={manageTask}
            onClose={() => setManageTask(null)}
            onUpdated={(updated) => {
              setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
              setManageTask(updated);
              refreshTodos();
            }}
            onNotify={notify}
          />
        </>
      )}

      {toast && (
        <div className="toast-region" aria-live="polite">
          <div className="toast">{toast}</div>
        </div>
      )}
    </div>
  );
}
