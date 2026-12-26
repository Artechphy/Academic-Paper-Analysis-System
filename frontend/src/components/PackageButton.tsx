import { useState } from 'react';
import { Loader2, Package } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import type { Account, VersionDetail } from '../types/v2';

interface PackageButtonProps {
  label: string;
  title: string;
  load: () => Promise<{ blob: Blob; filename: string }>;
  onNotify: (msg: string) => void;
  /** Show only the icon on narrow screens. */
  compact?: boolean;
}

/** Downloads one of the packages people hand to the agent on their own computer. */
export function PackageButton({ label, title, load, onNotify, compact }: PackageButtonProps) {
  const [busy, setBusy] = useState(false);

  async function download() {
    setBusy(true);
    try {
      const { blob, filename } = await load();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      onNotify(`已下载「${filename}」，解压后先看指引.md`);
    } catch (err) {
      onNotify(err instanceof ApiError ? err.message : `${label}失败，请稍后重试`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <button
      type="button"
      className="btn-subtle"
      title={`${label}：${title}`}
      aria-label={label}
      disabled={busy}
      onClick={() => void download()}
    >
      {busy ? (
        <Loader2 size={13} strokeWidth={1.8} className="spin-icon" aria-hidden="true" />
      ) : (
        <Package size={13} strokeWidth={1.8} aria-hidden="true" />
      )}
      <span className={compact ? 'cta-label-text' : undefined}>{busy ? '正在打包…' : label}</span>
    </button>
  );
}

interface WorkspacePackageButtonProps {
  role: Account['role'];
  workspaceId: string;
  version: VersionDetail;
  onNotify: (msg: string) => void;
}

export function WorkspacePackageButton({ role, workspaceId, version, onNotify }: WorkspacePackageButtonProps) {
  if (role === 'secretary' || (version.analysis_status !== 'completed' && version.analysis_status !== 'failed')) {
    return null;
  }
  if (role === 'mentor') {
    return (
      <PackageButton
        compact
        label="下载审稿包"
        title={`v${version.version_no} 与上一版的原件、处理说明、全部意见和指引，供本地 Agent 审稿`}
        load={() => apiV2.downloadReviewPackage(workspaceId, version.id)}
        onNotify={onNotify}
      />
    );
  }

  async function loadStudentPackage() {
    try {
      return await apiV2.downloadStudentPackage(workspaceId, version.id);
    } catch (err) {
      // The annotated copy of a PDF is made on request. Make it here, so nobody has to know that.
      if (!(err instanceof ApiError && err.status === 409 && version.file_ext === 'pdf')) throw err;
      onNotify(`正在生成 v${version.version_no} 的批注版，完成后会自动下载`);
      await apiV2.exportVersionAnnotatedPdf(workspaceId, version.id, { pageMode: 'full' });
      return apiV2.downloadStudentPackage(workspaceId, version.id);
    }
  }

  return (
    <PackageButton
      compact
      label="下载改稿包"
      title={`v${version.version_no} 的原件、批注版、全部意见、约束说明和指引，供本地 Agent 改稿`}
      load={loadStudentPackage}
      onNotify={onNotify}
    />
  );
}
