import { useCallback, useEffect, useRef, useState } from 'react';
import { BookOpen, LogOut, PanelLeftClose, X } from 'lucide-react';
import { ApiError, apiV2 } from './api/v2';
import { AppDialogs } from './components/AppDialogs';
import { AppSidebar } from './components/AppSidebar';
import { AppTopbar } from './components/AppTopbar';
import { LoginView } from './components/LoginView';
import { ReviewQueueView } from './components/ReviewQueueView';
import { RoleTodoHomeView } from './components/RoleTodoHomeView';
import {
  MentorClassesView,
  SecretarySpecsView,
  SecretaryTasksView,
  StudentTasksView,
} from './components/RoleViews';
import { SecretaryDashboardView } from './components/SecretaryDashboardView';
import { WorkspaceInspector, WorkspaceReaderView } from './components/WorkspaceReaderView';
import { useRoleSession } from './hooks/useRoleSession';
import { useWorkspaceData } from './hooks/useWorkspaceData';
import { useWorkspaceRealtime } from './hooks/useWorkspaceRealtime';
import type {
  Account,
  IssueAnchor,
  PaperTask,
  RoleTodoItem,
  SpecSnapshot,
  WorkspaceIssue,
  WorkspaceSummary,
} from './types/v2';

const ROLE_LABEL: Record<Account['role'], string> = {
  student: '学生',
  mentor: '导师',
  secretary: '教秘',
};

