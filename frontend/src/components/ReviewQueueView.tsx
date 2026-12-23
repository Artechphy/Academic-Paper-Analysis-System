import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Download,
  ExternalLink,
  FileText,
  Quote,
  Save,
} from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import { BlindReviewQueuePanel } from './BlindReviewQueuePanel';
import { AiDeclaration, AiMark, FixedNotice } from './Declarations';
import type {
  FinalVerdict,
  ReviewExcerpt,
  ReviewQueueDetail,
  ReviewQueueItem,
  ReviewQueueResponse,
  VersionDetail,
} from '../types/v2';

const QUEUE_STORAGE_KEY = 'paper_platform_v2_review_submission_id';
const QUEUE_MODE_STORAGE_KEY = 'paper_platform_v2_review_queue_mode';

const VERDICT_OPTIONS: { value: FinalVerdict; label: string; desc: string }[] = [
  { value: 'approved', label: '通过', desc: '达到终评标准，完成终评' },
  { value: 'revision_requested', label: '退回修改', desc: '保留记录并解锁学生重交' },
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

interface ReviewQueueViewProps {
  onOpenWorkspace: (workspaceId: string) => void;
  onNotify: (msg: string) => void;
  onQueueCountChange?: (pending: number) => void;
}

export function ReviewQueueView({
  onOpenWorkspace,
  onNotify,
  onQueueCountChange,
}: ReviewQueueViewProps) {
  const [queueMode, setQueueMode] = useState<'mentor' | 'blind'>(() =>
    sessionStorage.getItem(QUEUE_MODE_STORAGE_KEY) === 'blind' ? 'blind' : 'mentor',
  );
  const [blindPendingCount, setBlindPendingCount] = useState<number>(0);
  const [statusFilter, setStatusFilter] = useState<'all' | 'pending' | 'reviewed'>('all');
  const [queue, setQueue] = useState<ReviewQueueResponse | null>(null);
  const [loadingQueue, setLoadingQueue] = useState(true);
  const [activeSubmissionId, setActiveSubmissionId] = useState<string | null>(() =>
    sessionStorage.getItem(QUEUE_STORAGE_KEY),
  );
  const [detail, setDetail] = useState<ReviewQueueDetail | null>(null);
  const [versionPreview, setVersionPreview] = useState<VersionDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  // Form state
  const [verdict, setVerdict] = useState<FinalVerdict>('approved');
  const [scores, setScores] = useState<Record<string, string>>({});
  const [comment, setComment] = useState('');
  const [excerpts, setExcerpts] = useState<ReviewExcerpt[]>([]);
  const [createIssue, setCreateIssue] = useState(false);
  const [aiAssisted, setAiAssisted] = useState<boolean | null>(null);
  const [draftSavedAt, setDraftSavedAt] = useState<string | null>(null);
  const [savingDraft, setSavingDraft] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [dirty, setDirty] = useState(false);

  const hydratedSubId = useRef<string | null>(null);

  const loadQueue = useCallback(
    async (preferredId?: string | null) => {
      setLoadingQueue(true);
      try {
        const res = await apiV2.listReviewQueue({ status: statusFilter });
        setQueue(res);
        onQueueCountChange?.(res.counts.pending);
        setActiveSubmissionId((prev) => {
          const candidate = preferredId !== undefined ? preferredId : prev;
          if (candidate && res.items.some((item) => item.submission.id === candidate)) {
            return candidate;
          }
          return res.items[0]?.submission.id ?? null;
        });
      } catch (err) {
        onNotify(err instanceof ApiError ? err.message : '加载终评队列失败');
      } finally {
        setLoadingQueue(false);
      }
    },
    [statusFilter, onNotify, onQueueCountChange],
  );

  useEffect(() => {
    sessionStorage.setItem(QUEUE_MODE_STORAGE_KEY, queueMode);
  }, [queueMode]);

  useEffect(() => {
    apiV2
      .listBlindReviewQueue({ status: 'pending' })
      .then((res) => setBlindPendingCount(res.counts.pending))
      .catch(() => {});
  }, []);

  useEffect(() => {
    loadQueue();
  }, [loadQueue]);

  useEffect(() => {
    if (activeSubmissionId) {
      sessionStorage.setItem(QUEUE_STORAGE_KEY, activeSubmissionId);
    } else {
      sessionStorage.removeItem(QUEUE_STORAGE_KEY);
    }
  }, [activeSubmissionId]);

  useEffect(() => {
    if (!activeSubmissionId) {
      setDetail(null);
      setVersionPreview(null);
      hydratedSubId.current = null;
      return;
    }
    let active = true;
    setLoadingDetail(true);
    hydratedSubId.current = null;
    apiV2
      .getReviewQueueDetail(activeSubmissionId)
      .then(async (ctx) => {
        if (!active) return;
        setDetail(ctx);
        const source = ctx.review ?? ctx.carried_draft;
        setVerdict(source?.verdict ?? 'approved');
        const nextScores: Record<string, string> = {};
        for (const dim of ctx.rubric_config) {
          const val = source?.scores?.[dim.id];
          nextScores[dim.id] = val !== undefined && val !== null ? String(val) : '';
        }
        setScores(nextScores);
        setComment(source?.comment ?? '');
        setAiAssisted(null);
        setExcerpts(source?.excerpts ?? []);
        setCreateIssue(false);
        setDraftSavedAt(source?.updated_at ?? null);
        setDirty(false);
        hydratedSubId.current = ctx.submission.id;

        try {
          const ver = await apiV2.getVersion(ctx.workspace.id, ctx.submission.version_id);
          if (active) setVersionPreview(ver);
        } catch {
          if (active) setVersionPreview(null);
        }
      })
      .catch((err) => {
        if (active) onNotify(err instanceof ApiError ? err.message : '加载终评上下文失败');
      })
      .finally(() => {
        if (active) setLoadingDetail(false);
      });
    return () => {
      active = false;
    };
  }, [activeSubmissionId, onNotify]);

  const numericScores = useMemo(() => {
    const out: Record<string, number | null> = {};
    for (const [k, raw] of Object.entries(scores)) {
      const trimmed = raw.trim();
      if (!trimmed) {
        out[k] = null;
      } else {
        const n = Number(trimmed);
        out[k] = Number.isFinite(n) ? n : null;
      }
    }
    return out;
  }, [scores]);

  const liveWeightedScore = useMemo(() => {
    if (!detail) return null;
    let sum = 0;
    for (const dim of detail.rubric_config) {
      const val = numericScores[dim.id];
      if (val === null || val === undefined || val < 0 || val > 100) return null;
      sum += (val * dim.weight) / 100;
    }
    return Math.round(sum * 100) / 100;
  }, [detail, numericScores]);

  const isReadOnly = Boolean(detail && (detail.review?.status === 'submitted' || !detail.is_latest_submission));

  const persistDraft = useCallback(
    async (silent = false) => {
      if (!detail || isReadOnly || hydratedSubId.current !== detail.submission.id) return;
      setSavingDraft(true);
      try {
        const saved = await apiV2.saveReviewDraft(detail.submission.id, {
          verdict,
          scores: numericScores,
          comment,
          excerpts,
        });
        setDraftSavedAt(saved.updated_at);
        setDirty(false);
        setQueue((prev) =>
          prev
            ? {
                ...prev,
                items: prev.items.map((item) =>
                  item.submission.id === detail.submission.id
                    ? { ...item, review_state: 'draft', review: saved, resubmitted_since_draft: false }
                    : item,
                ),
              }
            : prev,
        );
        if (!silent) onNotify('终评草稿已暂存');
      } catch (err) {
        if (!silent) onNotify(err instanceof ApiError ? err.message : '暂存草稿失败');
      } finally {
        setSavingDraft(false);
      }
    },
    [detail, isReadOnly, verdict, numericScores, comment, excerpts, onNotify],
  );

  // Debounced auto-save draft (UX-05)
  useEffect(() => {
    if (!dirty || !detail || isReadOnly) return;
    const timer = window.setTimeout(() => {
      persistDraft(true);
    }, 650);
    return () => window.clearTimeout(timer);
  }, [dirty, detail, isReadOnly, persistDraft]);

  async function handleSubmit(goNext: boolean) {
    if (!detail || isReadOnly) return;
    const finalScores: Record<string, number> = {};
    for (const dim of detail.rubric_config) {
      const val = numericScores[dim.id];
      if (val === null || val === undefined || val < 0 || val > 100) {
        onNotify(`请为「${dim.label}」填写 0～100 分`);
        return;
      }
      finalScores[dim.id] = val;
    }
    if (!comment.trim()) {
      onNotify('请填写终评评语');
      return;
    }
    if (aiAssisted === null) {
      onNotify('请声明这份评语是否使用了 AI');
      return;
    }
    setSubmitting(true);
    try {
      const res = await apiV2.submitFinalReview(detail.submission.id, {
        verdict,
        scores: finalScores,
        comment: comment.trim(),
        ai_assisted: aiAssisted,
        excerpts,
        create_issue: verdict === 'revision_requested' && createIssue,
      });
      setDirty(false);
      onNotify(
        verdict === 'approved'
          ? '已发布终评通过，结果实时同步教秘看板'
          : verdict === 'revision_requested'
            ? '已退回修改，学生重交入口已解锁'
            : '已发布终评结论',
      );
      const nextTarget = goNext && res.next_pending_submission_id ? res.next_pending_submission_id : detail.submission.id;
      await loadQueue(nextTarget);
      if (nextTarget === detail.submission.id) {
        // Reload detail to reflect immutable submitted state
        const refreshed = await apiV2.getReviewQueueDetail(detail.submission.id);
        setDetail(refreshed);
      }
    } catch (err) {
      onNotify(err instanceof ApiError ? err.message : '提交终评失败');
    } finally {
      setSubmitting(false);
    }
  }

  function quoteParagraph(index: number, page: number | null, text: string) {
    if (isReadOnly) return;
    const snippet = text.trim().slice(0, 140);
    if (!snippet) return;
    setExcerpts((prev) => {
      if (prev.some((e) => e.paragraph_index === index && e.text === snippet)) return prev;
      return [...prev, { paragraph_index: index, page, text: snippet }];
    });
    setDirty(true);
    onNotify('已引用原文摘录到终评意见');
  }

  async function downloadOriginal(target: ReviewQueueDetail) {
    try {
      const blob = await apiV2.downloadSubmissionOriginal(target.workspace.id, target.submission.id);
      triggerBlobDownload(blob, target.submission.file_name);
    } catch (err) {
      onNotify(err instanceof ApiError ? err.message : '下载原件失败');
    }
  }

  const counts = queue?.counts ?? { total: 0, pending: 0, draft: 0, reviewed: 0 };
  const items: ReviewQueueItem[] = queue?.items ?? [];

  return (
    <div className="board-page review-queue-page">
      <header className="doc-header">
        <div className="doc-eyebrow">
          <span>导师终评工作台</span>
          <span>·</span>
          <span className="mono">
            待终评 {counts.pending} · 草稿 {counts.draft} · 已完成 {counts.reviewed}
          </span>
        </div>
        <h1 className="doc-title">连续最终评审队列</h1>
        <p className="page-subtitle">
          最终评审结论由导师填写并提交；草稿自动暂存，刷新恢复原队列位置与内容。
        </p>
        <div className="issue-buttons" role="tablist" aria-label="终评队列模式">
          <button
            type="button"
            role="tab"
            aria-selected={queueMode === 'mentor'}
            className="btn-subtle"
            aria-pressed={queueMode === 'mentor'}
            onClick={() => setQueueMode('mentor')}
          >
            导师常规终评 ({counts.pending})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={queueMode === 'blind'}
            className="btn-subtle"
            aria-pressed={queueMode === 'blind'}
            onClick={() => setQueueMode('blind')}
          >
            盲审指派队列 ({blindPendingCount})
          </button>
        </div>
      </header>

      {queueMode === 'blind' ? (
        <BlindReviewQueuePanel onNotify={onNotify} onPendingCountChange={setBlindPendingCount} />
      ) : (
      <div className="review-queue-layout">
        <aside className="review-queue-rail" aria-label="待终评论文列表">
          <div className="issue-buttons">
            {(
              [
                ['all', `全部 (${counts.total})`],
                ['pending', `待终评 (${counts.pending})`],
                ['reviewed', `已终评 (${counts.reviewed})`],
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
            <div className="empty-state">正在加载终评队列…</div>
          ) : items.length === 0 ? (
            <div className="empty-state">当前筛选下暂无正式交付论文。</div>
          ) : (
            <div className="review-queue-list">
              {items.map((item) => {
                const active = item.submission.id === activeSubmissionId;
                const tone =
                  item.review_state === 'submitted'
                    ? 'ok'
                    : item.review_state === 'draft'
                      ? 'warn'
                      : 'auto';
                const stateLabel =
                  item.review_state === 'submitted'
                    ? '已终评'
                    : item.review_state === 'draft'
                      ? '草稿暂存'
                      : '待终评';
                return (
                  <button
                    key={item.submission.id}
                    type="button"
                    className="queue-item-btn"
                    data-active={active ? 'true' : undefined}
                    onClick={() => setActiveSubmissionId(item.submission.id)}
                  >
                    <div className="queue-item-head">
                      <span className="queue-item-student">{item.student_name}</span>
                      <span className="status-inline" data-tone={tone}>
                        <span className="status-dot" data-tone={tone} />
                        {stateLabel}
                      </span>
                    </div>
                    <div className="queue-item-sub">
                      <span>{item.task_title}</span>
                      <span className="mono">#{item.submission.sequence}</span>
                    </div>
                    {item.resubmitted_since_draft && (
                      <div className="queue-item-alert">学生已重交新定稿，请核对草稿差异</div>
                    )}
                  </button>
                );
              })}
            </div>
          )}
        </aside>

        <section className="review-stage" aria-label="论文评审详情">
          {loadingDetail && <div className="empty-state">正在载入正式交付快照…</div>}
          {!loadingDetail && !detail && (
            <div className="empty-state">从左侧队列选择一篇正式交付论文开始终评。</div>
          )}
          {!loadingDetail && detail && (
            <>
              {detail.resubmitted_since_draft && detail.carried_draft && (
                <div className="info-banner" role="status">
                  <AlertTriangle size={15} strokeWidth={1.65} />
                  <span>
                    学生已更新正式交付版本至 <strong className="mono">#{detail.submission.sequence}</strong>，系统已自动保留您在
                    <strong className="mono"> #{detail.carried_draft.sequence}</strong> 暂存的评审草稿，请核对版本变化后再提交。
                  </span>
                </div>
              )}

              <div className="review-paper-head">
                <div>
                  <h2 className="section-title">
                    {detail.workspace.student_name}
                    {detail.workspace.student_no ? ` (${detail.workspace.student_no})` : ''} · 正式交付 #
                    {detail.submission.sequence}
                  </h2>
                  <div className="action-row-meta">
                    <span>{detail.workspace.task_title}</span>
                    {detail.workspace.class_name && <span>{detail.workspace.class_name}</span>}
                    <span className="mono">
                      v{detail.submission.snapshot.version_no} · {detail.submission.file_name}
                    </span>
                  </div>
                </div>
                <div className="action-row-ops">
                  <button
                    type="button"
                    className="btn-subtle"
                    onClick={() => void downloadOriginal(detail)}
                  >
                    <Download size={13} strokeWidth={1.65} />
                    <span>下载固化原件</span>
                  </button>
                  <button
                    type="button"
                    className="btn-subtle"
                    onClick={() => onOpenWorkspace(detail.workspace.id)}
                  >
                    <ExternalLink size={13} strokeWidth={1.65} />
                    <span>打开全文工作空间</span>
                  </button>
                </div>
              </div>

              <div className="prop-sheet">
                <div className="prop-row">
                  <span className="prop-key">过程意见</span>
                  <span className="prop-val mono">
                    未关闭 {detail.issues_summary.manual_open} · 已关闭 {detail.issues_summary.manual_closed}
                  </span>
                </div>
              </div>

              {detail.previous_reviews.length > 0 && (
                <div className="review-history-note">
                  <div className="nav-group-label">历次终评记录</div>
                  {detail.previous_reviews.map((prev) => (
                    <div key={prev.id} className="review-history-row">
                      <span className="mono">#{prev.sequence}</span>
                      <span>
                        {prev.verdict === 'revision_requested'
                          ? '退回修改'
                          : prev.verdict === 'approved'
                            ? '通过'
                            : '不通过'}
                      </span>
                      <span>{prev.comment} <AiMark show={prev.ai_assisted} /></span>
                    </div>
                  ))}
                </div>
              )}

              {versionPreview && versionPreview.paragraphs.length === 0 && (
                <div className="info-banner" role="status">
                  <AlertTriangle size={15} strokeWidth={1.65} />
                  <span>
                    {versionPreview.analysis_status === 'failed' ? '这一版解析失败' : '这一版还没有解析完'}
                    ，没有可引用的段落。请查看原件后评审。
                  </span>
                  <button type="button" className="btn-subtle" onClick={() => void downloadOriginal(detail)}>
                    下载原件
                  </button>
                </div>
              )}

              {versionPreview && versionPreview.paragraphs.length > 0 && (
                <details className="review-excerpt-picker" open>
                  <summary>
                    <FileText size={13} strokeWidth={1.65} />
                    <span>固化版本原文摘录（点击「引用」插入评语依据）</span>
                  </summary>
                  <div className="review-para-list scroller">
                    {versionPreview.paragraphs.slice(0, 12).map((p) => (
                      <div key={p.index} className="review-para-item">
                        <span className="review-para-text">
                          {p.page_no ? <span className="mono">P{p.page_no} · </span> : null}
                          {p.text.slice(0, 140)}
                        </span>
                        {!isReadOnly && (
                          <button
                            type="button"
                            className="btn-subtle"
                            onClick={() => quoteParagraph(p.index, p.page_no, p.text)}
                          >
                            <Quote size={12} strokeWidth={1.65} />
                            <span>引用</span>
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                </details>
              )}

              <div className="review-form-panel">
                <div className="review-form-head">
                  <h3 className="section-title">导师最终评审表</h3>
                  <span className="review-save-status mono">
                    {isReadOnly
                      ? '终评已提交（不可修改）'
                      : savingDraft
                        ? '正在暂存草稿…'
                        : draftSavedAt
                          ? `草稿已暂存 ${new Date(draftSavedAt).toLocaleTimeString()}`
                          : '修改后自动暂存草稿'}
                  </span>
                </div>

                <div className="rubric-grid">
                  {detail.rubric_config.map((dim) => (
                    <label key={dim.id} className="rubric-field">
                      <span className="rubric-label">
                        {dim.label}
                        <span className="mono"> ({dim.weight}%)</span>
                      </span>
                      <input
                        type="number"
                        min={0}
                        max={100}
                        step={1}
                        className="form-input mono"
                        disabled={isReadOnly}
                        placeholder="0-100"
                        value={scores[dim.id] ?? ''}
                        onChange={(e) => {
                          setScores((prev) => ({ ...prev, [dim.id]: e.target.value }));
                          setDirty(true);
                        }}
                      />
                    </label>
                  ))}
                </div>

                <div className="rubric-total-bar">
                  <span>四维加权总分</span>
                  <strong className="mono">
                    {liveWeightedScore !== null ? `${liveWeightedScore} / 100` : '待填满四项维度'}
                  </strong>
                </div>

                <div className="form-field">
                  <label>最终评审结论</label>
                  <div className="verdict-group" role="radiogroup" aria-label="最终评审结论">
                    {VERDICT_OPTIONS.map((opt) => (
                      <button
                        key={opt.value}
                        type="button"
                        role="radio"
                        aria-checked={verdict === opt.value}
                        disabled={isReadOnly}
                        className="verdict-option"
                        data-selected={verdict === opt.value ? 'true' : undefined}
                        onClick={() => {
                          setVerdict(opt.value);
                          setDirty(true);
                        }}
                      >
                        <span className="verdict-option-title">{opt.label}</span>
                        <span className="verdict-option-desc">{opt.desc}</span>
                      </button>
                    ))}
                  </div>
                </div>

                {verdict === 'revision_requested' && !isReadOnly && (
                  <label className="checkbox-inline">
                    <input
                      type="checkbox"
                      checked={createIssue}
                      onChange={(e) => setCreateIssue(e.target.checked)}
                    />
                    <span>退回时在工作空间生成一条修改意见</span>
                  </label>
                )}

                {excerpts.length > 0 && (
                  <div className="form-field">
                    <label>已引用原文摘录（{excerpts.length}）</label>
                    <div className="excerpt-chips">
                      {excerpts.map((ex, idx) => (
                        <div key={idx} className="excerpt-chip">
                          <span>
                            {ex.page ? <strong className="mono">P{ex.page} </strong> : null}
                            “{ex.text}”
                          </span>
                          {!isReadOnly && (
                            <button
                              type="button"
                              className="btn-subtle"
                              onClick={() => {
                                setExcerpts((prev) => prev.filter((_, i) => i !== idx));
                                setDirty(true);
                              }}
                            >
                              移除
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="form-field">
                  <label htmlFor="final-review-comment">终评评语（必填）</label>
                  <textarea
                    id="final-review-comment"
                    className="form-input"
                    rows={4}
                    disabled={isReadOnly}
                    placeholder="填写针对论文选题、研究方法、实验数据与写作质量的终评意见…"
                    value={comment}
                    onChange={(e) => {
                      setComment(e.target.value);
                      setDirty(true);
                    }}
                  />
                </div>

                {isReadOnly ? (
                  <AiMark show={detail.review?.ai_assisted} />
                ) : (
                  <>
                    <AiDeclaration
                      name="final-review-ai"
                      question="这份评语是否使用了 AI？"
                      value={aiAssisted}
                      onChange={setAiAssisted}
                    />
                    <FixedNotice />
                  </>
                )}

                {!isReadOnly ? (
                  <div className="dialog-actions">
                    <button
                      type="button"
                      className="btn-subtle"
                      disabled={savingDraft}
                      onClick={() => persistDraft(false)}
                    >
                      <Save size={13} strokeWidth={1.65} />
                      <span>暂存草稿</span>
                    </button>
                    <button
                      type="button"
                      className="cta-primary"
                      disabled={submitting}
                      onClick={() => handleSubmit(Boolean(detail.next_pending_submission_id))}
                    >
                      {detail.next_pending_submission_id ? (
                        <>
                          <ArrowRight size={13} strokeWidth={1.65} />
                          <span>{submitting ? '提交中…' : '保存并进入下一篇'}</span>
                        </>
                      ) : (
                        <>
                          <CheckCircle2 size={13} strokeWidth={1.65} />
                          <span>{submitting ? '提交中…' : '提交终评结论'}</span>
                        </>
                      )}
                    </button>
                  </div>
                ) : (
                  detail.next_pending_submission_id && (
                    <div className="dialog-actions">
                      <button
                        type="button"
                        className="cta-primary"
                        onClick={() => setActiveSubmissionId(detail.next_pending_submission_id)}
                      >
                        <ArrowRight size={13} strokeWidth={1.65} />
                        <span>进入下一篇待评论文</span>
                      </button>
                    </div>
                  )
                )}
              </div>
            </>
          )}
        </section>
      </div>
      )}
    </div>
  );
}
