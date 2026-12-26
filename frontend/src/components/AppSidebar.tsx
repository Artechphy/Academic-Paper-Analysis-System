import {
  BarChart3,
  ClipboardList,
  FileCheck2,
  FileText,
  Home,
  SlidersHorizontal,
  Users,
} from 'lucide-react';
import type {
  Account,
  ClassGroup,
  PaperTask,
  RoleTodosResponse,
  SpecTemplate,
  WorkspaceSummary,
} from '../types/v2';

import { shownTodos } from './RoleTodoHomeView';

export type ActiveView =
  | 'student-home'
  | 'student-tasks'
  | 'workspace-reader'
  | 'mentor-format-check'
  | 'mentor-classes'
  | 'secretary-home'
  | 'secretary-tasks'
  | 'secretary-dashboard'
  | 'secretary-specs';

interface AppSidebarProps {
  user: Account;
  view: ActiveView;
  todos: RoleTodosResponse | null;
  tasks: PaperTask[];
  classes: ClassGroup[];
  templates: SpecTemplate[];
  workspaces: WorkspaceSummary[];
  activeWorkspaceId: string | null;
  activeWorkspace: WorkspaceSummary | null;
  selectedVersionId: string | null;
  onSelectView: (view: ActiveView) => void;
  onRefreshTodos: () => void;
  onOpenWorkspace: (workspaceId: string) => void;
  onSelectVersion: (versionId: string) => void;
  onCloseDrawer: () => void;
}

export function AppSidebar({
  user,
  view,
  todos,
  tasks,
  classes,
  templates,
  workspaces,
  activeWorkspaceId,
  activeWorkspace,
  selectedVersionId,
  onSelectView,
  onRefreshTodos,
  onOpenWorkspace,
  onSelectVersion,
  onCloseDrawer,
}: AppSidebarProps) {
  const todoCount = shownTodos(todos).length;

  function navTo(target: ActiveView, refresh = false) {
    onSelectView(target);
    if (refresh) onRefreshTodos();
    onCloseDrawer();
  }

  return (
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
                onClick={() => navTo('student-home', true)}
              >
                <Home size={15} strokeWidth={1.65} />
                <span className="nav-item-text">今日待办</span>
                <span className="nav-item-meta mono">{todoCount}</span>
              </button>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'student-tasks' ? 'page' : undefined}
                onClick={() => navTo('student-tasks')}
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
                aria-current={view === 'mentor-format-check' ? 'page' : undefined}
                onClick={() => navTo('mentor-format-check')}
              >
                <FileCheck2 size={15} strokeWidth={1.65} />
                <span className="nav-item-text">格式检测</span>
              </button>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'mentor-classes' ? 'page' : undefined}
                onClick={() => navTo('mentor-classes')}
              >
                <Users size={15} strokeWidth={1.65} />
                <span className="nav-item-text">学生与班级</span>
                <span className="nav-item-meta mono">{classes.length}</span>
              </button>
            </>
          )}
          {user.role === 'secretary' && (
            <>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'secretary-home' ? 'page' : undefined}
                onClick={() => navTo('secretary-home', true)}
              >
                <Home size={15} strokeWidth={1.65} />
                <span className="nav-item-text">任务概览</span>
                <span className="nav-item-meta mono">{todoCount}</span>
              </button>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'secretary-tasks' ? 'page' : undefined}
                onClick={() => navTo('secretary-tasks')}
              >
                <ClipboardList size={15} strokeWidth={1.65} />
                <span className="nav-item-text">论文任务管理</span>
                <span className="nav-item-meta mono">{tasks.length}</span>
              </button>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'secretary-dashboard' ? 'page' : undefined}
                onClick={() => navTo('secretary-dashboard')}
              >
                <BarChart3 size={15} strokeWidth={1.65} />
                <span className="nav-item-text">提交进度看板</span>
              </button>
              <button
                type="button"
                className="nav-item"
                aria-current={view === 'secretary-specs' ? 'page' : undefined}
                onClick={() => navTo('secretary-specs')}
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
                onClick={() => onOpenWorkspace(ws.id)}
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
                v.analysis_status === 'failed' ? 'danger' : v.analysis_status === 'completed' ? 'ok' : 'muted';
              return (
                <div key={v.id} className="version-nav-row">
                  <button
                    type="button"
                    className="nav-item"
                    data-active={selectedVersionId === v.id ? 'true' : undefined}
                    onClick={() => {
                      onSelectVersion(v.id);
                      onCloseDrawer();
                    }}
                  >
                    <span className="status-dot" data-tone={tone} />
                    <span className="nav-item-text mono">
                      v{v.version_no} · {v.file_name}
                    </span>
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
