import { useEffect, useState } from 'react';
import { Download, FileText, FileUp, Wand2 } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import { ModalDialog } from './ModalDialog';
import type { DocxAssistantSession } from '../types/v2';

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

interface DocxAssistantDialogProps {
  open: boolean;
  workspaceId: string;
  versionId: string | null;
  versionNo: number | null;
  onClose: () => void;
  onImportedVersion: (accepted: { version_id: string; version_no: number }) => void;
  onNotify: (msg: string) => void;
}

export function DocxAssistantDialog({
  open,
  workspaceId,
  versionId,
  versionNo,
  onClose,
  onImportedVersion,
  onNotify,
}: DocxAssistantDialogProps) {
  const [session, setSession] = useState<DocxAssistantSession | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState<'autofix' | 'edit' | 'download' | 'pdf' | 'import' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editIdx, setEditIdx] = useState<number>(0);
  const [editText, setEditText] = useState<string>('');

  useEffect(() => {
    if (!open || !versionId) return;
    let active = true;
    setLoading(true);
    setError(null);
    setSession(null);
    apiV2
      .openDocxAssistant(workspaceId, versionId)
      .then((res) => {
        if (!active) return;
        setSession(res);
        const paras = res.current_paragraphs ?? [];
        if (paras.length > 0) {
          setEditIdx(paras[0].index);
          setEditText(paras[0].text);
        }
      })
      .catch((err) => {
        if (active) setError(err instanceof ApiError ? err.message : '无法启动独立 DOCX 辅助修订工具');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, workspaceId, versionId]);

  async function handleAutoFix() {
    if (!versionId || !session) return;
    setBusy('autofix');
    setError(null);
    try {
      const updated = await apiV2.docxAssistantAutoFix(workspaceId, versionId, session.id);
      setSession(updated);
      const cur = (updated.current_paragraphs ?? []).find((p) => p.index === editIdx);
      if (cur) setEditText(cur.text);
      onNotify(`已在独立副本完成格式微调（当前剩余 ${updated.error_count} 项错误）`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '自动格式微调失败');
    } finally {
      setBusy(null);
    }
  }

  async function handleSaveParagraph() {
    if (!versionId || !session) return;
    setBusy('edit');
    setError(null);
    try {
      const res = await apiV2.docxAssistantEditParagraph(workspaceId, versionId, session.id, editIdx, editText);
      setSession(res.session);
      onNotify(`已更新副本第 ${editIdx + 1} 段（原工作空间版本未受影响）`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '段落保存失败');
    } finally {
      setBusy(null);
    }
  }

  async function handleDownload() {
    if (!versionId || !session) return;
    setBusy('download');
    try {
      const blob = await apiV2.docxAssistantDownload(workspaceId, versionId, session.id);
      triggerBlobDownload(blob, session.target_file_name);
      onNotify('已下载独立修订版 DOCX');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '下载失败');
    } finally {
      setBusy(null);
    }
  }

  async function handleExportAnnotatedPdf() {
    if (!versionId || !session) return;
    setBusy('pdf');
    setError(null);
    try {
      const blob = await apiV2.docxAssistantExportAnnotatedPdf(workspaceId, versionId, session.id);
      const stem = session.target_file_name.replace(/\.docx$/i, '');
      triggerBlobDownload(blob, `${stem}_修订批注.pdf`);
      onNotify('已导出独立修订副本批注 PDF');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '导出批注 PDF 失败');
    } finally {
      setBusy(null);
    }
  }

  async function handleImport() {
    if (!versionId || !session) return;
    setBusy('import');
    setError(null);
    try {
      const accepted = await apiV2.docxAssistantImportVersion(workspaceId, versionId, session.id);
      onImportedVersion(accepted);
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '导入新版本失败');
    } finally {
      setBusy(null);
    }
  }

  return (
    <ModalDialog
      open={open}
      title={versionNo ? `DOCX 独立辅助修订工具 · 基于 v${versionNo}` : 'DOCX 独立辅助修订工具'}
      onClose={onClose}
    >
      <div className="dialog-stack">
        <div className="info-banner">
          <span>
            独立辅助修订副本：仅本人可访问，所有微调均在独立工作副本中执行，绝不修改当前版本原件、既有问题或正式交付快照；如需纳入协作主线，可下载或显式导入为新草稿版本。
          </span>
        </div>

        {loading && <div className="empty-state">正在准备独立的 DOCX 修订副本…</div>}
        {error && (
          <div className="inline-error" role="alert">
            {error}
          </div>
        )}

        {session && (
          <>
            <div className="prop-sheet">
              <div className="prop-row">
                <span className="prop-key">副本状态</span>
                <span className="prop-val mono">
                  修订次 #{session.version} · 错误 {session.error_count}（原 {session.original_error_count}）· 警告{' '}
                  {session.warning_count}
                </span>
              </div>
              <div className="prop-row">
                <span className="prop-key">已改动段落</span>
                <span className="prop-val mono">{session.modified_paragraphs.length} 段</span>
              </div>
            </div>

            <div className="assistant-toolbar">
              <button type="button" className="btn-subtle" disabled={busy !== null} onClick={handleAutoFix}>
                <Wand2 size={13} strokeWidth={1.65} />
                <span>{busy === 'autofix' ? '微调中…' : '一键格式微调'}</span>
              </button>
              <button type="button" className="btn-subtle" disabled={busy !== null} onClick={handleDownload}>
                <Download size={13} strokeWidth={1.65} />
                <span>{busy === 'download' ? '下载中…' : '下载修订版 DOCX'}</span>
              </button>
              <button type="button" className="btn-subtle" disabled={busy !== null} onClick={handleExportAnnotatedPdf}>
                <FileText size={13} strokeWidth={1.65} />
                <span>{busy === 'pdf' ? '生成中…' : '导出批注 PDF'}</span>
              </button>
            </div>

            {(session.current_paragraphs ?? []).length > 0 && (
              <div className="dialog-stack">
                <div className="form-field">
                  <label htmlFor="assist-para-select">局部文本微调（独立副本段落）</label>
                  <select
                    id="assist-para-select"
                    className="form-input"
                    value={editIdx}
                    onChange={(e) => {
                      const idx = Number(e.target.value);
                      setEditIdx(idx);
                      const found = (session.current_paragraphs ?? []).find((p) => p.index === idx);
                      setEditText(found?.text ?? '');
                    }}
                  >
                    {(session.current_paragraphs ?? []).slice(0, 40).map((p) => (
                      <option key={p.index} value={p.index}>
                        第 {p.index + 1} 段 · {p.text.slice(0, 36)}
                      </option>
                    ))}
                  </select>
                </div>
                <textarea
                  id="assist-para-input"
                  className="form-input"
                  rows={3}
                  value={editText}
                  onChange={(e) => setEditText(e.target.value)}
                />
                <div className="dialog-actions">
                  <button type="button" className="btn-subtle" disabled={busy !== null} onClick={handleSaveParagraph}>
                    {busy === 'edit' ? '保存中…' : '保存副本段落'}
                  </button>
                </div>
              </div>
            )}

            <div className="dialog-actions">
              <button type="button" className="btn-subtle" onClick={onClose}>
                关闭
              </button>
              <button type="button" className="cta-primary" disabled={busy !== null} onClick={handleImport}>
                <FileUp size={13} strokeWidth={1.65} />
                <span>{busy === 'import' ? '导入中…' : '作为新草稿版本导入'}</span>
              </button>
            </div>
          </>
        )}
      </div>
    </ModalDialog>
  );
}
