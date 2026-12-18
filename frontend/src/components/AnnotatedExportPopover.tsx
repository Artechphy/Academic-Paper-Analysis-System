import { useId } from 'react';
import { Download, Loader2 } from 'lucide-react';
import type { VersionDetail } from '../types/v2';

interface AnnotatedExportPopoverProps {
  versionDetail: VersionDetail | null;
  annotatedPageMode: 'issues_only' | 'full';
  onChangeAnnotatedPageMode: (mode: 'issues_only' | 'full') => void;
  downloadingVersionId: string | null;
  onDownload: (version: {
    id: string;
    version_no: number;
    file_name: string;
    run_id?: string | null;
  }) => void;
}

export function AnnotatedExportPopover({
  versionDetail,
  annotatedPageMode,
  onChangeAnnotatedPageMode,
  downloadingVersionId,
  onDownload,
}: AnnotatedExportPopoverProps) {
  const popoverId = useId();
  if (!versionDetail || versionDetail.analysis_status !== 'completed') {
    return null;
  }

  const isDownloading = downloadingVersionId === versionDetail.id;

  return (
    <div className="export-popover-wrap">
      <button
        type="button"
        className="btn-subtle"
        popoverTarget={popoverId}
        disabled={isDownloading}
      >
        {isDownloading ? (
          <Loader2 size={13} strokeWidth={1.8} className="spin-icon" aria-hidden="true" />
        ) : (
          <Download size={13} strokeWidth={1.8} aria-hidden="true" />
        )}
        <span>{isDownloading ? `生成 v${versionDetail.version_no}…` : '导出批注 PDF'}</span>
      </button>

      <div id={popoverId} popover="auto" className="export-popover-panel">
        <div className="export-popover-title">导出 v{versionDetail.version_no} 批注版 PDF</div>
        <p className="export-popover-desc">
          汇总自动格式检测、导师批注与学生提问，按需后台单并发排版生成。
        </p>
        <div className="annotated-mode-group" role="group" aria-label="批注版导出范围">
          <button
            type="button"
            className="annotated-mode-btn"
            aria-pressed={annotatedPageMode === 'issues_only'}
            disabled={isDownloading}
            onClick={() => onChangeAnnotatedPageMode('issues_only')}
          >
            仅问题页
          </button>
          <button
            type="button"
            className="annotated-mode-btn"
            aria-pressed={annotatedPageMode === 'full'}
            disabled={isDownloading}
            onClick={() => onChangeAnnotatedPageMode('full')}
          >
            完整全文
          </button>
        </div>
        <button
          type="button"
          className="cta-accent"
          style={{ width: '100%', justifyContent: 'center' }}
          disabled={isDownloading}
          onClick={() =>
            onDownload({
              id: versionDetail.id,
              version_no: versionDetail.version_no,
              file_name: versionDetail.file_name,
              run_id: versionDetail.run_id,
            })
          }
        >
          {isDownloading ? (
            <Loader2 size={13} strokeWidth={1.85} className="spin-icon" aria-hidden="true" />
          ) : (
            <Download size={13} strokeWidth={1.85} aria-hidden="true" />
          )}
          <span>{isDownloading ? '后台生成中…' : '立即生成并下载'}</span>
        </button>
      </div>
    </div>
  );
}
