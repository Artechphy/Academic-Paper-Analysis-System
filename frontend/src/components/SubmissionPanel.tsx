import { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, Download, FileCheck2, Send, ShieldCheck } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import { AiMark, FixedNotice } from './Declarations';
import { triggerBlobDownload } from './FormatCheck';
import { ISSUE_STATUS_LABEL } from './IssuePanel';
import { ModalDialog } from './ModalDialog';
import { DiffSummaryBlock } from './SpecUpgradeDialog';
import type { FinalReview, FormalSubmission, SubmissionPreview } from '../types/v2';

const VERDICT_META: Record<string, { label: string; tone: 'ok' | 'warn' | 'danger' }> = {
  approved: { label: '终评通过', tone: 'ok' },
  revision_requested: { label: '退回修改', tone: 'warn' },
  rejected: { label: '终评不通过', tone: 'danger' },
};

interface FormalSubmitDialogProps {
  open: boolean;
  workspaceId: string;
  versionId: string | null;
  onClose: () => void;
  onSubmitted: (submission: FormalSubmission) => void;
  onNotify: (msg: string) => void;
}

export function FormalSubmitDialog({
  open,
  workspaceId,
  versionId,
  onClose,
  onSubmitted,
  onNotify,
}: FormalSubmitDialogProps) {
  const [preview, setPreview] = useState<SubmissionPreview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [reload, setReload] = useState(0);
  const [checkedItems, setCheckedItems] = useState<Record<number, boolean>>({});

  useEffect(() => {
    if (!open || !versionId) return;
    let active = true;
    setLoading(true);
    if (reload === 0) setError(null);
    setPreview(null);
    setCheckedItems({});
    apiV2
      .previewSubmission(workspaceId, versionId)
      .then((data) => {
        if (active) setPreview(data);
      })
      .catch((err) => {
        if (active) setError(err instanceof ApiError ? err.message : '无法加载正式提交确认信息');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, workspaceId, versionId, reload]);

  useEffect(() => {
    if (!open) setReload(0);
  }, [open]);

  async function handleConfirm() {
    if (!preview) return;
    setSubmitting(true);
    setError(null);
    try {
      const created = await apiV2.confirmSubmission(workspaceId, preview.version_id, preview.confirmation);
      onSubmitted(created);
      onClose();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : '正式提交失败';
      setError(msg);
      onNotify(msg);
      // Opinions or the specification changed since this preview. Show the current state before asking again.
      if (err instanceof ApiError && err.status === 409) setReload((n) => n + 1);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <ModalDialog open={open} title="确认正式交付论文定稿" onClose={onClose}>
      <div className="submit-preview-body">
        {loading && <div className="empty-state">正在生成不可变交付快照摘要…</div>}
        {error && (
          <div className="error-banner" role="alert">
            <AlertTriangle size={15} strokeWidth={1.65} />
            <span>{error}</span>
          </div>
        )}
        {preview && (
          <>
            <div className="prop-sheet">
              <div className="prop-row">
                <span className="prop-key">交付序号</span>
                <span className="prop-val mono">正式提交 #{preview.next_sequence}</span>
              </div>
              <div className="prop-row">
                <span className="prop-key">选定版本</span>
                <span className="prop-val mono">
                  v{preview.version_no} · {preview.file_name}
                </span>
              </div>
              <div className="prop-row">
                <span className="prop-key">绑定规范</span>
                <span className="prop-val">
                  {`${preview.spec_name}（v${preview.spec_version}）`}
                </span>
              </div>
              <div className="prop-row">
                <span className="prop-key">未关闭的意见</span>
                <span className="prop-val mono">
                  <span
                    className="status-inline"
                    data-tone={preview.manual_open > 0 ? 'warn' : 'ok'}
                  >
                    {preview.manual_open} 项
                  </span>
                </span>
              </div>
              <div className="prop-row">
                <span className="prop-key">格式自查</span>
                <span className="prop-val">
                  {preview.format_check === null
                    ? '这一版还没有检查过，仍可提交'
                    : preview.format_check.status === 'running'
                      ? '正在检查，仍可提交'
                      : preview.format_check.status === 'failed'
                        ? `没有查成：${preview.format_check.error}`
                        : `按定稿还有 ${preview.format_check.remaining} 条问题，${preview.format_check.checked} 项里 ${preview.format_check.passed} 项没有问题`}
                </span>
              </div>
              {preview.is_overdue && (
                <div className="prop-row">
                  <span className="prop-key">提交窗口</span>
                  <span className="prop-val">
                    <span className="status-inline" data-tone="warn">
                      逾期宽限提交（强制标记逾期）
                    </span>
                  </span>
                </div>
              )}
            </div>

            {preview.is_overdue && preview.grace_grant && (
              <div className="info-banner" role="status">
                <span>
                  本次提交使用教秘宽限授权（原因：{preview.grace_grant.reason}），提交记录将强制标记「逾期」并保留授权审计轨迹。
                </span>
              </div>
            )}

            {preview.open_issues.length > 0 && (
              <div className="diff-block" role="group" aria-label="未关闭的意见">
                <div className="diff-head">仍可提交，下列未关闭的意见会随论文记录给导师</div>
                <ul className="diff-list">
                  {preview.open_issues.map((issue) => (
                    <li key={issue.id}>
                      {issue.title}（{issue.category} · {ISSUE_STATUS_LABEL[issue.status]}）
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {preview.spec_changes && (
              <div role="group" aria-label="上传后规范的变化">
                <p className="cell-sub">这一版上传之后规范有更新，提交后以新规范为准。</p>
                <DiffSummaryBlock diff={preview.spec_changes} summaries={preview.spec_changes.summaries} />
              </div>
            )}

            <div className="info-banner">
              <span>
                正式交付后将固化不可变的原件与提交记录，后续继续上传草稿版本不会修改本次正式交付内容，并将自动进入导师终评队列。
              </span>
            </div>

            {preview.blind_review_mode && (preview.blind_self_checklist?.length ?? 0) > 0 && (
              <div className="form-field" role="group" aria-label="盲审正文脱敏自查清单" data-blind-checklist="true">
                <div className="form-label">
                  盲审提交前正文脱敏自查清单（
                  {preview.blind_review_mode === 'double_blind' ? '双盲模式' : '盲审模式'}，请逐项勾选确认）
                </div>
                <div className="checkbox-list">
                  {preview.blind_self_checklist!.map((item, idx) => (
                    <label key={idx} className="checkbox-item">
                      <input
                        type="checkbox"
                        checked={Boolean(checkedItems[idx])}
                        onChange={(e) =>
                          setCheckedItems((prev) => ({ ...prev, [idx]: e.target.checked }))
                        }
                      />
                      <span>{item}</span>
                    </label>
                  ))}
                </div>
              </div>
            )}

            <FixedNotice />
            <div className="dialog-actions">
              <button type="button" className="btn-subtle" onClick={onClose}>
                取消
              </button>
              <button
                type="button"
                className="cta-primary"
                disabled={
                  submitting ||
                  Boolean(
                    preview.blind_review_mode &&
                      preview.blind_self_checklist &&
                      preview.blind_self_checklist.some((_, idx) => !checkedItems[idx]),
                  )
                }
                onClick={handleConfirm}
              >
                <Send size={13} strokeWidth={1.65} />
                <span>{submitting ? '提交中…' : `确认正式提交 (#${preview.next_sequence})`}</span>
              </button>
            </div>
          </>
        )}
        {!loading && !preview && (
          <div className="dialog-actions">
            <button type="button" className="btn-subtle" onClick={onClose}>
              关闭
            </button>
          </div>
        )}
      </div>
    </ModalDialog>
  );
}

interface SubmissionHistorySectionProps {
  workspaceId: string;
  submissions: FormalSubmission[];
  reviews: FinalReview[];
  onNotify: (msg: string) => void;
}

export function SubmissionHistorySection({
  workspaceId,
  submissions,
  reviews,
  onNotify,
}: SubmissionHistorySectionProps) {
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const publishedReviews = reviews.filter((r) => r.status === 'submitted');

  if (submissions.length === 0 && publishedReviews.length === 0) {
    return null;
  }

  async function handleDownload(sub: FormalSubmission) {
    setDownloadingId(sub.id);
    try {
      const blob = await apiV2.downloadSubmissionOriginal(workspaceId, sub.id);
      triggerBlobDownload(blob, sub.file_name);
    } catch (err) {
      onNotify(err instanceof ApiError ? err.message : '下载正式原件失败');
    } finally {
      setDownloadingId(null);
    }
  }

  return (
    <section className="submission-history" aria-label="正式交付与终评记录">
      <div className="section-head">
        <h2 className="section-title">
          <FileCheck2 size={14} strokeWidth={1.65} />
          <span>正式交付与终评记录（不可变快照）</span>
        </h2>
      </div>

      <div className="action-list">
        {submissions.map((sub) => {
          const subReviews = publishedReviews.filter((r) => r.submission_id === sub.id);
          const { conclusion } = sub;
          const final = conclusion?.state === 'final' && conclusion.verdict ? VERDICT_META[conclusion.verdict] : null;
          const byRound = conclusion?.by === 'round';
          return (
            <div key={sub.id} className="submission-card">
              <div className="submission-card-head">
                <div className="submission-card-title">
                  <span className="version-pill mono">正式提交 #{sub.sequence}</span>
                  <span className="mono">
                    v{sub.snapshot.version_no} · {sub.file_name}
                  </span>
                  {sub.is_overdue && (
                    <span className="status-inline" data-tone="warn">
                      逾期提交
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  className="btn-subtle"
                  disabled={downloadingId === sub.id}
                  onClick={() => handleDownload(sub)}
                >
                  <Download size={13} strokeWidth={1.65} />
                  <span>{downloadingId === sub.id ? '下载中…' : '下载固化原件'}</span>
                </button>
              </div>

              <div className="submission-meta-line">
                <span>
                  <ShieldCheck size={12} strokeWidth={1.65} /> 规范 v{sub.snapshot.spec_version}
                </span>
                <span className="mono">提交时未关闭意见：{sub.snapshot.manual_open}</span>
                {sub.is_overdue && sub.snapshot.grace_grant?.reason && (
                  <span>宽限说明：{sub.snapshot.grace_grant.reason}</span>
                )}
                <span className="mono">{new Date(sub.submitted_at).toLocaleString()}</span>
              </div>

              {final || subReviews.length > 0 ? (
                <div className="review-result-box">
                  <div className="review-result-head">
                    {final ? (
                      <>
                        <span className="status-inline" data-tone={final.tone}>
                          <CheckCircle2 size={13} strokeWidth={1.65} />
                          <span>{final.label}</span>
                        </span>
                        {conclusion?.weighted_score != null && (
                          <span className="mono">终评加权分 {conclusion.weighted_score}</span>
                        )}
                      </>
                    ) : (
                      <span>评委评审中，下面是已提交的意见，以最终结论为准</span>
                    )}
                  </div>
                  {subReviews.map((rev) => (
                    <div key={rev.id}>
                      <div className="review-result-head">
                        <span>
                          {rev.review_mode === 'mentor_default' ? '评审导师：' : ''}
                          {rev.reviewer_name}
                        </span>
                        {byRound && rev.verdict && <span>{VERDICT_META[rev.verdict].label}</span>}
                        {byRound && rev.weighted_score !== null && <span className="mono">{rev.weighted_score} 分</span>}
                        {rev.submitted_at && (
                          <span className="mono">{new Date(rev.submitted_at).toLocaleString()}</span>
                        )}
                      </div>
                      <p className="review-result-comment">{rev.comment} <AiMark show={rev.ai_assisted} /></p>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="submission-pending-note">
                  {conclusion?.state === 'reviewing' ? '已固化交付快照，评委评审中。' : '已固化交付快照，等待评审结论。'}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
