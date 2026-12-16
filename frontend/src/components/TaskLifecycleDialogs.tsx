import { useEffect, useState, type FormEvent } from 'react';
import { Archive, CalendarClock, ShieldAlert } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import { ModalDialog } from './ModalDialog';
import type { GraceGrant, PaperTask, TaskAuditLog, TaskDashboardRow } from '../types/v2';

const ACTION_LABEL: Record<TaskAuditLog['action'], string> = {
  extend_deadline: '调整截止时间',
  close: '关闭普通提交',
  complete: '标记已完成',
  archive: '归档任务',
  reopen: '重新开放任务',
  grant_grace: '授予逾期宽限',
  revoke_grace: '撤销宽限授权',
  spec_upgrade: '发布规范升版',
};

const GRANT_STATUS_LABEL: Record<GraceGrant['status'], string> = {
  active: '有效',
  consumed: '已用于逾期提交',
  expired: '已过期',
  revoked: '已撤销',
};

function toDateInput(iso: string | null): string {
  if (!iso) return '';
  return iso.slice(0, 10);
}

interface TaskManageDialogProps {
  open: boolean;
  task: PaperTask | null;
  onClose: () => void;
  onUpdated: (task: PaperTask) => void;
  onNotify: (msg: string) => void;
}

export function TaskManageDialog({
  open,
  task,
  onClose,
  onUpdated,
  onNotify,
}: TaskManageDialogProps) {
  const [submitDate, setSubmitDate] = useState('');
  const [reviewDate, setReviewDate] = useState('');
  const [status, setStatus] = useState<'published' | 'closed' | 'completed' | 'archived'>('published');
  const [reason, setReason] = useState('');
  const [logs, setLogs] = useState<TaskAuditLog[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !task) return;
    setSubmitDate(toDateInput(task.submit_deadline));
    setReviewDate(toDateInput(task.review_deadline));
    setStatus(task.status === 'draft' ? 'published' : task.status);
    setReason('');
    setError(null);
    apiV2
      .listTaskAuditLogs(task.id)
      .then(setLogs)
      .catch(() => setLogs([]));
  }, [open, task]);

  async function handleSave(e: FormEvent) {
    e.preventDefault();
    if (!task) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await apiV2.updateTaskLifecycle(task.id, {
        submit_deadline: submitDate ? new Date(`${submitDate}T23:59:59`).toISOString() : undefined,
        review_deadline: reviewDate ? new Date(`${reviewDate}T23:59:59`).toISOString() : undefined,
        status,
        reason: reason.trim() || undefined,
      });
      onUpdated(updated);
      const nextLogs = await apiV2.listTaskAuditLogs(task.id).catch(() => logs);
      setLogs(nextLogs);
      onNotify(status === 'archived' ? '任务已归档，历史数据与导出保持只读可查' : '任务期限与状态已更新并写入审计日志');
      if (status === 'archived') onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '更新任务失败');
    } finally {
      setSaving(false);
    }
  }

  const isArchived = task?.status === 'archived';

  return (
    <ModalDialog open={open} title={task ? `任务延期、归档与审计 · ${task.title}` : '任务管理'} onClose={onClose}>
      <div className="dialog-stack">
        {error && (
          <div className="inline-error" role="alert">
            {error}
          </div>
        )}

        {!isArchived ? (
          <form onSubmit={handleSave} className="dialog-stack">
            <div className="form-inline-pair">
              <div className="form-field">
                <label htmlFor="manage-submit-date">提交截止日期</label>
                <input
                  id="manage-submit-date"
                  type="date"
                  className="form-input"
                  value={submitDate}
                  onChange={(e) => setSubmitDate(e.target.value)}
                  required
                />
              </div>
              <div className="form-field">
                <label htmlFor="manage-review-date">评审截止日期</label>
                <input
                  id="manage-review-date"
                  type="date"
                  className="form-input"
                  value={reviewDate}
                  onChange={(e) => setReviewDate(e.target.value)}
                  required
                />
              </div>
            </div>

            <div className="form-field">
              <label htmlFor="manage-task-status">任务状态</label>
              <select
                id="manage-task-status"
                className="form-input"
                value={status}
                onChange={(e) => setStatus(e.target.value as 'published' | 'closed' | 'completed' | 'archived')}
              >
                <option value="published">已发布（允许正常提交）</option>
                <option value="closed">已截止（仅宽限学生可交）</option>
                <option value="completed">已完成</option>
                <option value="archived">归档（冻结全部写入，仅保留查询与导出）</option>
              </select>
            </div>

            <div className="form-field">
              <label htmlFor="manage-task-reason">操作说明（写入不可变审计日志）</label>
              <input
                id="manage-task-reason"
                className="form-input"
                placeholder="例如：因答辩安排顺延提交截止 3 天 / 学期结束归档"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </div>

            <div className="dialog-actions">
              <button type="button" className="btn-subtle" onClick={onClose}>
                关闭
              </button>
              <button type="submit" className="cta-primary" disabled={saving}>
                {status === 'archived' ? <Archive size={13} strokeWidth={1.65} /> : <CalendarClock size={13} strokeWidth={1.65} />}
                <span>{saving ? '保存中…' : status === 'archived' ? '确认归档任务' : '保存变更并留存审计'}</span>
              </button>
            </div>
          </form>
        ) : (
          <div className="info-banner">
            <span>该任务已归档，禁止新认领、上传、提交、升版与宽限授权；全部历史交付、评审与导出仍可只读查阅。</span>
          </div>
        )}

        <div className="section-head">
          <h3 className="section-title">不可变操作审计轨迹 ({logs.length})</h3>
        </div>
        {logs.length === 0 ? (
          <div className="empty-state">暂无延期、宽限、升版或归档审计记录。</div>
        ) : (
          <div className="audit-list">
            {logs.map((log) => (
              <div key={log.id} className="audit-item">
                <div className="audit-item-head">
                  <strong>{ACTION_LABEL[log.action] || log.action}</strong>
                  <span className="cell-sub mono">
                    {log.actor_name || '教秘'} · {new Date(log.created_at).toLocaleString('zh-CN')}
                  </span>
                </div>
                <div className="cell-sub">
                  {log.target_student_name ? `对象：${log.target_student_name} · ` : ''}
                  {log.reason || '—'}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </ModalDialog>
  );
}

interface GraceGrantDialogProps {
  open: boolean;
  taskId: string | null;
  targetRow: TaskDashboardRow | null;
  onClose: () => void;
  onChanged: () => void;
  onNotify: (msg: string) => void;
}

export function GraceGrantDialog({
  open,
  taskId,
  targetRow,
  onClose,
  onChanged,
  onNotify,
}: GraceGrantDialogProps) {
  const defaultExpiry = new Date(Date.now() + 48 * 3600 * 1000).toISOString().slice(0, 16);
  const [expiresAt, setExpiresAt] = useState(defaultExpiry);
  const [reason, setReason] = useState('');
  const [grants, setGrants] = useState<GraceGrant[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !taskId) return;
    setExpiresAt(new Date(Date.now() + 48 * 3600 * 1000).toISOString().slice(0, 16));
    setReason('');
    setError(null);
    apiV2
      .listGraceGrants(taskId)
      .then(setGrants)
      .catch(() => setGrants([]));
  }, [open, taskId, targetRow]);

  async function handleGrant(e: FormEvent) {
    e.preventDefault();
    if (!taskId || !targetRow) return;
    setSubmitting(true);
    setError(null);
    try {
      await apiV2.createGraceGrant(taskId, {
        student_id: targetRow.student_id,
        expires_at: new Date(expiresAt).toISOString(),
        reason: reason.trim(),
      });
      setReason('');
      setGrants(await apiV2.listGraceGrants(taskId));
      onChanged();
      onNotify(`已向 ${targetRow.student_name} 授予逾期宽限权限`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '授予宽限失败');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRevoke(grantId: string) {
    if (!taskId) return;
    try {
      await apiV2.revokeGraceGrant(taskId, grantId);
      setGrants(await apiV2.listGraceGrants(taskId));
      onChanged();
      onNotify('已撤销未使用的宽限授权');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '撤销失败');
    }
  }

  return (
    <ModalDialog
      open={open}
      title={targetRow ? `按人授予逾期宽限 · ${targetRow.student_name}` : '逾期宽限授权记录'}
      onClose={onClose}
    >
      <div className="dialog-stack">
        <div className="info-banner">
          <span>
            宽限权限仅对目标学生生效；宽限期内的正式交付将强制标记「逾期」，并永久保留授权人、时间与原因审计记录。
          </span>
        </div>

        {error && (
          <div className="inline-error" role="alert">
            {error}
          </div>
        )}

        {targetRow && (
          <form onSubmit={handleGrant} className="dialog-stack">
            <div className="prop-sheet">
              <div className="prop-row">
                <span className="prop-key">目标学生</span>
                <span className="prop-val">
                  {targetRow.student_name}
                  {targetRow.student_no ? <span className="mono">（{targetRow.student_no}）</span> : null}
                </span>
              </div>
              <div className="prop-row">
                <span className="prop-key">所属班级</span>
                <span className="prop-val">{targetRow.class_name || '未分班'}</span>
              </div>
            </div>

            <div className="form-field">
              <label htmlFor="grace-expires-input">宽限截止时间（本地时间）</label>
              <input
                id="grace-expires-input"
                type="datetime-local"
                className="form-input mono"
                value={expiresAt}
                onChange={(e) => setExpiresAt(e.target.value)}
                required
              />
            </div>

            <div className="form-field">
              <label htmlFor="grace-reason-input">宽限授权原因（必填，写入审计）</label>
              <textarea
                id="grace-reason-input"
                className="form-input"
                rows={2}
                placeholder="例如：因病住院提交医院证明，批准宽限 48 小时"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                required
              />
            </div>

            <div className="dialog-actions">
              <button type="button" className="btn-subtle" onClick={onClose}>
                取消
              </button>
              <button type="submit" className="cta-primary" disabled={submitting}>
                <ShieldAlert size={13} strokeWidth={1.65} />
                <span>{submitting ? '授权中…' : '确认授予宽限权限'}</span>
              </button>
            </div>
          </form>
        )}

        <div className="section-head">
          <h3 className="section-title">本任务宽限授权记录 ({grants.length})</h3>
        </div>
        {grants.length === 0 ? (
          <div className="empty-state">本任务暂无宽限授权记录。</div>
        ) : (
          <div className="audit-list">
            {grants.map((g) => (
              <div key={g.id} className="audit-item">
                <div className="audit-item-head">
                  <span>
                    <strong>{g.student_name}</strong>
                    <span className="cell-sub mono"> · {GRANT_STATUS_LABEL[g.status]}</span>
                  </span>
                  {g.status === 'active' && (
                    <button type="button" className="btn-subtle" onClick={() => handleRevoke(g.id)}>
                      撤销宽限
                    </button>
                  )}
                </div>
                <div className="cell-sub">
                  原因：{g.reason} · 宽限至 {new Date(g.expires_at).toLocaleString('zh-CN')} · 授权人：
                  {g.granted_by_name || '教秘'}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </ModalDialog>
  );
}
