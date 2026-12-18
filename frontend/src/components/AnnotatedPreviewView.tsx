import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Download,
  FileText,
  Loader2,
  RefreshCw,
  Upload,
} from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import { StructuredDocumentCanvas } from './StructuredDocumentCanvas';
import type {
  IssueAnchor,
  VersionDetail,
  WorkspaceIssue,
  WorkspaceSummary,
} from '../types/v2';

const PdfAnnotationCanvas = lazy(() =>
  import('./PdfAnnotationCanvas').then((mod) => ({ default: mod.PdfAnnotationCanvas })),
);

const PREVIEW_BLOB_CACHE = new Map<string, { blob: Blob; filename: string | null }>();
const MAX_PREVIEW_CACHE = 12;

function savePreviewCache(key: string, value: { blob: Blob; filename: string | null }) {
  if (PREVIEW_BLOB_CACHE.size >= MAX_PREVIEW_CACHE) {
    const oldest = PREVIEW_BLOB_CACHE.keys().next().value;
    if (oldest !== undefined) PREVIEW_BLOB_CACHE.delete(oldest);
  }
  PREVIEW_BLOB_CACHE.set(key, value);
}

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

interface AnnotatedPreviewViewProps {
  workspace: WorkspaceSummary;
  selectedVersionId: string | null;
  versionDetail: VersionDetail | null;
  loadingVersion: boolean;
  canUpload: boolean;
  issues: WorkspaceIssue[];
  activeIssueId: string | null;
  issueAnchor: IssueAnchor | null;
  annotatedPageMode: 'issues_only' | 'full';
  onChangeAnnotatedPageMode: (mode: 'issues_only' | 'full') => void;
  subMode: 'annotated_pdf' | 'interactive';
  onChangeSubMode: (mode: 'annotated_pdf' | 'interactive') => void;
  downloadingAnnotatedVersionId: string | null;
  onDownloadAnnotatedPdf: (version: {
    id: string;
    version_no: number;
    file_name: string;
    run_id?: string | null;
  }) => void;
  onSelectVersion: (versionId: string) => void;
  onOpenUpload: () => void;
  onSelectIssue: (issue: WorkspaceIssue) => void;
  onIssueCreated: (issue: WorkspaceIssue) => void;
  onNotify: (msg: string) => void;
}

