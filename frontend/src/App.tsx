import { useCallback, useEffect, useRef, useState } from 'react';
import { BookOpen, LogOut, PanelLeftClose, X } from 'lucide-react';
import { ApiError, apiV2 } from './api/v2';
import { AppDialogs } from './components/AppDialogs';
import { AppSidebar } from './components/AppSidebar';
import { AppTopbar } from './components/AppTopbar';
import { FormatBatchView } from './components/FormatCheck';
import { LoginView } from './components/LoginView';
import { RoleTodoHomeView } from './components/RoleTodoHomeView';
import {
  MentorClassesView,
  SecretarySpecsView,
  SecretaryTasksView,
  StudentTasksView,
} from './components/RoleViews';
import { SecretaryDashboardView } from './components/SecretaryDashboardView';
import { WorkspaceReaderView } from './components/WorkspaceReaderView';
import { useRoleSession } from './hooks/useRoleSession';
import { useWorkspaceData } from './hooks/useWorkspaceData';
import { useWorkspaceRealtime } from './hooks/useWorkspaceRealtime';
import type {
  VersionUpload,
  Account,
  PaperTask,
  RoleTodoItem,
  SpecSnapshot,
  WorkspaceSummary,
} from './types/v2';

const ROLE_LABEL: Record<Account['role'], string> = {
  student: '学生',
  mentor: '导师',
  secretary: '教秘',
};