export default function App() {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [inspectorCollapsed, setInspectorCollapsed] = useState(false);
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
  const [docxAssistantOpen, setDocxAssistantOpen] = useState(false);
  const [upgradeTask, setUpgradeTask] = useState<PaperTask | null>(null);
  const [manageTask, setManageTask] = useState<PaperTask | null>(null);
  const [blindRoundsTask, setBlindRoundsTask] = useState<PaperTask | null>(null);
  const [blindRoundsMode, setBlindRoundsMode] = useState<
    'double_blind' | 'single_blind' | 'arbitration' | 'mentor_default'
  >('double_blind');
  const [blindRoundsTargets, setBlindRoundsTargets] = useState<string[]>([]);
  const [dashboardRefreshTick, setDashboardRefreshTick] = useState(0);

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
    selectedRunIdRef: ws.selectedRunIdRef,
    onSelectVersion: ws.selectVersion,
    onWorkspaceUpdated: handleWorkspaceUpdated,
    onVersionDetailUpdated: ws.setVersionDetail,
    onIssuesUpdated: ws.setWorkspaceIssues,
    onLoadDelivery: ws.loadWorkspaceDelivery,
  });

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 2600);
    return () => window.clearTimeout(timer);
  }, [toast]);

  function draftAt(index: number | null) {
    ws.setDraftIndex(index);
    setInspectorCollapsed(false);
    ws.setActiveViolationId(null);
    ws.setIssueAnchor(
      index !== null && ws.versionDetail?.run_id
        ? { version_id: ws.versionDetail.id, run_id: ws.versionDetail.run_id, paragraph_index: index }
        : null,
    );
  }

  function locateIssue(anchor: IssueAnchor, issueId?: string) {
    if (anchor.version_id !== ws.selectedVersionId) {
      ws.setSelectedVersionId(anchor.version_id);
      ws.setSelectedRunId(anchor.run_id);
    } else if (anchor.run_id && anchor.run_id !== ws.selectedRunId) {
      ws.setSelectedRunId(anchor.run_id);
    }
    ws.setActiveViolationId(null);
    ws.setActiveIssueId(issueId ?? null);
    ws.setIssueAnchor({ ...anchor });
    if (window.matchMedia('(max-width: 759px)').matches) setInspectorCollapsed(true);
  }

  function handleSelectCanvasIssue(issue: WorkspaceIssue) {
    ws.setActiveViolationId(null);
    ws.setActiveIssueId(issue.id);
    ws.setIssueSelectTick((n) => n + 1);
    ws.setIssueAnchor({ ...issue.anchor });
    setInspectorCollapsed(false);
  }

  function handleCanvasIssueCreated(created: WorkspaceIssue) {
    ws.setWorkspaceIssues((prev) => [created, ...prev.filter((i) => i.id !== created.id)]);
    ws.setActiveViolationId(null);
    ws.setActiveIssueId(created.id);
    ws.setIssueSelectTick((n) => n + 1);
    ws.setIssueAnchor({ ...created.anchor });
    setInspectorCollapsed(false);
    ws.setIssuesRefresh((n) => n + 1);
  }

  function openWorkspace(workspaceId: string) {
    const existing = session.workspaces.find((w) => w.id === workspaceId);
    if (workspaceId !== ws.activeWorkspaceId) ws.setVersionDetail(null);
    ws.setActiveWorkspaceId(workspaceId);
    ws.setActiveViolationId(null);
    ws.setSelectedVersionId(
      existing && existing.versions.length > 0 ? existing.versions[existing.versions.length - 1].id : null,
    );
    setView('workspace-reader');
    drawerRef.current?.close();
    apiV2
      .getWorkspace(workspaceId)
      .then((fresh) => {
        handleWorkspaceUpdated(fresh);
        if (!existing && fresh.versions.length > 0) {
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
    setBlindRoundsTask(null);
    setSpecDiffOpen(false);
    setDocxAssistantOpen(false);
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

  async function handlePublishTask(taskId: string) {
    setBusyTaskId(taskId);
    try {
      const updated = await apiV2.publishTask(taskId);
      session.setTasks((prev) => prev.map((t) => (t.id === taskId ? updated : t)));
      session.refreshTodos();
      notify('任务已发布并固化不可变规范快照');
    } catch (err) {
      notify(err instanceof ApiError ? err.message : '发布失败');
    } finally {
      setBusyTaskId(null);
    }
  }

  function handleTodoAction(item: RoleTodoItem) {
    if (item.kind === 'claim_task' && item.task_id) return void handleClaimTask(item.task_id);
    if (item.kind === 'review_queue') return setView('mentor-review-queue');
    if (item.kind === 'assign_guidance' || item.kind === 'publish_task') return setView('secretary-tasks');
    if (item.kind === 'task_board' && item.task_id) {
      setDashboardTaskId(item.task_id);
      return setView('secretary-dashboard');
    }
    if (item.workspace_id) return openWorkspace(item.workspace_id);
    setView(user?.role === 'student' ? 'student-tasks' : user?.role === 'mentor' ? 'mentor-classes' : 'secretary-tasks');
  }

  async function handleUploadVersion(file?: File, note?: string, sourceId?: string) {
    if (!ws.activeWorkspaceId || (!sourceId && !file) || uploading) return;
    setUploading(true);
    try {
      const accepted = sourceId
        ? await apiV2.reanalyzeDocx(ws.activeWorkspaceId, sourceId)
        : await apiV2.uploadVersion(ws.activeWorkspaceId, file!, note ?? '');
      handleWorkspaceUpdated(await apiV2.getWorkspace(ws.activeWorkspaceId));
      ws.setActiveViolationId(null);
      ws.setSelectedVersionId(accepted.version_id);
      setUploadOpen(false);
      notify(`已受理 v${accepted.version_no}，后台正在执行格式分析`);
    } catch (err) {
      notify(err instanceof ApiError ? err.message : '上传失败');
    } finally {
      setUploading(false);
    }
  }

  async function handleRejudge(vid: string) {
    if (!ws.activeWorkspace) return;
    setUploading(true);
    try {
      await apiV2.rejudgeVersion(ws.activeWorkspace.id, vid);
      ws.setSelectedRunId(null);
      ws.setActiveViolationId(null);
      ws.setRunRefresh((n) => n + 1);
      setSpecDiffOpen(false);
      session.refreshTodos();
      notify('已按当前规范重判，论文版本不变');
    } catch (err) {
      notify(err instanceof ApiError ? err.message : '重判失败');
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

  const hasInspector = view === 'workspace-reader' && ws.activeWorkspace !== null;
  const sidebarNode = (
    <AppSidebar
      user={user}
      view={view}
      todos={session.todos}
      tasks={session.tasks}
      classes={session.classes}
      templates={session.templates}
      workspaces={session.workspaces}
      pendingReviewsCount={session.pendingReviewsCount}
      activeWorkspaceId={ws.activeWorkspaceId}
      activeWorkspace={ws.activeWorkspace}
      selectedVersionId={ws.selectedVersionId}
      versionDetail={ws.versionDetail}
      downloadingAnnotatedVersionId={ws.downloadingAnnotatedVersionId}
      onSelectView={setView}
      onRefreshTodos={session.refreshTodos}
      onOpenWorkspace={openWorkspace}
      onSelectVersion={(vid) => { ws.setSelectedVersionId(vid); ws.setActiveViolationId(null); }}
      onDownloadAnnotatedPdf={ws.handleDownloadAnnotatedPdf}
      onCloseDrawer={() => drawerRef.current?.close()}
    />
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
            <span className="ws-brand-mark" aria-hidden="true"><BookOpen size={13} strokeWidth={1.8} /></span>
            <span className="ws-brand-name">论文协作台</span>
          </div>
          <button type="button" className="icon-btn desktop-sidebar-toggle" aria-label="收起侧栏" onClick={() => setSidebarCollapsed(true)}>
            <PanelLeftClose size={15} strokeWidth={1.65} />
          </button>
        </div>
        {sidebarNode}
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
      </aside>

      <main className="ws-main">
        <AppTopbar
          user={user}
          view={view}
          sidebarCollapsed={sidebarCollapsed}
          inspectorCollapsed={inspectorCollapsed}
          hasInspector={hasInspector}
          activeWorkspace={ws.activeWorkspace}
          versionDetail={ws.versionDetail}
          pendingReviewsCount={session.pendingReviewsCount}
          annotatedPageMode={ws.annotatedPageMode}
          downloadingAnnotatedVersionId={ws.downloadingAnnotatedVersionId}
          onOpenMobileDrawer={() => drawerRef.current?.showModal()}
          onExpandSidebar={() => setSidebarCollapsed(false)}
          onToggleInspector={() => setInspectorCollapsed((v) => !v)}
          onChangeAnnotatedPageMode={ws.setAnnotatedPageMode}
          onDownloadAnnotatedPdf={ws.handleDownloadAnnotatedPdf}
          onOpenJoin={() => setJoinOpen(true)}
          onOpenUpload={() => setUploadOpen(true)}
          onOpenCreateClass={() => setCreateClassOpen(true)}
          onOpenCreateTask={() => setCreateTaskOpen(true)}
          onOpenCloneSpec={() => setCloneSpecOpen(true)}
          onOpenReviewQueue={() => setView('mentor-review-queue')}
        />

        <div className="doc-scroller scroller">
          {(view === 'student-home' || view === 'mentor-home' || view === 'secretary-home') && (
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
              issueAnchor={ws.issueAnchor}
              issues={ws.workspaceIssues}
              canUpload={user.role === 'student'}
              submissions={ws.submissions}
              workspaceReviews={ws.workspaceReviews}
              onOpenSubmit={() => setSubmitOpen(true)}
              onOpenSpecDiff={() => setSpecDiffOpen(true)}
              onOpenDocxAssistant={() => setDocxAssistantOpen(true)}
              onExportAnnotatedPdf={() => {
                if (ws.versionDetail) {
                  void ws.handleDownloadAnnotatedPdf({
                    id: ws.versionDetail.id,
                    version_no: ws.versionDetail.version_no,
                    file_name: ws.versionDetail.file_name,
                    run_id: ws.versionDetail.run_id,
                  });
                }
              }}
              onSelectIssue={handleSelectCanvasIssue}
              onIssueCreated={handleCanvasIssueCreated}
              onNotify={notify}
              onSelectRun={(id) => { ws.setIssueAnchor(null); ws.setDraftIndex(null); ws.setSelectedRunId(id); ws.setActiveViolationId(null); }}
              onRejudge={handleRejudge}
              onSelectVersion={(vid) => { ws.setSelectedVersionId(vid); ws.setActiveViolationId(null); }}
              onOpenUpload={() => setUploadOpen(true)}
              onReanalyze={(id) => void handleUploadVersion(undefined, undefined, id)}
              reanalyzing={uploading}
              activeIssueId={ws.activeIssueId}
              activeViolationId={ws.activeViolationId}
              onSelectViolation={(id) => { ws.setIssueAnchor(null); ws.setActiveIssueId(null); ws.setActiveViolationId(id); }}
            />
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
          {view === 'mentor-review-queue' && (
            <ReviewQueueView onOpenWorkspace={openWorkspace} onNotify={notify} onQueueCountChange={session.setPendingReviewsCount} />
          )}
          {view === 'secretary-tasks' && (
            <SecretaryTasksView
              tasks={session.tasks}
              busyTaskId={busyTaskId}
              onPublishTask={handlePublishTask}
              onOpenDashboard={(tid) => { setDashboardTaskId(tid); setView('secretary-dashboard'); }}
              onOpenSpecUpgrade={setUpgradeTask}
              onOpenTaskManage={setManageTask}
              onOpenBlindRounds={(t) => { setBlindRoundsMode('double_blind'); setBlindRoundsTargets([]); setBlindRoundsTask(t); }}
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
              refreshSignal={dashboardRefreshTick}
              onSelectTask={setDashboardTaskId}
              onOpenSpecUpgrade={setUpgradeTask}
              onOpenTaskManage={setManageTask}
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
              templates={session.templates}
              selectedDetail={session.selectedTemplateDetail}
              onSelectTemplate={async (tid) => {
                try { session.setSelectedTemplateDetail(await apiV2.getSpecTemplate(tid)); }
                catch (err) { notify(err instanceof ApiError ? err.message : '加载模板详情失败'); }
              }}
              onRuleSaved={(updated) => {
                session.setSelectedTemplateDetail((prev) =>
                  prev && { ...prev, rule_items: prev.rule_items.map((item) => (item.id === updated.id ? updated : item)) },
                );
                notify('规则已更新，已发布的快照保持不变');
              }}
              onToggleRule={session.handleToggleRule}
            />
          )}
        </div>
      </main>

      {hasInspector && ws.activeWorkspace && (
        <aside className="ws-inspector" aria-label="自动检测检查器">
          <div className="inspector-head">
            <span className="inspector-title"><span className="status-dot" data-tone="auto" />自动格式检测（辅助）</span>
            <button type="button" className="icon-btn" aria-label="收起检查器" onClick={() => setInspectorCollapsed(true)}>
              <X size={14} strokeWidth={1.65} />
            </button>
          </div>
          <WorkspaceInspector
            key={ws.activeWorkspace.id}
            discussion={{
              workspace: ws.activeWorkspace,
              mentor: user.role === 'mentor',
              draftIndex: ws.draftIndex,
              onDraft: draftAt,
              onLocate: locateIssue,
              issues: ws.workspaceIssues,
              activeIssueId: ws.activeIssueId,
              issueSelectTick: ws.issueSelectTick,
              onIssuesRefresh: () => ws.setIssuesRefresh((n) => n + 1),
            }}
            versionDetail={ws.versionDetail}
            activeViolationId={ws.activeViolationId}
            onSelectViolation={(id) => { ws.setIssueAnchor(null); ws.setActiveIssueId(null); ws.setActiveViolationId(id); }}
          />
        </aside>
      )}

      <dialog ref={drawerRef} className="ws-drawer" aria-label="移动端导航" {...({ closedby: 'any' } as Record<string, string>)}>
        <div className="ws-drawer-head">
          <span className="ws-drawer-title">论文协作台</span>
          <button type="button" className="icon-btn" aria-label="关闭导航" onClick={() => drawerRef.current?.close()}>
            <X size={16} strokeWidth={1.65} />
          </button>
        </div>
        <div className="ws-drawer-body scroller">{sidebarNode}</div>
      </dialog>

      <AppDialogs
        user={user}
        classes={session.classes}
        templates={session.templates}
        activeWorkspace={ws.activeWorkspace}
        selectedVersionId={ws.selectedVersionId}
        versionDetail={ws.versionDetail}
        uploading={uploading}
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
        docxAssistantOpen={docxAssistantOpen}
        onCloseDocxAssistant={() => setDocxAssistantOpen(false)}
        upgradeTask={upgradeTask}
        onCloseUpgradeTask={() => setUpgradeTask(null)}
        manageTask={manageTask}
        onCloseManageTask={() => setManageTask(null)}
        onTaskUpdated={(updated) => { session.setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t))); setManageTask(updated); }}
        blindRoundsTask={blindRoundsTask}
        blindRoundsMode={blindRoundsMode}
        blindRoundsTargets={blindRoundsTargets}
        onCloseBlindRounds={() => setBlindRoundsTask(null)}
        onDashboardRefresh={() => setDashboardRefreshTick((n) => n + 1)}
        onLoadRoleData={session.loadRoleData}
        onRefreshTodos={session.refreshTodos}
        onNotify={notify}
        onClassCreated={(cid) => { session.setSelectedClassId(cid); setView('mentor-classes'); }}
        onMembersImported={async (cid) => {
          session.setSelectedClassId(cid);
          if (cid === session.selectedClassId) session.setClassMembers(await apiV2.listClassMembers(cid));
        }}
        onTaskCreated={(created) => { session.setTasks((prev) => [created, ...prev]); setView('secretary-tasks'); }}
        onTemplateCloned={session.setSelectedTemplateDetail}
        onUploadFileSubmit={(file, note) => handleUploadVersion(file, note)}
        onWorkspaceRefreshed={handleWorkspaceUpdated}
        onLoadWorkspaceDelivery={ws.loadWorkspaceDelivery}
        onRejudgeNow={() => (ws.versionDetail ? handleRejudge(ws.versionDetail.id) : Promise.resolve())}
        onImportedVersion={async (versionId, versionNo) => {
          if (!ws.activeWorkspace) return;
          try {
            handleWorkspaceUpdated(await apiV2.getWorkspace(ws.activeWorkspace.id));
            ws.setSelectedVersionId(versionId);
            session.refreshTodos();
            notify(`已自独立 DOCX 辅助副本导入为 v${versionNo}，原版本保持不变`);
          } catch (err) { notify(err instanceof ApiError ? err.message : '刷新工作空间失败'); }
        }}
      />

      {toast && <div className="toast-region" aria-live="polite"><div className="toast">{toast}</div></div>}
    </div>
  );
}
