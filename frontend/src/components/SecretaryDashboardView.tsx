import { useCallback, useEffect, useState } from 'react';
import { CalendarClock, Download, RefreshCw, Scale, ShieldAlert, Shuffle, Sparkles } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import { GraceGrantDialog } from './TaskLifecycleDialogs';
import type {
  ConsensusStatus,
  DashboardStageFilter,
  PaperTask,
  ReviewRoundMode,
  TaskDashboardResponse,
  TaskDashboardRow,
} from '../types/v2';

const SUBMISSION_LABEL: Record<string, string> = {
  unclaimed: '未认领',
  not_submitted: '已认领未提交',
  submitted: '已正式提交',
};

const REVIEW_STATUS_LABEL: Record<string, string> = {
  not_ready: '未进入终评',
  pending: '待终评',
  draft: '评审中(草稿)',
  disputed: '分歧待仲裁',
  reviewed: '已终评',
};

const CONSENSUS_LABEL: Record<ConsensusStatus, { text: string; tone: 'ok' | 'warn' | 'danger' | 'muted' }> = {
  not_applicable: { text: '单评委直评', tone: 'muted' },
  pending: { text: '多评委评审中', tone: 'muted' },
  agreed: { text: '已达共识', tone: 'ok' },
  disputed: { text: '分歧待仲裁', tone: 'danger' },
  arbitrated: { text: '仲裁已定稿', tone: 'ok' },
};

const VERDICT_LABEL: Record<string, { text: string; tone: 'ok' | 'warn' | 'danger' }> = {
  approved: { text: '通过', tone: 'ok' },
  revision_requested: { text: '退回修改', tone: 'warn' },
  rejected: { text: '不通过', tone: 'danger' },
};

function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

interface SecretaryDashboardViewProps {
  tasks: PaperTask[];
  selectedTaskId: string | null;
  refreshSignal?: number;
  onSelectTask: (taskId: string) => void;
  onOpenSpecUpgrade: (task: PaperTask) => void;
  onOpenTaskManage: (task: PaperTask) => void;
  onOpenBlindRounds?: (task: PaperTask, opts?: { mode?: ReviewRoundMode; targetSubmissionIds?: string[] }) => void;
  onNotify: (msg: string) => void;
}

