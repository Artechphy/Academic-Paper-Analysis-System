import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowRight, CheckCircle2, Download, Save, ShieldCheck, ShieldOff } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import { AiDeclaration, AiMark, FixedNotice } from './Declarations';
import { PackageButton } from './PackageButton';
import type { BlindReviewItem, BlindReviewQueueResponse, FinalVerdict } from '../types/v2';

const BLIND_STORAGE_KEY = 'paper_platform_v2_blind_assignment_id';

const VERDICT_OPTIONS: { value: FinalVerdict; label: string; desc: string }[] = [
  { value: 'approved', label: '通过', desc: '达到盲审终评标准' },
  { value: 'revision_requested', label: '退回修改', desc: '建议修改后重审' },
  { value: 'rejected', label: '不通过', desc: '未达到终评要求' },
];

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

interface BlindReviewQueuePanelProps {
  onNotify: (msg: string) => void;
  onPendingCountChange?: (pending: number) => void;
}

export function BlindReviewQueuePanel({ onNotify, onPendingCountChange }: BlindReviewQueuePanelProps) {
  const [statusFilter, setStatusFilter] = useState<'all' | 'pending' | 'reviewed'>('all');
  const [queue, setQueue] = useState<BlindReviewQueueResponse | null>(null);
  const [loadingQueue, setLoadingQueue] = useState(true);
  const [activeId, setActiveId] = useState<string | null>(() => sessionStorage.getItem(BLIND_STORAGE_KEY));
  const [detail, setDetail] = useState<BlindReviewItem | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const [verdict, setVerdict] = useState<FinalVerdict>('approved');
  const [scores, setScores] = useState<Record<string, string>>({});
  const [comment, setComment] = useState('');
  const [aiAssisted, setAiAssisted] = useState<boolean | null>(null);
  const [draftSavedAt, setDraftSavedAt] = useState<string | null>(null);
  const [savingDraft, setSavingDraft] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [dirty, setDirty] = useState(false);

  const [recuseOpen, setRecuseOpen] = useState(false);
  const [recuseReason, setRecuseReason] = useState('');

  const hydratedId = useRef<string | null>(null);

  const loadQueue = useCallback(
    async (preferredId?: string | null) => {
      setLoadingQueue(true);
      try {
        const res = await apiV2.listBlindReviewQueue({ status: statusFilter });
        setQueue(res);
        onPendingCountChange?.(res.counts.pending);
        setActiveId((prev) => {
          const candidate = preferredId !== undefined ? preferredId : prev;
          if (candidate && res.items.some((i) => i.assignment_id === candidate)) {
            return candidate;
          }
          return res.items[0]?.assignment_id ?? null;
        });
      } catch (err) {
        onNotify(err instanceof ApiError ? err.message : '加载盲审队列失败');
      } finally {
        setLoadingQueue(false);
      }
    },
    [statusFilter, onNotify, onPendingCountChange],
  );

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  useEffect(() => {
    if (activeId) {
      sessionStorage.setItem(BLIND_STORAGE_KEY, activeId);
    } else {
      sessionStorage.removeItem(BLIND_STORAGE_KEY);
    }
  }, [activeId]);

  useEffect(() => {
    if (!activeId) {
      setDetail(null);
      hydratedId.current = null;
      return;
    }
    let live = true;
    setLoadingDetail(true);
    setRecuseOpen(false);
    setRecuseReason('');
    hydratedId.current = null;
    apiV2
      .getBlindReviewDetail(activeId)
      .then((item) => {
        if (!live) return;
        setDetail(item);
        setVerdict(item.review?.verdict ?? 'approved');
        const nextScores: Record<string, string> = {};
        for (const dim of item.rubric_config) {
          const val = item.review?.scores?.[dim.id];
          nextScores[dim.id] = val !== undefined && val !== null ? String(val) : '';
        }
        setScores(nextScores);
        setComment(item.review?.comment ?? '');
        setAiAssisted(null);
        setDraftSavedAt(item.review?.updated_at ?? null);
        setDirty(false);
        hydratedId.current = item.assignment_id;
      })
      .catch((err) => {
        if (live) onNotify(err instanceof ApiError ? err.message : '加载盲审详情失败');
      })
      .finally(() => {
        if (live) setLoadingDetail(false);
      });
    return () => {
      live = false;
    };
  }, [activeId, onNotify]);

  const isReadOnly = detail?.review_state === 'submitted';

  const weightedPreview = useMemo(() => {
    if (!detail) return null;
    let total = 0;
    for (const dim of detail.rubric_config) {
      const raw = scores[dim.id];
      if (raw === undefined || raw === '') return null;
      const num = Number(raw);
      if (!Number.isFinite(num) || num < 0 || num > 100) return null;
      total += (num * dim.weight) / 100;
    }
    return total.toFixed(2);
  }, [detail, scores]);

  const persistDraft = useCallback(
    async (silent = true) => {
      if (!detail || isReadOnly || hydratedId.current !== detail.assignment_id) return;
      const numericScores: Record<string, number | null> = {};
      for (const dim of detail.rubric_config) {
        const raw = scores[dim.id];
        if (raw === undefined || raw === '') {
          numericScores[dim.id] = null;
        } else {
          const num = Number(raw);
          if (!Number.isFinite(num) || num < 0 || num > 100) return;
          numericScores[dim.id] = num;
        }
      }
      setSavingDraft(true);
      try {
        const saved = await apiV2.saveBlindReviewDraft(detail.assignment_id, {
          verdict,
          scores: numericScores,
          comment,
          excerpts: [],
        });
        setDraftSavedAt(saved.review?.updated_at ?? new Date().toISOString());
        setDirty(false);
        setQueue((prev) =>
          prev
            ? {
                ...prev,
                items: prev.items.map((item) =>
                  item.assignment_id === saved.assignment_id ? saved : item,
                ),
              }
            : prev,
        );
        if (!silent) onNotify('盲审草稿已暂存，刷新页面可恢复');
      } catch (err) {
        if (!silent) onNotify(err instanceof ApiError ? err.message : '暂存盲审草稿失败');
      } finally {
        setSavingDraft(false);
      }
    },
    [detail, isReadOnly, scores, verdict, comment, onNotify],
  );

  useEffect(() => {
    if (!dirty || !detail || isReadOnly) return;
    const timer = window.setTimeout(() => {
      void persistDraft(true);
    }, 650);
    return () => window.clearTimeout(timer);
  }, [dirty, detail, isReadOnly, persistDraft]);

  async function handleSubmit(goNext: boolean) {
    if (!detail || isReadOnly || submitting) return;
    const finalScores: Record<string, number> = {};
    for (const dim of detail.rubric_config) {
      const raw = scores[dim.id];
      const num = Number(raw);
      if (raw === undefined || raw === '' || !Number.isFinite(num) || num < 0 || num > 100) {
        onNotify(`请为「${dim.label}」填写 0–100 分值`);
        return;
      }
      finalScores[dim.id] = num;
    }
    if (!comment.trim()) {
      onNotify('请填写盲审终评意见');
      return;
    }
    if (aiAssisted === null) {
      onNotify('请声明这份评语是否使用了 AI');
      return;
    }
    setSubmitting(true);
    try {
      const res = await apiV2.submitBlindReview(detail.assignment_id, {
        verdict,
        scores: finalScores,
        comment: comment.trim(),
        ai_assisted: aiAssisted,
        excerpts: [],
      });
      setDirty(false);
      onNotify(`已提交 ${detail.blind_code} 盲审终评`);
      const nextTarget = goNext && res.next_pending_assignment_id ? res.next_pending_assignment_id : detail.assignment_id;
      await loadQueue(nextTarget);
      if (nextTarget === detail.assignment_id) {
        setDetail(res.assignment);
      }
    } catch (err) {
      onNotify(err instanceof ApiError ? err.message : '提交盲审终评失败');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRecuse() {
    if (!detail || !recuseReason.trim()) return;
    try {
      await apiV2.recuseAssignment(detail.assignment_id, recuseReason.trim());
      setRecuseOpen(false);
      setRecuseReason('');
      onNotify(`已提交 ${detail.blind_code} 回避申请`);
      await loadQueue(null);
    } catch (err) {
      onNotify(err instanceof ApiError ? err.message : '提交回避申请失败');
    }
  }

  const counts = queue?.counts ?? { total: 0, pending: 0, draft: 0, reviewed: 0 };
  const items = queue?.items ?? [];

  return (
    <div className="review-queue-layout" data-blind-queue="true">
      <aside className="review-queue-rail" aria-label="盲审指派列表">
        <div className="issue-buttons">
          {(
            [
              ['all', `全部 (${counts.total})`],
              ['pending', `待盲审 (${counts.pending})`],
              ['reviewed', `已提交 (${counts.reviewed})`],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              className="btn-subtle"
              aria-pressed={statusFilter === key}
              onClick={() => setStatusFilter(key)}
            >
              {label}
            </button>
          ))}
        </div>

        {loadingQueue ? (
          <div className="empty-state">正在加载盲审指派…</div>
        ) : items.length === 0 ? (
          <div className="empty-state">当前暂无已锁定的盲审指派论文。</div>
        ) : (
          <div className="review-queue-list">
            {items.map((item) => {
              const active = item.assignment_id === activeId;
              const tone =
                item.review_state === 'submitted'
                  ? 'ok'
                  : item.review_state === 'draft'
                    ? 'warn'
                    : 'auto';
              const stateLabel =
                item.review_state === 'submitted'
                  ? '已提交'
                  : item.review_state === 'draft'
                    ? '草稿'
                    : '待盲审';
              return (
                <button
                  key={item.assignment_id}
                  type="button"
                  className="queue-item-btn"
                  data-active={active ? 'true' : undefined}
                  data-blind-card={item.blind_code}
                  onClick={() => setActiveId(item.assignment_id)}
                >
                  <div className="queue-item-head">
                    <span className="queue-item-student mono">{item.blind_code}</span>
                    <span className="status-inline" data-tone={tone}>
                      <span className="status-dot" data-tone={tone} />
                      {stateLabel}
                    </span>
                  </div>
                  <div className="queue-item-sub">
                    <span>{item.task_title}</span>
                    <span className="mono">第 {item.round_no} 轮 · .{item.file_ext}</span>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </aside>

      <section className="review-stage" aria-label="双盲评审详情" data-blind-detail="true">
        {loadingDetail ? (
          <div className="empty-state">正在加载匿名交付快照…</div>
        ) : !detail ? (
          <div className="empty-state">从左侧选择一篇匿名盲审论文开始评审。</div>
        ) : (
          <>
            <div className="review-section">
              <div className="review-paper-head">
                <div>
                  <h2 className="section-title mono">
                    匿名论文 {detail.blind_code}（第 {detail.round_no} 轮 ·{' '}
                    {detail.mode === 'double_blind' ? '双盲模式' : '盲审模式'}）
                  </h2>
                  <div className="action-row-meta">
                    <span>{detail.task_title}</span>
                    <span>规范 {detail.spec_name || '已冻结快照'}（v{detail.spec_version || '1.0'}）</span>
                  </div>
                </div>
                <div className="action-row-ops">
                  <PackageButton
                    key={detail.assignment_id}
                    label="下载审稿包"
                    title="脱敏原件、评审标准、约束说明和评委指引，供本地 Agent 使用"
                    load={() => apiV2.downloadBlindPackage(detail.assignment_id)}
                    onNotify={onNotify}
                  />
                  <button
                    type="button"
                    className="btn-subtle"
                    onClick={async () => {
                      try {
                        const blob = await apiV2.downloadBlindOriginal(detail.assignment_id);
                        triggerBlobDownload(blob, `${detail.blind_code}.pdf`);
                      } catch (err) {
                        onNotify(err instanceof ApiError ? err.message : '脱敏原件下载失败');
                      }
                    }}
                  >
                    <Download size={13} strokeWidth={1.65} />
                    <span>下载脱敏原件 ({detail.blind_code}.pdf)</span>
                  </button>
                  {!isReadOnly && (
                    <button
                      type="button"
                      className="btn-subtle"
                      onClick={() => setRecuseOpen((v) => !v)}
                    >
                      <ShieldOff size={13} strokeWidth={1.65} />
                      <span>申请回避</span>
                    </button>
                  )}
                </div>
              </div>

              <div className="info-banner" role="status">
                <ShieldCheck size={14} strokeWidth={1.65} />
                <span>
                  双盲保护已生效：已隐藏学生姓名、学号、班级、原导师与原始文件名，原件 PDF 已剥离文档作者与 XMP 元数据，仅展示评审所需信息。
                </span>
              </div>

              {recuseOpen && !isReadOnly && (
                <div className="form-field">
                  <label className="form-label" htmlFor="blind-recuse-reason">
                    回避理由（如疑似存在利益冲突）
                  </label>
                  <input
                    id="blind-recuse-reason"
                    className="form-input"
                    value={recuseReason}
                    onChange={(e) => setRecuseReason(e.target.value)}
                    placeholder="请说明回避原因"
                  />
                  <div className="issue-buttons">
                    <button type="button" className="btn-subtle" onClick={() => setRecuseOpen(false)}>
                      取消
                    </button>
                    <button
                      type="button"
                      className="cta-primary"
                      disabled={!recuseReason.trim()}
                      onClick={handleRecuse}
                    >
                      确认提交回避
                    </button>
                  </div>
                </div>
              )}

              <div className="prop-sheet">
                <div className="prop-row">
                  <span className="prop-key">交付原件</span>
                  <span className="prop-val mono">
                    {detail.blind_code}.{detail.file_ext} · {(detail.file_size / 1024).toFixed(1)} KB
                  </span>
                </div>
              </div>
            </div>

            <div className="review-section">
              <div className="section-title">盲审评分表与结论</div>
              <div className="rubric-grid">
                {detail.rubric_config.map((dim) => (
                  <label key={dim.id} className="rubric-row">
                    <span>
                      {dim.label}（权重 {dim.weight}%）
                    </span>
                    <input
                      type="number"
                      min={0}
                      max={100}
                      step="0.5"
                      className="form-input mono"
                      aria-label={`盲审评分-${dim.label}`}
                      disabled={isReadOnly}
                      value={scores[dim.id] ?? ''}
                      onChange={(e) => {
                        setScores((prev) => ({ ...prev, [dim.id]: e.target.value }));
                        setDirty(true);
                      }}
                    />
                  </label>
                ))}
              </div>
              <div className="prop-val mono">
                加权总分：{weightedPreview !== null ? `${weightedPreview} 分` : '待填完四维分值'}
                {draftSavedAt && !isReadOnly ? ` · 草稿已暂存 ${new Date(draftSavedAt).toLocaleTimeString()}` : ''}
              </div>

              <div className="verdict-grid" role="radiogroup" aria-label="盲审结论">
                {VERDICT_OPTIONS.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    className="verdict-option"
                    aria-pressed={verdict === opt.value}
                    disabled={isReadOnly}
                    onClick={() => {
                      setVerdict(opt.value);
                      setDirty(true);
                    }}
                  >
                    <span className="cell-primary">{opt.label}</span>
                    <span>{opt.desc}</span>
                  </button>
                ))}
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="blind-review-comment">
                  盲审评语与修改建议
                </label>
                <textarea
                  id="blind-review-comment"
                  className="form-input"
                  rows={5}
                  disabled={isReadOnly}
                  placeholder="请客观评价论文选题、方法、实验与规范表现…"
                  value={comment}
                  onChange={(e) => {
                    setComment(e.target.value);
                    setDirty(true);
                  }}
                />
              </div>

              {!isReadOnly && (
                <>
                  <AiDeclaration
                    name="blind-review-ai"
                    question="这份评语是否使用了 AI？"
                    value={aiAssisted}
                    onChange={setAiAssisted}
                  />
                  <FixedNotice />
                </>
              )}

              {isReadOnly ? (
                <div className="info-banner" role="status">
                  <CheckCircle2 size={14} strokeWidth={1.65} />
                  <span>
                    本盲审终评已固化提交（{detail.review?.weighted_score ?? '-'} 分），不可修改。
                  </span>
                  <AiMark show={detail.review?.ai_assisted} />
                </div>
              ) : (
                <div className="dialog-actions">
                  <button
                    type="button"
                    className="btn-subtle"
                    disabled={savingDraft || submitting}
                    onClick={() => void persistDraft(false)}
                  >
                    <Save size={13} strokeWidth={1.65} />
                    <span>{savingDraft ? '暂存中…' : '立即暂存草稿'}</span>
                  </button>
                  <button
                    type="button"
                    className="cta-primary"
                    disabled={submitting}
                    onClick={() => void handleSubmit(true)}
                  >
                    <span>{submitting ? '提交中…' : '提交盲审并进入下一篇'}</span>
                    <ArrowRight size={13} strokeWidth={1.65} />
                  </button>
                </div>
              )}
            </div>
          </>
        )}
      </section>
    </div>
  );
}