export function AnnotatedPreviewView({
  workspace,
  selectedVersionId,
  versionDetail,
  loadingVersion,
  canUpload,
  issues,
  activeIssueId,
  issueAnchor,
  annotatedPageMode,
  onChangeAnnotatedPageMode,
  subMode,
  onChangeSubMode,
  downloadingAnnotatedVersionId,
  onDownloadAnnotatedPdf,
  onSelectVersion,
  onOpenUpload,
  onSelectIssue,
  onIssueCreated,
  onNotify,
}: AnnotatedPreviewViewProps) {
  const [previewBlob, setPreviewBlob] = useState<Blob | null>(null);
  const [previewFilename, setPreviewFilename] = useState<string | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [previewStatusText, setPreviewStatusText] = useState<string | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const isPdfVersion = versionDetail?.file_ext === 'pdf';
  const isProcessing =
    versionDetail?.analysis_status === 'pending' || versionDetail?.analysis_status === 'running';
  const isParseFailed =
    versionDetail?.analysis_status === 'failed' || versionDetail?.verdict === 'error';

  const canAnnotatePdf =
    Boolean(versionDetail) &&
    versionDetail?.file_ext === 'pdf' &&
    versionDetail?.analysis_status === 'completed' &&
    versionDetail?.run_id === versionDetail?.current_run_id;

  const humanCounts = useMemo(() => {
    if (!versionDetail) return { mentor: 0, student: 0, comments: 0 };
    let mentorCount = 0;
    let studentCount = 0;
    let commentCount = 0;
    for (const item of issues) {
      const anchoredHere = item.anchor?.version_id === versionDetail.id;
      const eventsHere = item.events.filter((e) => e.version_id === versionDetail.id);
      if (item.source === 'manual') {
        if (!anchoredHere && eventsHere.length === 0) continue;
        const isStu = item.anchor?.authored_by_role === 'student' || item.events[0]?.role === 'student';
        if (isStu) studentCount += 1;
        else mentorCount += 1;
      } else {
        commentCount += item.events.filter(
          (e) =>
            (e.action === 'comment' || e.action === 'request_review') &&
            e.message.trim().length > 0 &&
            (anchoredHere || e.version_id === versionDetail.id),
        ).length;
      }
    }
    return { mentor: mentorCount, student: studentCount, comments: commentCount };
  }, [issues, versionDetail]);

  // Switch to interactive rendered view automatically when locating an issue on this version
  useEffect(() => {
    if (issueAnchor && issueAnchor.version_id === versionDetail?.id) {
      onChangeSubMode('interactive');
    }
  }, [issueAnchor, versionDetail?.id, onChangeSubMode]);

  // Clear preview state on version/run/mode change without triggering any automatic network compilation.
  useEffect(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setLoadingPreview(false);
    setPreviewStatusText(null);
    setPreviewError(null);
    if (!versionDetail || subMode !== 'annotated_pdf') {
      setPreviewBlob(null);
      setPreviewFilename(null);
      return;
    }
    const cacheKey = `${workspace.id}:${versionDetail.id}:${versionDetail.run_id ?? ''}:${annotatedPageMode}`;
    const cached = PREVIEW_BLOB_CACHE.get(cacheKey);
    if (cached) {
      setPreviewBlob(cached.blob);
      setPreviewFilename(cached.filename);
    } else {
      setPreviewBlob(null);
      setPreviewFilename(null);
    }
  }, [subMode, workspace.id, versionDetail?.id, versionDetail?.run_id, annotatedPageMode]);

  // Abort any in-flight explicit export when unmounting
  useEffect(() => () => { abortRef.current?.abort(); }, []);

  async function handleGeneratePreview() {
    if (!versionDetail || versionDetail.analysis_status !== 'completed') return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    const cacheKey = `${workspace.id}:${versionDetail.id}:${versionDetail.run_id ?? ''}:${annotatedPageMode}`;
    setLoadingPreview(true);
    setPreviewStatusText('正在提交批注版 PDF 生成任务…');
    setPreviewError(null);

    try {
      const result = await apiV2.exportVersionAnnotatedPdf(workspace.id, versionDetail.id, {
        pageMode: annotatedPageMode,
        runId: versionDetail.run_id,
        signal: controller.signal,
        onStatus: (st) => {
          setPreviewStatusText(
            st === 'queued' ? '导出任务排队中（单并发保护）…' : '正在排版编译批注版 PDF…',
          );
        },
      });
      if (controller.signal.aborted) return;
      savePreviewCache(cacheKey, result);
      setPreviewBlob(result.blob);
      setPreviewFilename(result.filename);
    } catch (err) {
      if (controller.signal.aborted || (err instanceof DOMException && err.name === 'AbortError')) {
        return;
      }
      setPreviewError(err instanceof ApiError ? err.message : '生成批注版 PDF 预览失败');
    } finally {
      if (!controller.signal.aborted) {
        setLoadingPreview(false);
        setPreviewStatusText(null);
      }
    }
  }

  // Manage object URL lifecycle cleanly
  useEffect(() => {
    if (!previewBlob) {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(previewBlob);
    setPreviewUrl(url);
    return () => {
      URL.revokeObjectURL(url);
    };
  }, [previewBlob]);

  function handleInstantDownload() {
    if (!versionDetail) return;
    if (subMode === 'annotated_pdf' && previewBlob) {
      const stem = versionDetail.file_name.replace(/\.(docx|pdf)$/i, '');
      const resolvedName = previewFilename || `${stem}_v${versionDetail.version_no}_批注版.pdf`;
      triggerBlobDownload(previewBlob, resolvedName);
      onNotify(`已下载 v${versionDetail.version_no} 批注版 PDF`);
      return;
    }
    onDownloadAnnotatedPdf({
      id: versionDetail.id,
      version_no: versionDetail.version_no,
      file_name: versionDetail.file_name,
      run_id: versionDetail.run_id,
    });
  }

  if (workspace.versions.length === 0) {
    return (
      <div className="doc-page">
        <div className="empty-state">
          <p style={{ margin: '0 0 12px' }}>当前工作空间尚未上传论文稿件，上传并分析完成后即可预览和下载批注版 PDF。</p>
          {canUpload && (
            <button type="button" className="cta-primary cta-lg" onClick={onOpenUpload}>
              <Upload size={14} strokeWidth={1.65} aria-hidden="true" />
              <span>上传首版论文</span>
            </button>
          )}
        </div>
      </div>
    );
  }

  if (loadingVersion && !versionDetail) {
    return (
      <div className="doc-page">
        <div className="empty-state">正在加载论文版本信息…</div>
      </div>
    );
  }

  if (!versionDetail) {
    return (
      <div className="doc-page">
        <div className="empty-state">请在左侧版本链选择要预览的论文版本。</div>
      </div>
    );
  }

  const isDownloadingThis = downloadingAnnotatedVersionId === versionDetail.id;

  return (
    <div className="annotated-stage">
      <div className="annotated-stage-bar">
        <div className="annotated-stage-meta">
          <div className="annotated-stage-title">
            <FileText size={15} strokeWidth={1.7} aria-hidden="true" />
            <span className="mono">v{versionDetail.version_no}</span>
            <span className="annotated-stage-filename">{versionDetail.file_name}</span>
            <span className="annotated-ext-badge mono">{versionDetail.file_ext}</span>
          </div>
          <div className="annotated-stage-sub">
            {versionDetail.analysis_status === 'completed' ? (
              <>
                自动检测 {versionDetail.error_count} 错误 · {versionDetail.warning_count} 警告
                {humanCounts.mentor > 0 ? ` · ${humanCounts.mentor} 条导师批注` : ''}
                {humanCounts.student > 0 ? ` · ${humanCounts.student} 条学生提问` : ''}
                {humanCounts.comments > 0 ? ` · ${humanCounts.comments} 条协作讨论` : ''}
              </>
            ) : isProcessing ? (
              '正在后台解析与检测，完成后将自动生成批注版预览'
            ) : (
              '当前版本解析失败，无法生成批注版 PDF'
            )}
          </div>
        </div>

        <div className="annotated-stage-actions">
          {versionDetail.analysis_status === 'completed' && (
            <div className="annotated-mode-group" role="group" aria-label="批注预览模式">
              <button
                type="button"
                className="annotated-mode-btn"
                aria-pressed={subMode === 'annotated_pdf'}
                onClick={() => onChangeSubMode('annotated_pdf')}
              >
                批注版 PDF
              </button>
              <button
                type="button"
                className="annotated-mode-btn"
                aria-pressed={subMode === 'interactive'}
                onClick={() => onChangeSubMode('interactive')}
              >
                {canUpload ? '原文渲染页（+ 提问）' : '原文渲染页（+ 批注）'}
              </button>
            </div>
          )}

          {subMode === 'annotated_pdf' && (
            <div className="annotated-mode-group" role="group" aria-label="批注版导出范围">
              <button
                type="button"
                className="annotated-mode-btn"
                aria-pressed={annotatedPageMode === 'issues_only'}
                disabled={loadingPreview}
                onClick={() => onChangeAnnotatedPageMode('issues_only')}
              >
                仅批注页
              </button>
              <button
                type="button"
                className="annotated-mode-btn"
                aria-pressed={annotatedPageMode === 'full'}
                disabled={loadingPreview}
                onClick={() => onChangeAnnotatedPageMode('full')}
              >
                完整全文
              </button>
            </div>
          )}

          {subMode === 'annotated_pdf' && versionDetail.analysis_status === 'completed' && (
            <button
              type="button"
              className="icon-btn"
              aria-label="重新生成批注版预览"
              title="重新生成批注版预览"
              disabled={loadingPreview}
              onClick={handleGeneratePreview}
            >
              <RefreshCw
                size={14}
                strokeWidth={1.7}
                className={loadingPreview ? 'spin-icon' : undefined}
                aria-hidden="true"
              />
            </button>
          )}

          <button
            type="button"
            className="cta-accent"
            disabled={
              versionDetail.analysis_status !== 'completed' ||
              isDownloadingThis ||
              (subMode === 'annotated_pdf' && loadingPreview)
            }
            onClick={handleInstantDownload}
          >
            {isDownloadingThis ? (
              <Loader2 size={14} strokeWidth={1.9} className="spin-icon" aria-hidden="true" />
            ) : (
              <Download size={14} strokeWidth={1.9} aria-hidden="true" />
            )}
            <span>
              {isDownloadingThis
                ? `正在下载 v${versionDetail.version_no}…`
                : `下载 v${versionDetail.version_no} 批注版 PDF`}
            </span>
          </button>
        </div>
      </div>

      {isProcessing ? (
        <div className="annotated-stage-empty" role="status">
          <Loader2 size={20} strokeWidth={1.75} className="spin-icon" aria-hidden="true" />
          <div>
            正在解析与检测 <strong className="mono">v{versionDetail.version_no}</strong>，分析完成后将自动生成批注版 PDF 预览…
          </div>
        </div>
      ) : isParseFailed ? (
        <div className="doc-page">
          <div className="fault-banner" role="alert">
            <div>
              <div className="fault-banner-title">
                <AlertTriangle size={14} style={{ display: 'inline', verticalAlign: '-2px', marginRight: 5 }} />
                当前版本文档解析失败，无法生成批注版预览
              </div>
              <div>{versionDetail.parse_error || '文件可能损坏或格式不受支持，请检查后重新上传。'}</div>
            </div>
            {workspace.latest_valid_version_id &&
              workspace.latest_valid_version_id !== selectedVersionId && (
                <button
                  type="button"
                  className="btn-subtle"
                  onClick={() => onSelectVersion(workspace.latest_valid_version_id!)}
                >
                  切回上一有效版本
                </button>
              )}
          </div>
        </div>
      ) : subMode === 'interactive' ? (
        isPdfVersion ? (
          <div className="annotated-interactive-wrap scroller">
            <Suspense fallback={<div className="empty-state">正在加载原文渲染页…</div>}>
              <PdfAnnotationCanvas
                workspaceId={workspace.id}
                version={versionDetail}
                issues={issues}
                canAnnotate={canAnnotatePdf}
                actorRole={canUpload ? 'student' : 'mentor'}
                activeIssueId={activeIssueId}
                focusAnchor={issueAnchor}
                onSelectIssue={onSelectIssue}
                onIssueCreated={onIssueCreated}
                onNotify={onNotify}
              />
            </Suspense>
          </div>
        ) : (
          <div className="annotated-interactive-wrap scroller">
            <div className="annotated-doc-stage">
              <StructuredDocumentCanvas
                workspaceId={workspace.id}
                selectedVersionId={selectedVersionId}
                versionDetail={versionDetail}
                actorRole={canUpload ? 'student' : 'mentor'}
                issues={issues}
                issueAnchor={issueAnchor}
                showAnnotationHint
                onSelectIssue={onSelectIssue}
                onIssueCreated={onIssueCreated}
                onNotify={onNotify}
              />
            </div>
          </div>
        )
      ) : loadingPreview ? (
        <div className="annotated-stage-empty" role="status">
          <Loader2 size={22} strokeWidth={1.75} className="spin-icon" aria-hidden="true" />
          <div>
            {previewStatusText || (
              <>
                正在排版生成 <strong className="mono">v{versionDetail.version_no}</strong> 批注版 PDF 预览
                {versionDetail.file_ext === 'docx' ? '（DOCX 首次渲染约需数秒）' : ''}…
              </>
            )}
          </div>
        </div>
      ) : previewError ? (
        <div className="doc-page">
          <div className="fault-banner" role="alert">
            <div>
              <div className="fault-banner-title">批注版 PDF 预览生成失败</div>
              <div>{previewError}</div>
            </div>
            <button
              type="button"
              className="btn-subtle"
              onClick={handleGeneratePreview}
            >
              重试生成
            </button>
          </div>
        </div>
      ) : previewUrl ? (
        <div className="annotated-frame-wrap">
          <iframe
            className="annotated-pdf-frame"
            src={previewUrl}
            title={`v${versionDetail.version_no} 批注版 PDF 预览`}
          />
        </div>
      ) : (
        <div className="annotated-stage-empty">
          <FileText size={24} strokeWidth={1.6} aria-hidden="true" />
          <div>
            批注版 PDF 按需生成（含自动检测、导师批注与学生提问），不会在讨论更新时自动重编。
          </div>
          <div className="annotated-stage-actions">
            <button
              type="button"
              className="cta-primary"
              onClick={handleGeneratePreview}
            >
              <RefreshCw size={14} strokeWidth={1.75} aria-hidden="true" />
              <span>生成 v{versionDetail.version_no} 批注版 PDF 预览</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
