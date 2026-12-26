import { useState, type FormEvent } from 'react';
import { Upload } from 'lucide-react';
import { ApiError } from '../api/v2';
import type { VersionUpload } from '../types/v2';
import { AiDeclaration, FixedNotice } from './Declarations';
import { ModalDialog } from './ModalDialog';

interface UploadVersionDialogProps {
  open: boolean;
  onClose: () => void;
  /** Rejects when the upload is refused, so the form can stay open with what was typed. */
  onUpload: (upload: VersionUpload) => Promise<void>;
}

export function UploadVersionDialog({ open, onClose, onUpload }: UploadVersionDialogProps) {
  return (
    <ModalDialog open={open} title="上传新论文版本" onClose={onClose}>
      {open && <UploadForm onClose={onClose} onUpload={onUpload} />}
    </ModalDialog>
  );
}

function UploadForm({ onClose, onUpload }: Omit<UploadVersionDialogProps, 'open'>) {
  const [file, setFile] = useState<File | null>(null);
  const [note, setNote] = useState('');
  const [aiAssisted, setAiAssisted] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file || aiAssisted === null) return;
    setBusy(true);
    setError('');
    try {
      await onUpload({ file, note, aiAssisted });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '上传失败');
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="dialog-stack">
      <div className="info-banner">
        <span>推荐上传 .docx：平台会生成排版预览，格式自查也只支持 Word 稿。</span>
      </div>
      <div className="form-field">
        <label htmlFor="paper-file-input">选择论文原件（.docx 或 .pdf）</label>
        <input
          id="paper-file-input"
          type="file"
          accept=".docx,.pdf"
          className="form-input"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          required
        />
      </div>
      <div className="form-field">
        <label htmlFor="paper-note-input">版本说明（可选）</label>
        <input
          id="paper-note-input"
          className="form-input"
          placeholder="例如：修订第三章图题与参考文献编号"
          value={note}
          maxLength={4000}
          onChange={(e) => setNote(e.target.value)}
        />
      </div>
      <AiDeclaration name="upload-ai" question="这一版论文是否使用了 AI？" value={aiAssisted} onChange={setAiAssisted} />
      <FixedNotice />
      {error && <div className="inline-error" role="alert">{error}</div>}
      <div className="dialog-actions">
        <button type="button" className="btn-subtle" onClick={onClose}>取消</button>
        <button type="submit" className="cta-primary" disabled={busy || !file || aiAssisted === null}>
          <Upload size={13} strokeWidth={1.65} />
          <span>{busy ? '上传中…' : '上传新版本'}</span>
        </button>
      </div>
    </form>
  );
}
