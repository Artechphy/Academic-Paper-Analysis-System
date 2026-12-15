import { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, Download, FileCheck2, Send, ShieldCheck } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import { ModalDialog } from './ModalDialog';
import type { FinalReview, FormalSubmission, SubmissionPreview } from '../types/v2';

const VERDICT_META: Record<string, { label: string; tone: 'ok' | 'warn' | 'danger' }> = {
  approved: { label: '终评通过', tone: 'ok' },
  revision_requested: { label: '退回修改', tone: 'warn' },
  rejected: { label: '终评不通过', tone: 'danger' },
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
  const [checkedItems, setCheckedItems] = useState<Record<number, boolean>>({});

  useEffect(() => {
    if (!open || !versionId) return;
    let active = true;
    setLoading(true);
    setError(null);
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
  }, [open, workspaceId, versionId]);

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
                  {preview.spec_name}（<span className="mono">v{preview.spec_version}</span>）
                </span>
              </div>
              <div className="prop-row">
                <span className="prop-key">未解决自动错误</span>
                <span className="prop-val mono">
                  <span
                    className="status-inline"
                    data-tone={preview.error_count > 0 ? 'warn' : 'ok'}
                  >
                    {preview.error_count} 项 Error · {preview.warning_count} 项 Warning
                  </span>
                </span>
              </div>
              <div className="prop-row">
                <span className="prop-key">未关闭人工 Issue</span>
                <span className="prop-val mono">
                  <span
                    className="status-inline"
                    data-tone={preview.manual_open > 0 ? 'warn' : 'ok'}
                  >
                    {preview.manual_open} 项待关闭
                  </span>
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

            {(preview.error_count > 0 || preview.manual_open > 0) && (
              <div className="info-banner">
                <span>
                  当前任务采用软约束准入，允许携带未解决项正式提交；上述未解决计数将如实固化进正式交付快照供导师终评参考。
                </span>
              </div>
            )}

            <div className="info-banner">
              <span>
                正式交付后将固化不可变原件与分析快照，后续继续上传草稿版本不会修改本次正式交付内容，并将自动进入导师终评队列。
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
  const reviewBySubId = new Map(publishedReviews.map((r) => [r.submission_id, r]));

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
          const rev = reviewBySubId.get(sub.id);
          const vMeta = rev?.verdict ? VERDICT_META[rev.verdict] : null;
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
                <span className="mono">
                  自动检测：{sub.snapshot.verdict === 'pass' ? '通过' : `${sub.snapshot.error_count} 错误`}（辅助）
                </span>
                <span className="mono">人工未闭：{sub.snapshot.manual_open}</span>
                {sub.is_overdue && sub.snapshot.grace_grant?.reason && (
                  <span>宽限说明：{sub.snapshot.grace_grant.reason}</span>
                )}
                <span className="mono">{new Date(sub.submitted_at).toLocaleString()}</span>
              </div>

              {rev && vMeta ? (
                <div className="review-result-box">
                  <div className="review-result-head">
                    <span className="status-inline" data-tone={vMeta.tone}>
                      <CheckCircle2 size={13} strokeWidth={1.65} />
                      <span>{vMeta.label}</span>
                    </span>
                    {rev.weighted_score !== null && (
                      <span className="mono">终评加权分 {rev.weighted_score}</span>
                    )}
                    {rev.reviewer_name && <span>评审导师：{rev.reviewer_name}</span>}
                    {rev.submitted_at && (
                      <span className="mono">{new Date(rev.submitted_at).toLocaleString()}</span>
                    )}
                  </div>
                  <p className="review-result-comment">{rev.comment}</p>
                </div>
              ) : (
                <div className="submission-pending-note">
                  已固化交付快照，等待导师发布最终评审结论（自动格式检测不替代终评）。
                </div>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
