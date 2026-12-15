import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { AlertTriangle, CheckCircle2, Lock, Shuffle, ShieldAlert } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import { ModalDialog } from './ModalDialog';
import type {
  DrawPreviewResponse,
  PaperTask,
  ReviewDrawAuditLog,
  ReviewRoundItem,
  ReviewRoundMode,
  ReviewRoundsResponse,
  TaskConsensusResponse,
} from '../types/v2';

const MODE_LABEL: Record<ReviewRoundMode, string> = {
  mentor_default: '默认导师终评',
  single_blind: '单盲交叉评审',
  double_blind: '双盲多评委评审',
  arbitration: '仲裁轮',
};

const ROUND_STATUS_LABEL: Record<ReviewRoundItem['status'], string> = {
  draft: '草稿（待抽签锁定）',
  locked: '已锁定派发',
  completed: '已完成',
};

const AUDIT_ACTION_LABEL: Record<ReviewDrawAuditLog['action'], string> = {
  create_round: '创建评审轮次',
  preview_draw: '抽签预览',
  lock_draw: '锁定并派发',
  recuse: '评委申请回避',
  reassign: '教秘改派评委',
};

interface BlindRoundsDialogProps {
  task: PaperTask | null;
  initialMode?: ReviewRoundMode;
  initialTargetSubmissionIds?: string[];
  onChanged?: () => void;
  onClose: () => void;
  onNotify: (msg: string) => void;
}

