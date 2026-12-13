import { ArrowRight, CheckCircle2, RefreshCw } from 'lucide-react';
import type { RoleTodoItem, RoleTodosResponse, UserRole } from '../types/v2';

const ROLE_HEADER: Record<UserRole, { eyebrow: string; title: string; subtitle: string; empty: string }> = {
  student: {
    eyebrow: '学生待办首页',
    title: '今日待办事项',
    subtitle: '基于当前任务、版本分析、导师反馈与截止状态实时生成，点击即可直达对应作业面。',
    empty: '当前暂无紧急待办。可前往「任务与班级」查看适用任务或历史记录。',
  },
  mentor: {
    eyebrow: '导师待办首页',
    title: '指导与终评事项',
    subtitle: '按真实终评队列与学生复核申请实时汇总，无需翻找多个列表即可连续处理。',
    empty: '当前暂无待复核问题或待终评论文。可在「班级与学生进度」管理指导班级。',
  },
  secretary: {
    eyebrow: '教秘概览首页',
    title: '任务运行与待办概览',
    subtitle: '由认领、正式交付与导师终评记录实时计算，零人工二次汇总。',
    empty: '当前暂无进行中论文任务。点击右上角「新建论文任务」即可开始配置。',
  },
};

const PRIORITY_LABEL: Record<RoleTodoItem['priority'], { text: string; tone: 'warn' | 'auto' | 'ok' }> = {
  high: { text: '优先处理', tone: 'warn' },
  normal: { text: '进行中', tone: 'auto' },
  low: { text: '已完成回执', tone: 'ok' },
};

interface RoleTodoHomeViewProps {
  role: UserRole;
  todos: RoleTodosResponse | null;
  loading: boolean;
  busyTaskId: string | null;
  onRefresh: () => void;
  onAct: (item: RoleTodoItem) => void;
}

export function RoleTodoHomeView({
  role,
  todos,
  loading,
  busyTaskId,
  onRefresh,
  onAct,
}: RoleTodoHomeViewProps) {
  const header = ROLE_HEADER[role];
  const items = todos?.items ?? [];
  const summary = todos?.summary ?? {};

  const metrics: { label: string; value: number }[] =
    role === 'student'
      ? [
          { label: '待办事项', value: summary.total_todos ?? 0 },
          { label: '优先处理', value: summary.high_priority ?? 0 },
          { label: '个人论文空间', value: summary.workspace_count ?? 0 },
          { label: '待认领新任务', value: summary.unclaimed_tasks ?? 0 },
        ]
      : role === 'mentor'
        ? [
            { label: '待终评论文', value: summary.pending_reviews ?? 0 },
            { label: '评审中草稿', value: summary.draft_reviews ?? 0 },
            { label: '待复核问题', value: summary.awaiting_issues ?? 0 },
            { label: '活跃指导班级', value: summary.active_classes ?? 0 },
          ]
        : [
            { label: '进行中任务', value: summary.active_tasks ?? 0 },
            { label: '待分配归属', value: summary.unassigned_guidance ?? 0 },
            { label: '已正式交付', value: summary.total_submitted ?? 0 },
            { label: '已完成终评', value: summary.total_reviewed ?? 0 },
          ];

  return (
    <div className="board-page">
      <header className="doc-header">
        <div className="doc-eyebrow">
          <span>{header.eyebrow}</span>
          <span>·</span>
          <span className="mono">{items.length} 项实时事项</span>
        </div>
        <h1 className="doc-title">{header.title}</h1>
        <p className="page-subtitle">{header.subtitle}</p>
      </header>

      <div className="metric-grid" aria-label="实时业务概览">
        {metrics.map((m) => (
          <div key={m.label} className="metric-item">
            <span className="metric-label">{m.label}</span>
            <strong className="metric-value mono">{m.value}</strong>
          </div>
        ))}
      </div>

      <div className="section-head">
        <h2 className="section-title">下一步可办事项 ({items.length})</h2>
        <button type="button" className="btn-subtle" onClick={onRefresh} disabled={loading}>
          <RefreshCw size={13} strokeWidth={1.65} />
          <span>{loading ? '刷新中…' : '刷新事项'}</span>
        </button>
      </div>

      {items.length === 0 ? (
        <div className="empty-state">
          <CheckCircle2 size={18} strokeWidth={1.65} style={{ display: 'inline', verticalAlign: '-3px', marginRight: 6 }} />
          <span>{header.empty}</span>
        </div>
      ) : (
        <div className="action-list todo-list">
          {items.map((item) => {
            const p = PRIORITY_LABEL[item.priority];
            const isBusy = item.kind === 'claim_task' && item.task_id === busyTaskId;
            return (
              <article key={item.id} className="action-row todo-card">
                <div className="todo-card-main">
                  <div className="todo-card-top">
                    <span className="status-inline" data-tone={p.tone === 'auto' ? undefined : p.tone}>
                      <span className="status-dot" data-tone={p.tone} />
                      {p.text}
                    </span>
                    <span className="todo-context mono">{item.context}</span>
                  </div>
                  <h3 className="action-row-title">{item.title}</h3>
                  <p className="todo-why">{item.why}</p>
                  <div className="todo-hints">
                    <span>完成标准：{item.completion_hint}</span>
                    <span>·</span>
                    <span>下游联动：{item.outcome_hint}</span>
                  </div>
                </div>
                <div className="action-row-ops">
                  <button
                    type="button"
                    className="btn-subtle"
                    disabled={isBusy}
                    onClick={() => onAct(item)}
                  >
                    <span>{isBusy ? '处理中…' : item.action_label}</span>
                    <ArrowRight size={13} strokeWidth={1.65} />
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