export default function App() {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [dashboardTaskId, setDashboardTaskId] = useState<string | null>(null);
  const [busyTaskId, setBusyTaskId] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  // Dialog states
  const [joinOpen, setJoinOpen] = useState(false);
  const [createClassOpen, setCreateClassOpen] = useState(false);
  const [importClassId, setImportClassId] = useState<string | null>(null);
  const [createTaskOpen, setCreateTaskOpen] = useState(false);
  const [cloneSpecOpen, setCloneSpecOpen] = useState(false);
  const [inspectSnapshot, setInspectSnapshot] = useState<SpecSnapshot | null>(null);
  const [snapshotOpen, setSnapshotOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [submitOpen, setSubmitOpen] = useState(false);
  const [specDiffOpen, setSpecDiffOpen] = useState(false);
  const [publishTask, setPublishTask] = useState<PaperTask | null>(null);
  const [upgradeTask, setUpgradeTask] = useState<PaperTask | null>(null);
  const [manageTask, setManageTask] = useState<PaperTask | null>(null);

  const drawerRef = useRef<HTMLDialogElement>(null);
  const notify = useCallback((message: string) => setToast(message), []);

  const session = useRoleSession(notify);
  const { user, view, setView } = session;
  const ws = useWorkspaceData({
    workspaces: session.workspaces,
    setWorkspaces: session.setWorkspaces,
    notify,
  });

  const handleWorkspaceUpdated = useCallback(
    (updated: WorkspaceSummary) => {
      session.setWorkspaces((prev) =>
        prev.some((w) => w.id === updated.id)
          ? prev.map((w) => (w.id === updated.id ? updated : w))
          : [updated, ...prev],
      );
    },
    [session.setWorkspaces],
  );

  const realtimeState = useWorkspaceRealtime({
    enabled: view === 'workspace-reader',
    workspaceId: ws.activeWorkspaceId,
    user,
    selectedVersionIdRef: ws.selectedVersionIdRef,
    onSelectVersion: ws.selectVersion,
    onWorkspaceUpdated: handleWorkspaceUpdated,
    onVersionDetailUpdated: ws.setVersionDetail,
    onLoadDelivery: ws.loadWorkspaceDelivery,
  });

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 2600);
    return () => window.clearTimeout(timer);
  }, [toast]);

  function openWorkspace(workspaceId: string, versionId?: string) {
    const existing = session.workspaces.find((w) => w.id === workspaceId);
    if (workspaceId !== ws.activeWorkspaceId) ws.setVersionDetail(null);
    ws.setActiveWorkspaceId(workspaceId);
    ws.setSelectedVersionId(
      versionId ?? existing?.versions[existing.versions.length - 1]?.id ?? null,
    );
    setView('workspace-reader');
    drawerRef.current?.close();
    apiV2
      .getWorkspace(workspaceId)
      .then((fresh) => {
        handleWorkspaceUpdated(fresh);
        if (!versionId && !existing && fresh.versions.length > 0) {
          ws.setSelectedVersionId(fresh.versions[fresh.versions.length - 1].id);
        }
      })
      .catch(() => {});
  }

  function handleLogout() {
    session.clearSession();
    ws.resetWorkspaceState();
    setDashboardTaskId(null);
    setUpgradeTask(null);
    setManageTask(null);
    setSpecDiffOpen(false);
  }

  async function handleClaimTask(taskId: string) {
    setBusyTaskId(taskId);
    try {
      const created = await apiV2.claimTask(taskId);
      session.setWorkspaces((prev) => [created, ...prev.filter((item) => item.id !== created.id)]);
      session.setTasks((prev) =>
        prev.map((t) => (t.id === taskId ? { ...t, claimed_workspace_id: created.id } : t)),
      );
      ws.setActiveWorkspaceId(created.id);
      ws.setSelectedVersionId(null);
      setView('workspace-reader');
      session.refreshTodos();
      notify('已认领任务并创建个人论文工作空间');
    } catch (err) {
      notify(err instanceof ApiError ? err.message : '认领失败');
    } finally {
      setBusyTaskId(null);
    }
  }

  function handleTaskPublished(updated: PaperTask) {
    session.setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    setPublishTask(null);
    session.refreshTodos();
    notify('任务已发布，规范和约束说明已冻结');
  }

  function handleTodoAction(item: RoleTodoItem) {
    if (item.kind === 'claim_task' && item.task_id) return void handleClaimTask(item.task_id);
    if (item.kind === 'assign_guidance' || item.kind === 'publish_task') return setView('secretary-tasks');
    if (item.kind === 'task_board' && item.task_id) {
      setDashboardTaskId(item.task_id);
      return setView('secretary-dashboard');
    }
    if (item.workspace_id) {
      openWorkspace(item.workspace_id);
      if (item.kind === 'spec_changed') setSpecDiffOpen(true);
      return;
    }
    setView(user?.role === 'student' ? 'student-tasks' : 'secretary-tasks');
  }

  async function showAcceptedVersion(accepted: { version_id: string; version_no: number }, workspaceId: string) {
    notify(`已受理 v${accepted.version_no}，正在后台解析`);
    try {
      handleWorkspaceUpdated(await apiV2.getWorkspace(workspaceId));
      ws.setSelectedVersionId(accepted.version_id);
    } catch {
      notify(`v${accepted.version_no} 已上传成功，页面刷新失败，请手动刷新`);
    }
  }

  /** Rejects when refused: the upload form shows the reason itself, and keeps what was typed. */
  async function handleUploadVersion(upload: VersionUpload) {
    if (!ws.activeWorkspaceId) return;
    const accepted = await apiV2.uploadVersion(ws.activeWorkspaceId, upload);
    setUploadOpen(false);
    await showAcceptedVersion(accepted, ws.activeWorkspaceId);
    session.refreshTodos();
  }

  async function handleReanalyze(sourceId: string) {
    if (!ws.activeWorkspaceId || uploading) return;
    setUploading(true);
    try {
      await showAcceptedVersion(await apiV2.reanalyzeVersion(ws.activeWorkspaceId, sourceId), ws.activeWorkspaceId);
    } catch (err) {
      notify(err instanceof ApiError ? err.message : '重新解析失败');
    } finally {
      setUploading(false);
    }
  }

  if (session.authChecking) {
    return (
      <main className="login-stage">
        <div className="empty-state">正在恢复登录状态…</div>
      </main>
    );
  }
  if (!user) return <LoginView onAuthenticated={session.handleAuthenticated} />;

  const sidebarNode = (
    <AppSidebar
      user={user}
      view={view}
      todos={session.todos}
      tasks={session.tasks}
      classes={session.classes}
      templates={session.templates}
      workspaces={session.workspaces}
      activeWorkspaceId={ws.activeWorkspaceId}
      activeWorkspace={ws.activeWorkspace}
      selectedVersionId={ws.selectedVersionId}
      onSelectView={setView}
      onRefreshTodos={session.refreshTodos}
      onOpenWorkspace={openWorkspace}
      onSelectVersion={ws.setSelectedVersionId}
      onCloseDrawer={() => drawerRef.current?.close()}
    />
  );
  // Also at the foot of the drawer, which takes the place of the sidebar in a narrow window.
  const accountNode = (
    <div className="sidebar-foot">
      <div className="user-chip">
        <span className={`avatar ${user.role === 'mentor' ? 'avatar-mentor' : ''}`}>{user.display_name.slice(0, 1)}</span>
        <div className="user-meta">
          <div className="user-name">{user.display_name}</div>
          <div className="user-sub">{ROLE_LABEL[user.role]}{user.student_no ? ` · ${user.student_no}` : ''}</div>
        </div>
      </div>
      <button type="button" className="icon-btn" aria-label="退出登录" onClick={handleLogout}>
        <LogOut size={15} strokeWidth={1.65} />
      </button>
    </div>
  );

  return (
    <div
      className="ws-shell"
      data-sidebar-collapsed={sidebarCollapsed ? 'true' : 'false'}
    >
      <aside className="ws-sidebar" aria-label="侧栏导航">
        <div className="sidebar-head">
          <div className="ws-brand">
            <span className="ws-brand-mark" aria-hidden="true"><BookOpen size={13} strokeWidth={1.8} /></span>
            <span className="ws-brand-name">论文协作台</span>
          </div>
          <button type="button" className="icon-btn desktop-sidebar-toggle" aria-label="收起侧栏" onClick={() => setSidebarCollapsed(true)}>
            <PanelLeftClose size={15} strokeWidth={1.65} />
          </button>
        </div>
        {sidebarNode}
        {accountNode}
      </aside>

      <main className="ws-main">
        <AppTopbar
          user={user}
          view={view}
          sidebarCollapsed={sidebarCollapsed}
          activeWorkspace={ws.activeWorkspace}
          versionDetail={ws.versionDetail}
          onOpenMobileDrawer={() => drawerRef.current?.showModal()}
          onExpandSidebar={() => setSidebarCollapsed(false)}
          onOpenJoin={() => setJoinOpen(true)}
          onOpenUpload={() => setUploadOpen(true)}
          onOpenCreateClass={session.classes.some((group) => group.status === 'active') ? undefined : () => setCreateClassOpen(true)}
          onOpenCreateTask={() => setCreateTaskOpen(true)}
          onOpenCloneSpec={() => setCloneSpecOpen(true)}
        />

        <div className="doc-scroller scroller">
          {user.role !== 'mentor' && (view === 'student-home' || view === 'secretary-home') && (
            <RoleTodoHomeView role={user.role} todos={session.todos} loading={session.loadingTodos} busyTaskId={busyTaskId} onRefresh={session.refreshTodos} onAct={handleTodoAction} />
          )}
          {view === 'student-tasks' && (
            <StudentTasksView classes={session.classes} tasks={session.tasks} workspaces={session.workspaces} busyTaskId={busyTaskId} onClaimTask={handleClaimTask} onOpenWorkspace={openWorkspace} onOpenJoinClass={() => setJoinOpen(true)} />
          )}
          {view === 'workspace-reader' && ws.activeWorkspace && (
            <WorkspaceReaderView
              workspace={ws.activeWorkspace}
              task={session.tasks.find((t) => t.id === ws.activeWorkspace!.task_id) ?? null}
              snapshot={ws.activeSnapshot}
              selectedVersionId={ws.selectedVersionId}
              versionDetail={ws.versionDetail}
              loadingVersion={ws.loadingVersion}
              realtimeState={realtimeState}
              focusAnchor={ws.focusAnchor}
              canUpload={user.role === 'student'}
              submissions={ws.submissions}
              onOpenSubmit={() => setSubmitOpen(true)}
              onOpenSpecDiff={() => setSpecDiffOpen(true)}
              onNotify={notify}
              onSelectVersion={ws.setSelectedVersionId}
              onOpenUpload={() => setUploadOpen(true)}
              onReanalyze={(id) => void handleReanalyze(id)}
              reanalyzing={uploading}
              onLocate={ws.setFocusAnchor}
              onBackToBatch={user.role === 'mentor' ? () => setView('mentor-format-check') : undefined}
            />
          )}
          {view === 'mentor-format-check' && (
            <FormatBatchView tasks={session.tasks} onOpenWorkspace={openWorkspace} onNotify={notify} />
          )}
          {view === 'mentor-classes' && (
            <MentorClassesView
              tasks={session.tasks}
              classes={session.classes}
              selectedClassId={session.selectedClassId}
              members={session.classMembers}
              workspaces={session.workspaces}
              onSelectClass={session.setSelectedClassId}
              onResetInvite={async (group) => {
                if (!window.confirm(`重置「${group.name}」邀请码？旧码立即失效，新码有效期 7 天。`)) return;
                try {
                  const updated = await apiV2.resetInvite(group.id);
                  session.setClasses((rows) => rows.map((row) => (row.id === updated.id ? updated : row)));
                  notify('已重置邀请码');
                } catch (err) { notify(err instanceof ApiError ? err.message : '重置失败'); }
              }}
              onRemoveMember={async (group, student) => {
                if (!window.confirm(`将${student.display_name}移出「${group.name}」？将撤销本班指导权限，保留论文和版本记录。`)) return;
                try {
                  await apiV2.removeMember(group.id, student.id);
                  session.setClassMembers((rows) => rows.filter((row) => row.id !== student.id));
                  await session.loadRoleData(user);
                  notify('已移出成员');
                } catch (err) { notify(err instanceof ApiError ? err.message : '操作或刷新失败，请核对名单'); }
              }}
              onCopyInvite={(code) => { navigator.clipboard?.writeText(code).catch(() => {}); notify(`已复制邀请码 ${code}`); }}
              onOpenImport={setImportClassId}
              onOpenWorkspace={openWorkspace}
            />
          )}
          {view === 'secretary-tasks' && (
            <SecretaryTasksView
              tasks={session.tasks}
              onPublishTask={setPublishTask}
              onOpenDashboard={(tid) => { setDashboardTaskId(tid); setView('secretary-dashboard'); }}
              onOpenSpecUpgrade={setUpgradeTask}
              onOpenTaskManage={setManageTask}
              onInspectSnapshot={async (snapshotId) => {
                setInspectSnapshot(null);
                setSnapshotOpen(true);
                try { setInspectSnapshot(await apiV2.getSpecSnapshot(snapshotId)); }
                catch (err) { notify(err instanceof ApiError ? err.message : '加载快照失败'); }
              }}
            />
          )}
          {view === 'secretary-dashboard' && (
            <SecretaryDashboardView
              tasks={session.tasks}
              selectedTaskId={dashboardTaskId}
              onSelectTask={setDashboardTaskId}
              onOpenSpecUpgrade={setUpgradeTask}
              onOpenTaskManage={setManageTask}
              onNotify={notify}
            />
          )}
          {view === 'secretary-specs' && (
            <SecretarySpecsView templates={session.templates} />
          )}
        </div>
      </main>

      <dialog ref={drawerRef} className="ws-drawer" aria-label="移动端导航" {...({ closedby: 'any' } as Record<string, string>)}>
        <div className="ws-drawer-head">
          <span className="ws-drawer-title">论文协作台</span>
          <button type="button" className="icon-btn" aria-label="关闭导航" onClick={() => drawerRef.current?.close()}>
            <X size={16} strokeWidth={1.65} />
          </button>
        </div>
        <div className="ws-drawer-body scroller">{sidebarNode}</div>
        {accountNode}
      </dialog>

      <AppDialogs
        user={user}
        classes={session.classes}
        templates={session.templates}
        activeWorkspace={ws.activeWorkspace}
        selectedVersionId={ws.selectedVersionId}
        joinOpen={joinOpen}
        onCloseJoin={() => setJoinOpen(false)}
        createClassOpen={createClassOpen}
        onCloseCreateClass={() => setCreateClassOpen(false)}
        importClassId={importClassId}
        onCloseImport={() => setImportClassId(null)}
        createTaskOpen={createTaskOpen}
        onCloseCreateTask={() => setCreateTaskOpen(false)}
        cloneSpecOpen={cloneSpecOpen}
        onCloseCloneSpec={() => setCloneSpecOpen(false)}
        inspectSnapshot={inspectSnapshot}
        snapshotOpen={snapshotOpen}
        onCloseSnapshot={() => setSnapshotOpen(false)}
        uploadOpen={uploadOpen}
        onCloseUpload={() => setUploadOpen(false)}
        submitOpen={submitOpen}
        onCloseSubmit={() => setSubmitOpen(false)}
        specDiffOpen={specDiffOpen}
        onCloseSpecDiff={() => setSpecDiffOpen(false)}
        publishTask={publishTask}
        onClosePublishTask={() => setPublishTask(null)}
        onTaskPublished={handleTaskPublished}
        upgradeTask={upgradeTask}
        onCloseUpgradeTask={() => setUpgradeTask(null)}
        manageTask={manageTask}
        onCloseManageTask={() => setManageTask(null)}
        onTaskUpdated={(updated) => { session.setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t))); setManageTask(updated); }}
        onLoadRoleData={session.loadRoleData}
        onRefreshTodos={session.refreshTodos}
        onNotify={notify}
        onClassCreated={(cid) => { session.setSelectedClassId(cid); setView('mentor-classes'); }}
        onMembersImported={async (cid) => {
          session.setSelectedClassId(cid);
          if (cid === session.selectedClassId) session.setClassMembers(await apiV2.listClassMembers(cid));
        }}
        onTaskCreated={(created) => { session.setTasks((prev) => [created, ...prev]); setView('secretary-tasks'); }}
        onUploadVersion={handleUploadVersion}
        onWorkspaceRefreshed={handleWorkspaceUpdated}
        onLoadWorkspaceDelivery={ws.loadWorkspaceDelivery}
      />

      {toast && <div className="toast-region" aria-live="polite"><div className="toast">{toast}</div></div>}
    </div>
  );
}
