import {
  KeyRound,
  Menu,
  PanelLeftOpen,
  Plus,
  Upload,
} from 'lucide-react';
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
  'secretary-home': '任务概览',
  'student-tasks': '任务与班级',
  'mentor-classes': '学生与班级',
  'secretary-tasks': '论文任务管理',
  'secretary-dashboard': '提交进度看板',
  'secretary-specs': '规范配置库',
};

/** A paper reviewed or returned before those features were retired has been submitted all the same. */
const submitted = (workspace: WorkspaceSummary) => workspace.status !== 'in_progress';

interface AppTopbarProps {
  user: Account;
  view: ActiveView;
  sidebarCollapsed: boolean;
  activeWorkspace: WorkspaceSummary | null;
  versionDetail: VersionDetail | null;
  onOpenMobileDrawer: () => void;
  onExpandSidebar: () => void;
  onOpenJoin: () => void;
  onOpenUpload: () => void;
  /** Left out once the mentor has a class, because each mentor manages one. */
  onOpenCreateClass?: () => void;
  onOpenCreateTask: () => void;
  onOpenCloneSpec: () => void;
}

export function AppTopbar({
  user,
  view,
  sidebarCollapsed,
  activeWorkspace,
  versionDetail,
  onOpenMobileDrawer,
  onExpandSidebar,
  onOpenJoin,
  onOpenUpload,
  onOpenCreateClass,
  onOpenCreateTask,
  onOpenCloneSpec,
}: AppTopbarProps) {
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
        {view === 'workspace-reader' && activeWorkspace && (
          <span className="spine-segment">
            <span className="status-dot" data-tone={submitted(activeWorkspace) ? 'ok' : 'muted'} />
            <span>{submitted(activeWorkspace) ? '已提交' : '未提交'}</span>
          </span>
        )}
        {(view === 'student-home' || view === 'student-tasks') && (
          <button type="button" className="cta-primary" aria-label="加入班级" onClick={onOpenJoin}>
            <KeyRound size={13} strokeWidth={1.65} />
            <span className="cta-label-text">加入班级</span>
          </button>
        )}
        {view === 'workspace-reader' && user.role === 'student' && activeWorkspace && (
          <button type="button" className="cta-primary" aria-label="上传新版本" onClick={onOpenUpload}>
            <Upload size={13} strokeWidth={1.65} />
            <span className="cta-label-text">上传新版本</span>
          </button>
        )}
        {view === 'mentor-classes' && onOpenCreateClass && (
          <button type="button" className="cta-primary" aria-label="新建班级" onClick={onOpenCreateClass}>
            <Plus size={13} strokeWidth={1.65} />
            <span className="cta-label-text">新建班级</span>
          </button>
        )}
        {(view === 'secretary-home' || view === 'secretary-tasks') && (
          <button type="button" className="cta-primary" aria-label="新建论文任务" onClick={onOpenCreateTask}>
            <Plus size={13} strokeWidth={1.65} />
            <span className="cta-label-text">新建论文任务</span>
          </button>
        )}
        {view === 'secretary-specs' && (
          <button type="button" className="cta-primary" aria-label="克隆新规范" onClick={onOpenCloneSpec}>
            <Plus size={13} strokeWidth={1.65} />
            <span className="cta-label-text">克隆新规范</span>
          </button>
        )}
      </div>
    </header>
  );
}
