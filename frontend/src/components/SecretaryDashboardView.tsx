import { useCallback, useEffect, useState } from 'react';
import { CalendarClock, Download, RefreshCw, ShieldAlert, Sparkles } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import { triggerBlobDownload } from './FormatCheck';
import { GraceGrantDialog } from './TaskLifecycleDialogs';
import type {
  DashboardStageFilter,
  PaperTask,
  TaskDashboardResponse,
  TaskDashboardRow,
} from '../types/v2';

const SUBMISSION_LABEL: Record<string, string> = {
  unclaimed: '未认领',
  not_submitted: '已认领未提交',
  submitted: '已提交',
};

interface SecretaryDashboardViewProps {
  tasks: PaperTask[];
  selectedTaskId: string | null;
  onSelectTask: (taskId: string) => void;
  onOpenSpecUpgrade: (task: PaperTask) => void;
  onOpenTaskManage: (task: PaperTask) => void;
  onNotify: (msg: string) => void;
}

export function SecretaryDashboardView({
  tasks,
  selectedTaskId,
  onSelectTask,
  onOpenSpecUpgrade,
  onOpenTaskManage,
  onNotify,
}: SecretaryDashboardViewProps) {
  const activeTaskId = selectedTaskId || tasks.find((t) => t.status === 'published')?.id || tasks[0]?.id || null;
  const activeTask = tasks.find((t) => t.id === activeTaskId) ?? null;
  const [classId, setClassId] = useState('');
  const [mentorId, setMentorId] = useState('');
  const [stage, setStage] = useState<DashboardStageFilter>('all');
  const [search, setSearch] = useState('');
  const [data, setData] = useState<TaskDashboardResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState<'csv' | 'xlsx' | null>(null);
  const [graceOpen, setGraceOpen] = useState(false);
  const [graceTarget, setGraceTarget] = useState<TaskDashboardRow | null>(null);

  const loadDashboard = useCallback(async () => {
    if (!activeTaskId) {
      setData(null);
      return;
    }
    setLoading(true);
    try {
      const res = await apiV2.getTaskDashboard(activeTaskId, {
        class_id: classId || undefined,
        mentor_id: mentorId || undefined,
        stage,
        q: search || undefined,
      });
      setData(res);
    } catch (err) {
      onNotify(err instanceof ApiError ? err.message : '加载实时汇总看板失败');
    } finally {
      setLoading(false);
    }
  }, [activeTaskId, classId, mentorId, stage, search, onNotify]);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  async function handleExport(format: 'csv' | 'xlsx') {
    if (!activeTaskId || !data) return;
    setExporting(format);
    try {
      const blob = await apiV2.exportTaskDashboard(activeTaskId, format, {
        class_id: classId || undefined,
        mentor_id: mentorId || undefined,
        stage,
        q: search || undefined,
      });
      triggerBlobDownload(blob, `${data.task.title}-汇总.${format}`);
      onNotify(`已导出 ${format.toUpperCase()} 汇总文件`);
    } catch (err) {
      onNotify(err instanceof ApiError ? err.message : '导出失败');
    } finally {
      setExporting(null);
    }
  }

  return (
    <div className="board-page">
      <header className="doc-header">
        <div className="doc-eyebrow">
          <span>教秘管理台</span>
        </div>
        <h1 className="doc-title">提交进度看板</h1>
        <p className="page-subtitle">
          按学生的认领和提交记录实时计算，导出的 CSV 和 Excel 与页面一致。
        </p>
      </header>

      {tasks.length === 0 ? (
        <div className="empty-state">尚未创建论文任务。</div>
      ) : (
        <>
          <div className="dashboard-toolbar">
            <select
              aria-label="选择论文任务"
              className="form-input"
              value={activeTaskId ?? ''}
              onChange={(e) => {
                setClassId('');
                setMentorId('');
                setStage('all');
                onSelectTask(e.target.value);
              }}
            >
              {tasks.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.title}（{t.status === 'published' ? '已发布' : t.status}）
                </option>
              ))}
            </select>
            <div className="dashboard-toolbar-actions">
              <button type="button" className="btn-subtle" onClick={loadDashboard} disabled={loading}>
                <RefreshCw size={13} strokeWidth={1.65} />
                <span>刷新</span>
              </button>
              {activeTask && activeTask.status === 'published' && (
                <button type="button" className="btn-subtle" onClick={() => onOpenSpecUpgrade(activeTask)}>
                  <Sparkles size={13} strokeWidth={1.65} />
                  <span>规范升版</span>
                </button>
              )}
              {activeTask && activeTask.status !== 'draft' && (
                <>
                  <button type="button" className="btn-subtle" onClick={() => onOpenTaskManage(activeTask)}>
                    <CalendarClock size={13} strokeWidth={1.65} />
                    <span>延期/审计</span>
                  </button>
                  <button
                    type="button"
                    className="btn-subtle"
                    onClick={() => {
                      setGraceTarget(null);
                      setGraceOpen(true);
                    }}
                  >
                    <ShieldAlert size={13} strokeWidth={1.65} />
                    <span>宽限记录</span>
                  </button>
                </>
              )}
              <button
                type="button"
                className="btn-subtle"
                disabled={exporting !== null || !data}
                onClick={() => handleExport('xlsx')}
              >
                <Download size={13} strokeWidth={1.65} />
                <span>{exporting === 'xlsx' ? '导出中…' : '导出 Excel'}</span>
              </button>
              <button
                type="button"
                className="cta-primary"
                disabled={exporting !== null || !data}
                onClick={() => handleExport('csv')}
              >
                <Download size={13} strokeWidth={1.65} />
                <span>{exporting === 'csv' ? '导出中…' : '导出 CSV'}</span>
              </button>
            </div>
          </div>

          {data && (
            <>
              <div className="metric-grid" aria-label="实时统计指标">
                <div className="metric-item">
                  <span className="metric-label">已认领 / 应参与</span>
                  <strong className="metric-value mono">
                    {data.summary.claimed_count} / {data.summary.total_students}
                  </strong>
                  <span className="metric-sub mono">未认领 {data.summary.unclaimed_count}</span>
                </div>
                <div className="metric-item">
                  <span className="metric-label">已提交 / 未提交</span>
                  <strong className="metric-value mono">
                    {data.summary.submitted_count} / {data.summary.not_submitted_count}
                  </strong>
                  <span className="metric-sub mono">逾期 {data.summary.overdue_count}</span>
                </div>
              </div>

              <div className="dashboard-filters">
                <select
                  aria-label="按阶段筛选"
                  className="form-input"
                  value={stage}
                  onChange={(e) => setStage(e.target.value as DashboardStageFilter)}
                >
                  <option value="all">全部状态</option>
                  <option value="unclaimed">未认领</option>
                  <option value="not_submitted">未提交</option>
                  <option value="submitted">已提交</option>
                </select>

                <select
                  aria-label="按班级筛选"
                  className="form-input"
                  value={classId}
                  onChange={(e) => setClassId(e.target.value)}
                >
                  <option value="">全部班级</option>
                  {data.filters.classes.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>

                <select
                  aria-label="按导师筛选"
                  className="form-input"
                  value={mentorId}
                  onChange={(e) => setMentorId(e.target.value)}
                >
                  <option value="">全部导师</option>
                  {data.filters.mentors.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
                </select>

                <input
                  type="search"
                  aria-label="搜索学生或导师"
                  className="form-input"
                  placeholder="搜索姓名 / 学号 / 班级"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>

              {data.rows.length === 0 ? (
                <div className="empty-state">当前筛选条件下无记录。</div>
              ) : (
                <div className="notion-table-wrap" tabIndex={0} role="region" aria-label="学生提交进度">
                  <table className="notion-table">
                    <thead>
                      <tr>
                        <th>学生</th>
                        <th>班级 / 导师</th>
                        <th>交付状态</th>
                        <th>提交时间</th>
                        <th>规范</th>
                        <th>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.rows.map((row) => {
                        return (
                          <tr key={row.student_id}>
                            <td data-label="学生" className="cell-primary">
                              <div>
                                {row.student_name}
                                {row.student_no && <div className="cell-sub mono">{row.student_no}</div>}
                              </div>
                            </td>
                            <td data-label="班级 / 导师">
                              <div>
                                {row.class_name || '未分班'}
                                <div className="cell-sub">{row.mentor_name || '未分配'}</div>
                              </div>
                            </td>
                            <td data-label="交付状态">
                              <span
                                className="status-inline"
                                data-tone={row.submission_status === 'submitted' ? 'ok' : 'muted'}
                              >
                                {SUBMISSION_LABEL[row.submission_status]}
                                {row.submission_sequence ? ` #${row.submission_sequence}` : ''}
                              </span>
                              {row.is_overdue && (
                                <div className="cell-sub">
                                  <span className="status-inline" data-tone="warn">逾期提交</span>
                                </div>
                              )}
                              {row.active_grace_grant && (
                                <div className="cell-sub mono">
                                  宽限至 {new Date(row.active_grace_grant.expires_at).toLocaleDateString('zh-CN')}
                                </div>
                              )}
                            </td>
                            <td data-label="提交时间" className="mono">
                              {row.submitted_at ? new Date(row.submitted_at).toLocaleString('zh-CN') : '—'}
                            </td>
                            <td data-label="规范" className="mono">
                              {row.spec_version ? `v${row.spec_version}` : '—'}
                            </td>
                            <td data-label="操作">
                              <div className="action-row-ops">
                                {activeTask &&
                                  (activeTask.status === 'published' || activeTask.status === 'closed') &&
                                  row.workspace_status !== 'reviewed' && (
                                    <button
                                      type="button"
                                      className="btn-subtle"
                                      onClick={() => {
                                        setGraceTarget(row);
                                        setGraceOpen(true);
                                      }}
                                    >
                                      授宽限
                                    </button>
                                  )}
                                {(!activeTask ||
                                  (activeTask.status !== 'published' && activeTask.status !== 'closed') ||
                                  row.workspace_status === 'reviewed') &&
                                  '—'}
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </>
      )}

      <GraceGrantDialog
        open={graceOpen}
        taskId={activeTaskId}
        targetRow={graceTarget}
        onClose={() => setGraceOpen(false)}
        onChanged={loadDashboard}
        onNotify={onNotify}
      />
    </div>
  );
}
