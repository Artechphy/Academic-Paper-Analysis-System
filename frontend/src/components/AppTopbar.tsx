import {
  ClipboardCheck,
  KeyRound,
  Menu,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  Upload,
} from 'lucide-react';
import { AnnotatedExportPopover } from './AnnotatedExportPopover';
import { WorkspacePackageButton } from './PackageButton';
import type { ActiveView } from './AppSidebar';
import type { Account, VersionDetail, WorkspaceSummary } from '../types/v2';

const ROLE_LABEL: Record<Account['role'], string> = {
  student: '学生',
  mentor: '导师',
  secretary: '教秘',
};

const VIEW_TITLES: Record<Exclude<ActiveView, 'workspace-reader'>, string> = {
  'student-home': '今日待办',
  'mentor-format-check': '格式检测',
  'mentor-home': '今日待办',
  'secretary-home': '任务概览',
  'student-tasks': '任务与班级',
  'mentor-classes': '班级与学生进度',
  'mentor-review-queue': '连续终评队列',
  'secretary-tasks': '论文任务管理',
  'secretary-dashboard': '实时汇总看板',
  'secretary-specs': '规范配置库',
};

const REVIEW_STATE: Record<WorkspaceSummary['status'], { label: string; tone: string }> = {
  in_progress: { label: '未提交', tone: 'muted' },
  submitted: { label: '待评审', tone: 'accent' },
  revision_requested: { label: '退回修改', tone: 'warn' },
  reviewed: { label: '已完成', tone: 'ok' },
};

interface AppTopbarProps {
  user: Account;
  view: ActiveView;
  sidebarCollapsed: boolean;
  inspectorCollapsed: boolean;
  hasInspector: boolean;
  activeWorkspace: WorkspaceSummary | null;
  versionDetail: VersionDetail | null;
  openIssueCount: number;
  pendingReviewsCount: number;
  annotatedPageMode: 'issues_only' | 'full';
  downloadingAnnotatedVersionId: string | null;
  onOpenMobileDrawer: () => void;
  onExpandSidebar: () => void;
  onToggleInspector: () => void;
  onChangeAnnotatedPageMode: (mode: 'issues_only' | 'full') => void;
  onDownloadAnnotatedPdf: (target: {
    id: string;
    version_no: number;
    file_name: string;
  }) => void;
  onOpenJoin: () => void;
  onOpenUpload: () => void;
  onOpenCreateClass: () => void;
  onOpenCreateTask: () => void;
  onOpenCloneSpec: () => void;
  onOpenReviewQueue: () => void;
  onNotify: (msg: string) => void;
}

export function AppTopbar({
  user,
  view,
  sidebarCollapsed,
  inspectorCollapsed,
  hasInspector,
  activeWorkspace,
  versionDetail,
  openIssueCount,
  pendingReviewsCount,
  annotatedPageMode,
  downloadingAnnotatedVersionId,
  onOpenMobileDrawer,
  onExpandSidebar,
  onToggleInspector,
  onChangeAnnotatedPageMode,
  onDownloadAnnotatedPdf,
  onOpenJoin,
  onOpenUpload,
  onOpenCreateClass,
  onOpenCreateTask,
  onOpenCloneSpec,
  onOpenReviewQueue,
  onNotify,
}: AppTopbarProps) {
  const reviewState = REVIEW_STATE[activeWorkspace?.status ?? 'in_progress'];
  return (
    <header className="ws-topbar">
      <div className="topbar-left">
        <button
          type="button"
          className="icon-btn mobile-menu-btn"
          aria-label="打开导航抽屉"
          onClick={onOpenMobileDrawer}
        >
          <Menu size={16} strokeWidth={1.65} />
        </button>
        {sidebarCollapsed && (
          <button
            type="button"
            className="icon-btn desktop-sidebar-toggle"
            aria-label="展开侧栏"
            onClick={onExpandSidebar}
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
              : VIEW_TITLES[view as Exclude<ActiveView, 'workspace-reader'>]}
          </span>
        </div>
        {view === 'workspace-reader' && versionDetail && (
          <>
            <span className="topbar-sep" />
            <span className="version-pill mono">v{versionDetail.version_no}</span>
          </>
        )}
      </div>

      <div className="topbar-right">
        {view === 'workspace-reader' && versionDetail && (
          <>
            <div className="dual-spine" aria-label="论文状态概要">
              <span className="spine-segment">
                <span className="status-dot" data-tone="manual" />
                <span>意见 {openIssueCount} 未关闭</span>
              </span>
              <span className="spine-segment">
                <span className="status-dot" data-tone={reviewState.tone} />
                <span>终评 {reviewState.label}</span>
              </span>
            </div>
            {activeWorkspace && (
              <WorkspacePackageButton
                key={versionDetail.id}
                role={user.role}
                workspaceId={activeWorkspace.id}
                version={versionDetail}
                onNotify={onNotify}
              />
            )}
            <AnnotatedExportPopover
              versionDetail={versionDetail}
              annotatedPageMode={annotatedPageMode}
              onChangeAnnotatedPageMode={onChangeAnnotatedPageMode}
              downloadingVersionId={downloadingAnnotatedVersionId}
              onDownload={onDownloadAnnotatedPdf}
            />
          </>
        )}
        {(view === 'student-home' || view === 'student-tasks') && (
          <button type="button" className="cta-primary" onClick={onOpenJoin}>
            <KeyRound size={13} strokeWidth={1.65} />
            <span className="cta-label-text">加入班级</span>
          </button>
        )}
        {view === 'workspace-reader' && user.role === 'student' && activeWorkspace && (
          <button type="button" className="cta-primary" onClick={onOpenUpload}>
            <Upload size={13} strokeWidth={1.65} />
            <span className="cta-label-text">上传新版本</span>
          </button>
        )}
        {view === 'mentor-home' &&
          (pendingReviewsCount > 0 ? (
            <button type="button" className="cta-primary" onClick={onOpenReviewQueue}>
              <ClipboardCheck size={13} strokeWidth={1.65} />
              <span className="cta-label-text">进入终评队列</span>
            </button>
          ) : (
            <button type="button" className="cta-primary" onClick={onOpenCreateClass}>
              <Plus size={13} strokeWidth={1.65} />
              <span className="cta-label-text">新建班级</span>
            </button>
          ))}
        {view === 'mentor-classes' && (
          <button type="button" className="cta-primary" onClick={onOpenCreateClass}>
            <Plus size={13} strokeWidth={1.65} />
            <span className="cta-label-text">新建班级</span>
          </button>
        )}
        {(view === 'secretary-home' || view === 'secretary-tasks') && (
          <button type="button" className="cta-primary" onClick={onOpenCreateTask}>
            <Plus size={13} strokeWidth={1.65} />
            <span className="cta-label-text">新建论文任务</span>
          </button>
        )}
        {view === 'secretary-specs' && (
          <button type="button" className="cta-primary" onClick={onOpenCloneSpec}>
            <Plus size={13} strokeWidth={1.65} />
            <span className="cta-label-text">克隆新规范</span>
          </button>
        )}
        {hasInspector && (
          <button
            type="button"
            className="icon-btn"
            aria-label={inspectorCollapsed ? '展开右侧检查器' : '收起右侧检查器'}
            onClick={onToggleInspector}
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
  );
}