export function BlindRoundsDialog({
  task,
  initialMode = 'double_blind',
  initialTargetSubmissionIds = [],
  onChanged,
  onClose,
  onNotify,
}: BlindRoundsDialogProps) {
  const [data, setData] = useState<ReviewRoundsResponse | null>(null);
  const [consensus, setConsensus] = useState<TaskConsensusResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Create round form
  const [mode, setMode] = useState<ReviewRoundMode>(initialMode);
  const [reviewersPerPaper, setReviewersPerPaper] = useState('1');
  const [maxScoreSpread, setMaxScoreSpread] = useState('');
  const [drawSeed, setDrawSeed] = useState('');
  const [selectedPool, setSelectedPool] = useState<string[]>([]);
  const [targetSubmissionIds, setTargetSubmissionIds] = useState<string[]>(initialTargetSubmissionIds);

  // Active preview & audit logs
  const [preview, setPreview] = useState<DrawPreviewResponse | null>(null);
  const [auditRoundId, setAuditRoundId] = useState<string | null>(null);
  const [auditLogs, setAuditLogs] = useState<ReviewDrawAuditLog[]>([]);

  // Reassign state
  const [reassignTargetId, setReassignTargetId] = useState<string | null>(null);
  const [reassignReviewerId, setReassignReviewerId] = useState('');
  const [reassignReason, setReassignReason] = useState('');

  const loadRounds = useCallback(async () => {
    if (!task) return;
    setLoading(true);
    setError(null);
    try {
      const [roundsRes, consensusRes] = await Promise.all([
        apiV2.listReviewRounds(task.id),
        apiV2.getTaskReviewConsensus(task.id),
      ]);
      setData(roundsRes);
      setConsensus(consensusRes);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '加载盲审轮次失败');
    } finally {
      setLoading(false);
    }
  }, [task]);

  useEffect(() => {
    if (!task) return;
    setPreview(null);
    setAuditRoundId(null);
    setAuditLogs([]);
    setReassignTargetId(null);
    setSelectedPool([]);
    setDrawSeed('');
    setMaxScoreSpread('');
    setMode(initialMode);
    setReviewersPerPaper(initialMode === 'arbitration' ? '1' : '2');
    setTargetSubmissionIds(initialTargetSubmissionIds);
    void loadRounds();
  }, [task, initialMode, initialTargetSubmissionIds, loadRounds]);

  async function handleCreateRound(e: FormEvent) {
    e.preventDefault();
    if (!task || busy) return;
    setBusy(true);
    setError(null);
    try {
      const spreadVal = maxScoreSpread.trim() ? Number(maxScoreSpread) : null;
      const consensusPolicy: Record<string, unknown> = { mode: 'unanimous' };
      if (mode !== 'mentor_default' && mode !== 'arbitration' && spreadVal !== null && Number.isFinite(spreadVal)) {
        consensusPolicy.max_score_spread = spreadVal;
      }
      const created = await apiV2.createReviewRound(task.id, {
        mode,
        reviewers_per_paper: mode === 'mentor_default' ? 1 : Number(reviewersPerPaper) || 1,
        reviewer_pool_ids: selectedPool,
        target_submission_ids: mode === 'arbitration' ? targetSubmissionIds : [],
        draw_seed: drawSeed.trim() || null,
        consensus_policy: consensusPolicy,
      });
      setDrawSeed('');
      setPreview(null);
      onNotify(`已创建第 ${created.round_no} 轮（${MODE_LABEL[created.mode]}）`);
      await loadRounds();
      onChanged?.();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '创建盲审轮次失败');
    } finally {
      setBusy(false);
    }
  }

  async function handlePreview(roundId: string) {
    if (!task || busy) return;
    setBusy(true);
    setError(null);
    try {
      const res = await apiV2.previewReviewDraw(task.id, roundId);
      setPreview(res);
      onNotify(res.solvable ? '抽签预览完成，满足全部硬回避约束' : '抽签存在硬回避冲突，请先调整候选评委池');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '抽签预览失败');
    } finally {
      setBusy(false);
    }
  }

  async function handleLock(roundId: string) {
    if (!task || busy) return;
    setBusy(true);
    setError(null);
    try {
      const locked = await apiV2.lockReviewDraw(task.id, roundId);
      setPreview(null);
      onNotify(`第 ${locked.round_no} 轮已锁定并派发 ${locked.counts.total} 份盲审指派`);
      await loadRounds();
      onChanged?.();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '锁定抽签失败');
    } finally {
      setBusy(false);
    }
  }

  async function handleLoadAudits(roundId: string) {
    if (!task) return;
    setAuditRoundId(roundId);
    try {
      setAuditLogs(await apiV2.listRoundAuditLogs(task.id, roundId));
    } catch (err) {
      onNotify(err instanceof ApiError ? err.message : '加载审计日志失败');
    }
  }

  async function handleReassign(e: FormEvent) {
    e.preventDefault();
    if (!reassignTargetId || !reassignReviewerId || !reassignReason.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      await apiV2.reassignBlindReviewer(reassignTargetId, reassignReviewerId, reassignReason.trim());
      setReassignTargetId(null);
      setReassignReviewerId('');
      setReassignReason('');
      onNotify('已完成盲审评委改派并写入不可变审计日志');
      await loadRounds();
      if (auditRoundId) await handleLoadAudits(auditRoundId);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '改派失败');
    } finally {
      setBusy(false);
    }
  }

  const reviewers = data?.available_reviewers ?? [];
  const rounds = data?.rounds ?? [];
  const disputedItems = (consensus?.items ?? []).filter(
    (item) => item.consensus_status === 'disputed' && !item.arbitration_triggered,
  );

  return (
    <ModalDialog
      open={Boolean(task)}
      title={task ? `多轮盲审与抽签配置 · ${task.title}` : '多轮盲审与抽签配置'}
      onClose={onClose}
    >
      <div className="submit-preview-body" data-blind-rounds-dialog="true">
        {loading && <div className="empty-state">正在加载评审轮次与候选评委池…</div>}
        {error && (
          <div className="error-banner" role="alert">
            <AlertTriangle size={15} strokeWidth={1.65} />
            <span>{error}</span>
          </div>
        )}

        <form className="review-section" onSubmit={handleCreateRound}>
          <div className="section-title">新建评审轮次</div>
          <div className="form-field">
            <label className="form-label" htmlFor="blind-round-mode">
              评审模式
            </label>
            <select
              id="blind-round-mode"
              className="form-input"
              value={mode}
              onChange={(e) => {
                const nextMode = e.target.value as ReviewRoundMode;
                setMode(nextMode);
                if (nextMode === 'arbitration') {
                  setReviewersPerPaper('1');
                }
              }}
            >
              <option value="double_blind">双盲多评委评审（隐藏双方身份与 PDF 元数据）</option>
              <option value="single_blind">单盲交叉评审（对学生隐藏评委身份）</option>
              <option value="arbitration">分歧仲裁轮（仅纳入分歧论文，硬回避前置评委与导师）</option>
              <option value="mentor_default">默认导师终评</option>
            </select>
          </div>

          {mode !== 'mentor_default' && (
            <div className="form-field">
              <label className="form-label" htmlFor="blind-reviewers-per-paper">
                {mode === 'arbitration' ? '每篇分歧论文分配仲裁评委数（1–3）' : '每篇分配评委数（1–5）'}
              </label>
              <input
                id="blind-reviewers-per-paper"
                type="number"
                min={1}
                max={mode === 'arbitration' ? 3 : 5}
                className="form-input"
                value={reviewersPerPaper}
                onChange={(e) => setReviewersPerPaper(e.target.value)}
              />
            </div>
          )}

          {(mode === 'double_blind' || mode === 'single_blind') && Number(reviewersPerPaper) >= 2 && (
            <div className="form-field">
              <label className="form-label" htmlFor="blind-max-spread">
                加权分差触发仲裁阈值（可选，0–100，如填 15 表示分差超过 15 分即转分歧待仲裁）
              </label>
              <input
                id="blind-max-spread"
                type="number"
                min={1}
                max={100}
                step="0.5"
                className="form-input mono"
                placeholder="留空则仅在结论不一致时触发仲裁"
                value={maxScoreSpread}
                onChange={(e) => setMaxScoreSpread(e.target.value)}
              />
            </div>
          )}

          {mode === 'arbitration' && (
            <div className="form-field" role="group" aria-label="分歧待仲裁论文列表">
              <div className="form-label">
                当前待仲裁分歧论文（{disputedItems.length} 篇；不单独勾选时默认全部纳入）
              </div>
              {disputedItems.length === 0 ? (
                <div className="info-banner" role="status">
                  <AlertTriangle size={14} strokeWidth={1.65} />
                  <span>当前任务暂无尚未发起仲裁的分歧提交。</span>
                </div>
              ) : (
                <div className="checkbox-list">
                  {disputedItems.map((item) => (
                    <label key={item.submission_id} className="checkbox-item">
                      <input
                        type="checkbox"
                        checked={targetSubmissionIds.includes(item.submission_id)}
                        onChange={(e) =>
                          setTargetSubmissionIds((prev) =>
                            e.target.checked
                              ? [...prev, item.submission_id]
                              : prev.filter((id) => id !== item.submission_id),
                          )
                        }
                      />
                      <span>
                        {item.student_name}（第 #{item.submission_sequence} 次交付）· {item.dispute_reason || '评委分歧'}
                      </span>
                    </label>
                  ))}
                </div>
              )}
            </div>
          )}

          <div className="form-field">
            <label className="form-label" htmlFor="blind-draw-seed">
              确定性抽签种子（可选，留空自动生成）
            </label>
            <input
              id="blind-draw-seed"
              className="form-input mono"
              placeholder="如：2026-fall-r1"
              value={drawSeed}
              onChange={(e) => setDrawSeed(e.target.value)}
            />
          </div>

          {mode !== 'mentor_default' && reviewers.length > 0 && (
            <div className="form-field" role="group" aria-label="候选评委池">
              <div className="form-label">候选评委池（不勾选默认使用全部活跃导师）</div>
              <div className="checkbox-list">
                {reviewers.map((m) => (
                  <label key={m.id} className="checkbox-item">
                    <input
                      type="checkbox"
                      checked={selectedPool.includes(m.id)}
                      onChange={(e) =>
                        setSelectedPool((prev) =>
                          e.target.checked ? [...prev, m.id] : prev.filter((id) => id !== m.id),
                        )
                      }
                    />
                    <span>
                      {m.display_name}（<span className="mono">{m.username}</span>）
                    </span>
                  </label>
                ))}
              </div>
            </div>
          )}

          <div className="dialog-actions">
            <button type="submit" className="cta-primary" disabled={busy}>
              <Shuffle size={13} strokeWidth={1.65} />
              <span>创建评审轮次</span>
            </button>
          </div>
        </form>

        {rounds.length > 0 && (
          <div className="review-section">
            <div className="section-title">已配置轮次（{rounds.length}）</div>
            {rounds.map((r) => (
              <div key={r.id} className="action-row" data-round-row={r.round_no}>
                <div>
                  <div className="cell-primary">
                    第 {r.round_no} 轮 · {MODE_LABEL[r.mode]} · 每篇 {r.reviewers_per_paper} 人
                  </div>
                  <div className="prop-val mono">
                    状态：{ROUND_STATUS_LABEL[r.status]} · 种子：{r.draw_seed} · 指派 {r.counts.total}（已提交 {r.counts.submitted} / 回避 {r.counts.recused}）
                  </div>
                </div>
                <div className="action-row-ops">
                  {r.status === 'draft' && (
                    <>
                      <button
                        type="button"
                        className="btn-subtle"
                        disabled={busy}
                        onClick={() => handlePreview(r.id)}
                      >
                        抽签预览
                      </button>
                      <button
                        type="button"
                        className="cta-primary"
                        disabled={busy}
                        onClick={() => handleLock(r.id)}
                      >
                        <Lock size={12} strokeWidth={1.65} />
                        <span>锁定并派发</span>
                      </button>
                    </>
                  )}
                  <button type="button" className="btn-subtle" onClick={() => handleLoadAudits(r.id)}>
                    审计记录
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {preview && (
          <div className="review-section" data-draw-preview="true">
            <div className="section-title">
              抽签预览结果 · 种子 <span className="mono">{preview.draw_seed}</span>
            </div>
            {preview.solvable ? (
              <div className="info-banner" role="status">
                <CheckCircle2 size={14} strokeWidth={1.65} />
                <span>
                  共 {preview.total_submissions} 篇正式提交、生成 {preview.assignments.length} 条指派，全部满足 4 项硬回避约束。
                </span>
              </div>
            ) : (
              <div className="error-banner" role="alert">
                <ShieldAlert size={14} strokeWidth={1.65} />
                <span>
                  存在 {preview.conflicts.length} 篇提交满足硬回避的候选评委不足，锁定将被拒绝。
                </span>
              </div>
            )}
            {preview.workload.length > 0 && (
              <div className="prop-sheet">
                {preview.workload.map((w) => (
                  <div key={w.reviewer_id} className="prop-row">
                    <span className="prop-key">{w.reviewer_name}</span>
                    <span className="prop-val mono">
                      本轮 {w.round_assigned} 篇 · 历史 {w.historical_assigned} 篇
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {rounds.some((r) => r.assignments.length > 0) && (
          <div className="review-section">
            <div className="section-title">已派发盲审指派</div>
            <div className="notion-table-wrap">
              <table className="notion-table">
                <thead>
                  <tr>
                    <th>匿名代号</th>
                    <th>评审专家</th>
                    <th>状态</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {rounds.flatMap((r) =>
                    r.assignments.map((a) => (
                      <tr key={a.id}>
                        <td className="mono cell-primary">{a.blind_code}</td>
                        <td>{a.reviewer_name}</td>
                        <td>
                          {a.status === 'submitted'
                            ? '已提交'
                            : a.status === 'recused'
                              ? `已回避（${a.recused_reason || '利益冲突'}）`
                              : a.status === 'in_progress'
                                ? '草稿中'
                                : '待评审'}
                        </td>
                        <td>
                          {a.status !== 'submitted' && (
                            <button
                              type="button"
                              className="btn-subtle"
                              onClick={() => {
                                setReassignTargetId(a.id);
                                setReassignReviewerId('');
                                setReassignReason('');
                              }}
                            >
                              改派
                            </button>
                          )}
                        </td>
                      </tr>
                    )),
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {reassignTargetId && (
          <form className="review-section" onSubmit={handleReassign}>
            <div className="section-title">改派盲审评委（强制硬回避校验）</div>
            <div className="form-field">
              <label className="form-label" htmlFor="reassign-reviewer-select">
                新评委
              </label>
              <select
                id="reassign-reviewer-select"
                className="form-input"
                value={reassignReviewerId}
                onChange={(e) => setReassignReviewerId(e.target.value)}
                required
              >
                <option value="">请选择新评审专家</option>
                {reviewers.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.display_name}（{m.username}）
                  </option>
                ))}
              </select>
            </div>
            <div className="form-field">
              <label className="form-label" htmlFor="reassign-reason-input">
                改派理由（写入不可变审计日志）
              </label>
              <input
                id="reassign-reason-input"
                className="form-input"
                value={reassignReason}
                onChange={(e) => setReassignReason(e.target.value)}
                required
              />
            </div>
            <div className="dialog-actions">
              <button type="button" className="btn-subtle" onClick={() => setReassignTargetId(null)}>
                取消
              </button>
              <button type="submit" className="cta-primary" disabled={busy}>
                确认改派
              </button>
            </div>
          </form>
        )}

        {auditRoundId && (
          <div className="review-section">
            <div className="section-title">不可变抽签审计轨迹（{auditLogs.length}）</div>
            {auditLogs.length === 0 ? (
              <div className="empty-state">暂无审计记录。</div>
            ) : (
              <div className="prop-sheet">
                {auditLogs.map((log) => (
                  <div key={log.id} className="prop-row">
                    <span className="prop-key">{AUDIT_ACTION_LABEL[log.action] || log.action}</span>
                    <span className="prop-val">
                      {log.actor_name} · <span className="mono">{new Date(log.created_at).toLocaleString()}</span>
                      {log.reason ? ` · ${log.reason}` : ''}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="dialog-actions">
          <button type="button" className="btn-subtle" onClick={onClose}>
            关闭
          </button>
        </div>
      </div>
    </ModalDialog>
  );
}