export function SecretaryDashboardView({
  tasks,
  selectedTaskId,
  refreshSignal = 0,
  onSelectTask,
  onOpenSpecUpgrade,
  onOpenTaskManage,
  onOpenBlindRounds,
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
  }, [loadDashboard, refreshSignal]);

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
          <span>教秘实时汇总</span>
          <span>·</span>
          <span>单一事实源自动计算</span>
        </div>
        <h1 className="doc-title">任务进度与终评汇总看板</h1>
        <p className="page-subtitle">
          数据由学生认领、正式交付与导师终评记录实时计算，零人工二次填报；导出 CSV/Excel 与页面口径一致。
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
                  {onOpenBlindRounds && (
                    <button
                      type="button"
                      className="btn-subtle"
                      onClick={() =>
                        onOpenBlindRounds(activeTask, {
                          mode: (data?.summary.multi_round?.disputed_count ?? 0) > 0 ? 'arbitration' : 'double_blind',
                        })
                      }
                    >
                      {(data?.summary.multi_round?.disputed_count ?? 0) > 0 ? (
                        <Scale size={13} strokeWidth={1.65} />
                      ) : (
                        <Shuffle size={13} strokeWidth={1.65} />
                      )}
                      <span>
                        {(data?.summary.multi_round?.disputed_count ?? 0) > 0
                          ? `发起仲裁 (${data?.summary.multi_round?.disputed_count})`
                          : '盲审/仲裁轮次'}
                      </span>
                    </button>
                  )}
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
                  <span className="metric-label">应参与 / 已认领</span>
                  <strong className="metric-value mono">
                    {data.summary.claimed_count} / {data.summary.total_students}
                  </strong>
                  <span className="metric-sub mono">未认领 {data.summary.unclaimed_count}</span>
                </div>
                <div className="metric-item">
                  <span className="metric-label">正式提交 / 未交</span>
                  <strong className="metric-value mono">
                    {data.summary.submitted_count} / {data.summary.not_submitted_count}
                  </strong>
                  <span className="metric-sub mono">逾期 {data.summary.overdue_count}</span>
                </div>
                <div className="metric-item">
                  <span className="metric-label">自动检测合规（辅助）</span>
                  <strong className="metric-value mono">
                    通过 {data.summary.compliance.pass} · 待修 {data.summary.compliance.fail}
                  </strong>
                  <span className="metric-sub mono">未交 {data.summary.compliance.unsubmitted}</span>
                </div>
                <div className="metric-item">
                  <span className="metric-label">导师终评进度</span>
                  <strong className="metric-value mono">
                    已终评 {data.summary.review_progress.reviewed}
                  </strong>
                  <span className="metric-sub mono">
                    待评 {data.summary.review_progress.pending} · 评审中 {data.summary.review_progress.draft}
                    {(data.summary.review_progress.disputed ?? 0) > 0
                      ? ` · 待仲裁 ${data.summary.review_progress.disputed}`
                      : ''}
                  </span>
                </div>
                <div className="metric-item">
                  <span className="metric-label">终评结论分布</span>
                  <strong className="metric-value mono">
                    通过 {data.summary.verdicts.approved}
                  </strong>
                  <span className="metric-sub mono">
                    退回 {data.summary.verdicts.revision_requested} · 不通过 {data.summary.verdicts.rejected}
                  </span>
                </div>
                {(data.summary.multi_round?.total_rounds ?? 0) > 0 && (
                  <div className="metric-item" data-multiround-metric="true">
                    <span className="metric-label">多轮盲审与仲裁</span>
                    <strong className="metric-value mono">
                      待仲裁 {data.summary.multi_round?.disputed_count ?? 0}
                    </strong>
                    <span className="metric-sub mono">
                      共识 {data.summary.multi_round?.agreed_count ?? 0} · 已仲裁{' '}
                      {data.summary.multi_round?.arbitrated_count ?? 0} · 轮次 {data.summary.multi_round?.total_rounds ?? 0}
                    </span>
                  </div>
                )}
              </div>

              {data.summary.mentor_progress.length > 0 && (
                <div className="mentor-progress-strip">
                  {data.summary.mentor_progress.map((m) => (
                    <div key={m.reviewer_id} className="mentor-progress-chip mono">
                      <span>{m.reviewer_name}</span>
                      <span>
                        已评 {m.reviewed}/{m.submitted}（评审中 {m.draft}）
                      </span>
                    </div>
                  ))}
                </div>
              )}

              <div className="dashboard-filters">
                <select
                  aria-label="按阶段筛选"
                  className="form-input"
                  value={stage}
                  onChange={(e) => setStage(e.target.value as DashboardStageFilter)}
                >
                  <option value="all">全部状态</option>
                  <option value="unclaimed">未认领</option>
                  <option value="not_submitted">未正式提交</option>
                  <option value="submitted">已正式提交</option>
                  <option value="pending_review">待终评</option>
                  <option value="draft_review">评审中(草稿)</option>
                  <option value="disputed">分歧待仲裁</option>
                  <option value="arbitrated">仲裁已定稿</option>
                  <option value="reviewed">已终评</option>
                  <option value="approved">终评通过</option>
                  <option value="revision_requested">退回修改</option>
                  <option value="rejected">终评不通过</option>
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
                <div className="notion-table-wrap" tabIndex={0} role="region" aria-label="任务进度与多轮终评汇总表">
                  <table className="notion-table">
                    <thead>
                      <tr>
                        <th>学生</th>
                        <th>班级 / 导师</th>
                        <th>交付状态</th>
                        <th>自动检测（辅助）</th>
                        <th>终评 / 聚合进度</th>
                        <th>终评结论</th>
                        <th>异常 / 仲裁干预</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.rows.map((row) => {
                        const verdictInfo = row.review_verdict ? VERDICT_LABEL[row.review_verdict] : null;
                        return (
                          <tr key={row.student_id}>
                            <td data-label="学生" className="cell-primary">
                              <div>{row.student_name}</div>
                              {row.student_no && <div className="cell-sub mono">{row.student_no}</div>}
                            </td>
                            <td data-label="班级 / 导师">
                              <div>{row.class_name || '未分班'}</div>
                              <div className="cell-sub">
                                {row.reviewer_name || row.mentor_name || '未分配'}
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
                            <td data-label="自动检测（辅助）" className="mono">
                              {row.auto_verdict ? (
                                <span
                                  className="status-inline"
                                  data-tone={row.auto_verdict === 'pass' ? 'ok' : 'warn'}
                                >
                                  {row.auto_verdict === 'pass'
                                    ? '通过'
                                    : `${row.error_count ?? 0} 错误`}
                                </span>
                              ) : (
                                '—'
                              )}
                            </td>
                            <td data-label="终评 / 聚合进度">
                              <span
                                className="status-inline"
                                data-tone={
                                  row.review_status === 'reviewed'
                                    ? 'ok'
                                    : row.review_status === 'disputed'
                                      ? 'danger'
                                      : row.review_status === 'draft'
                                        ? 'warn'
                                        : 'muted'
                                }
                              >
                                {REVIEW_STATUS_LABEL[row.review_status] ?? row.review_status}
                              </span>
                              {row.consensus_status && row.consensus_status !== 'not_applicable' && (
                                <div className="cell-sub mono">
                                  第 {row.round_no ?? 1} 轮 · {row.submitted_review_count ?? 0}/
                                  {row.effective_reviewer_count ?? 0} ·{' '}
                                  {CONSENSUS_LABEL[row.consensus_status]?.text ?? row.consensus_status}
                                  {row.arbitration_triggered && row.arbitration_round_no
                                    ? `（仲裁第${row.arbitration_round_no}轮）`
                                    : ''}
                                </div>
                              )}
                              {row.dispute_reason && (
                                <div className="cell-sub">{row.dispute_reason}</div>
                              )}
                              {row.reviewer_summary && (
                                <div className="cell-sub">{row.reviewer_summary}</div>
                              )}
                            </td>
                            <td data-label="终评结论">
                              {verdictInfo ? (
                                <div>
                                  <span className="status-inline" data-tone={verdictInfo.tone}>
                                    {verdictInfo.text}
                                  </span>
                                  {row.weighted_score !== null && (
                                    <span className="cell-sub mono"> · {row.weighted_score} 分</span>
                                  )}
                                </div>
                              ) : (
                                '—'
                              )}
                            </td>
                            <td data-label="异常 / 仲裁干预">
                              <div className="action-row-ops">
                                {activeTask &&
                                  onOpenBlindRounds &&
                                  row.consensus_status === 'disputed' &&
                                  !row.arbitration_triggered &&
                                  row.submission_id && (
                                    <button
                                      type="button"
                                      className="cta-primary"
                                      onClick={() =>
                                        onOpenBlindRounds(activeTask, {
                                          mode: 'arbitration',
                                          targetSubmissionIds: [row.submission_id as string],
                                        })
                                      }
                                    >
                                      发起仲裁
                                    </button>
                                  )}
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
                                  ((activeTask.status !== 'published' && activeTask.status !== 'closed') ||
                                    row.workspace_status === 'reviewed')) &&
                                  !(row.consensus_status === 'disputed' && !row.arbitration_triggered) &&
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
