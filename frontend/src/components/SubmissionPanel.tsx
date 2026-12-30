import { useEffect, useState } from 'react';
import { AlertTriangle, Download, FileCheck2, Send, ShieldCheck } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import { FixedNotice } from './Declarations';
import { triggerBlobDownload } from './FormatCheck';
import { ModalDialog } from './ModalDialog';
import { DiffSummaryBlock } from './SpecUpgradeDialog';
import type { FormalSubmission, SubmissionPreview } from '../types/v2';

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

  useEffect(() => {
    if (!open || !versionId) return;
    let active = true;
    setLoading(true);
    if (reload === 0) setError(null);
    setPreview(null);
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
      // The specification changed since this preview. Show the current state before asking again.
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
                <span className="prop-key">格式自查</span>
                <span className="prop-val">
                  {preview.format_check === null
                    ? '这一版还没有检查过，仍可提交'
                    : preview.format_check.status === 'running'
                      ? '正在检查，仍可提交'
                      : preview.format_check.status === 'failed'
                        ? `没有查成：${preview.format_check.error}`
                        : preview.format_check.remaining
                          ? `已查到 ${preview.format_check.remaining} 条问题，共 ${preview.format_check.spots} 处，仍可提交：${preview.format_check.problems
                              .map((item) => `${item.title} ${item.count} 条`).join('、')}`
                          : '目前没有查到问题。缺少的必备部分在提交后才检查'}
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

            {preview.spec_changes && (
              <div role="group" aria-label="上传后规范的变化">
                <p className="cell-sub">这一版上传之后规范有更新，提交后以新规范为准。</p>
                <DiffSummaryBlock diff={preview.spec_changes} summaries={preview.spec_changes.summaries} />
              </div>
            )}

            <div className="info-banner">
              <span>
                提交后原件和提交记录不再变化，之后上传的草稿不影响这次提交。
                {preview.submission_policy.allow_resubmit
                  ? '截止前可以重新提交，以最近一次为准。'
                  : '这个任务只能提交一次，提交后不能再改。'}
              </span>
            </div>

            <FixedNotice />
            <div className="dialog-actions">
              <button type="button" className="btn-subtle" onClick={onClose}>
                取消
              </button>
              <button
                type="button"
                className="cta-primary"
                disabled={submitting}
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
  onNotify: (msg: string) => void;
}

export function SubmissionHistorySection({
  workspaceId,
  submissions,
  onNotify,
}: SubmissionHistorySectionProps) {
  const [downloadingId, setDownloadingId] = useState<string | null>(null);

  if (submissions.length === 0) {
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
    <section className="submission-history" aria-label="提交记录">
      <div className="section-head">
        <h2 className="section-title">
          <FileCheck2 size={14} strokeWidth={1.65} />
          <span>提交记录</span>
        </h2>
      </div>

      <div className="action-list">
        {submissions.map((sub) => {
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
                {sub.is_overdue && sub.snapshot.grace_grant?.reason && (
                  <span>宽限说明：{sub.snapshot.grace_grant.reason}</span>
                )}
                <span className="mono">{new Date(sub.submitted_at).toLocaleString()}</span>
              </div>

            </div>
          );
        })}
      </div>
    </section>
  );
}
