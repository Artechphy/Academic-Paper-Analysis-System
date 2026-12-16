import { IssuePanel, type DiscussionProps } from './IssuePanel';
import { SubmissionHistorySection } from './SubmissionPanel';
import { MaterialButton } from './TaskMaterials';
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react';

const PdfAnnotationCanvas = lazy(() =>
  import('./PdfAnnotationCanvas').then((mod) => ({ default: mod.PdfAnnotationCanvas })),
);
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  FileText,
  Image as ImageIcon,
  Loader2,
  Send,
  ShieldCheck,
  Table2,
  Upload,
  Wand2,
} from 'lucide-react';
import { apiV2 } from '../api/v2';
import type {
  FinalReview,
  FormalSubmission,
  IssueAnchor,
  RealtimeConnectionState,
  RenderBlock,
  RenderBlockKind,
  RenderBlocksPage,
  RenderTableCell,
  RenderImage,
  SpecSnapshot,
  VersionDetail,
  WorkspaceIssue,
  WorkspaceSummary,
} from '../types/v2';

interface WorkspaceReaderViewProps {
  issueAnchor: IssueAnchor | null;
  onDraft: (index: number) => void;
  issues: WorkspaceIssue[];
  activeIssueId: string | null;
  onSelectIssue: (issue: WorkspaceIssue) => void;
  onIssueCreated: (issue: WorkspaceIssue) => void;
  workspace: WorkspaceSummary;
  snapshot: SpecSnapshot | null;
  selectedVersionId: string | null;
  versionDetail: VersionDetail | null;
  loadingVersion: boolean;
  realtimeState?: RealtimeConnectionState;
  canUpload: boolean;
  submissions: FormalSubmission[];
  workspaceReviews: FinalReview[];
  onOpenSubmit: () => void;
  onOpenSpecDiff: () => void;
  onOpenDocxAssistant: () => void;
  onNotify: (msg: string) => void;
  onSelectRun: (runId: string | null) => void;
  onRejudge: (versionId: string) => void;
  onSelectVersion: (versionId: string) => void;
  onOpenUpload: () => void;
  onReanalyze: (versionId: string) => void;
  reanalyzing: boolean;
  activeViolationId: string | null;
  onSelectViolation: (violationId: string | null) => void;
}

const VERDICT_LABEL: Record<string, string> = {
  pass: '自动检测通过（辅助）',
  fail: '存在待修格式项（辅助）',
  error: '文档解析失败',
};

const ASSET_BLOB_CACHE = new Map<string, Blob>();
const MAX_ASSET_CACHE = 200;
const MAX_ASSET_CONCURRENCY = 6;
let activeAssetFetches = 0;
const assetWaitQueue: Array<() => void> = [];

function scheduleAssetFetch(
  workspaceId: string,
  versionId: string,
  sha256: string,
  signal: AbortSignal,
): Promise<Blob> {
  const key = `${workspaceId}:${versionId}:${sha256}`;
  const cached = ASSET_BLOB_CACHE.get(key);
  if (cached) {
    // Refresh LRU position
    ASSET_BLOB_CACHE.delete(key);
    ASSET_BLOB_CACHE.set(key, cached);
    return Promise.resolve(cached);
  }
  return new Promise<Blob>((resolve, reject) => {
    if (signal.aborted) {
      reject(new DOMException('Aborted', 'AbortError'));
      return;
    }
    const run = () => {
      if (signal.aborted) {
        reject(new DOMException('Aborted', 'AbortError'));
        return;
      }
      activeAssetFetches += 1;
      apiV2
        .fetchVersionAsset(workspaceId, versionId, sha256, signal)
        .then((blob) => {
          if (ASSET_BLOB_CACHE.size >= MAX_ASSET_CACHE) {
            const oldest = ASSET_BLOB_CACHE.keys().next().value;
            if (oldest !== undefined) ASSET_BLOB_CACHE.delete(oldest);
          }
          ASSET_BLOB_CACHE.set(key, blob);
          resolve(blob);
        })
        .catch(reject)
        .finally(() => {
          activeAssetFetches = Math.max(0, activeAssetFetches - 1);
          const next = assetWaitQueue.shift();
          if (next) next();
        });
    };
    if (activeAssetFetches < MAX_ASSET_CONCURRENCY) {
      run();
    } else {
      const queuedTask = () => {
        signal.removeEventListener('abort', onAbort);
        run();
      };
      const onAbort = () => {
        const idx = assetWaitQueue.indexOf(queuedTask);
        if (idx >= 0) assetWaitQueue.splice(idx, 1);
        reject(new DOMException('Aborted', 'AbortError'));
      };
      signal.addEventListener('abort', onAbort, { once: true });
      assetWaitQueue.push(queuedTask);
    }
  });
}

function AuthenticatedAssetImage({
  workspaceId,
  versionId,
  sha256,
  alt,
  width,
  height,
  priority = false,
}: {
  workspaceId: string;
  versionId: string;
  sha256: string;
  alt: string;
  width?: number;
  height?: number;
  priority?: boolean;
}) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [nearViewport, setNearViewport] = useState(priority);
  const holderRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (priority || nearViewport) return;
    const node = holderRef.current;
    if (!node || typeof IntersectionObserver === 'undefined') {
      setNearViewport(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setNearViewport(true);
          observer.disconnect();
        }
      },
      { rootMargin: '300px 0px' },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [priority, nearViewport, workspaceId, versionId, sha256]);

  useEffect(() => {
    setSrc(null);
    setFailed(false);
    setNearViewport(priority);
  }, [workspaceId, versionId, sha256, priority]);

  useEffect(() => {
    if (!nearViewport) return;
    let active = true;
    let objectUrl: string | null = null;
    const controller = new AbortController();

    scheduleAssetFetch(workspaceId, versionId, sha256, controller.signal)
      .then((blob) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
      })
      .catch((err) => {
        if (!active || (err instanceof DOMException && err.name === 'AbortError')) return;
        setFailed(true);
      });

    return () => {
      active = false;
      controller.abort();
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [nearViewport, workspaceId, versionId, sha256]);

  if (failed) {
    return <div className="doc-asset-fallback">图表资产暂无法加载</div>;
  }

  if (!src) {
    return (
      <div
        ref={holderRef}
        className="doc-asset-skeleton"
        style={width && height ? { aspectRatio: `${width} / ${height}` } : undefined}
        aria-busy="true"
      >
        <Loader2 size={14} />
        <span>正在加载图表…</span>
      </div>
    );
  }

  return (
    <img
      src={src}
      alt={alt}
      width={width}
      height={height}
      className="doc-asset-img"
      decoding="async"
      loading={priority ? undefined : 'lazy'}
    />
  );
}

function ImageList({ images, workspaceId, versionId, alt, priority }: {
  images: RenderImage[];
  workspaceId: string;
  versionId: string;
  alt: string;
  priority?: boolean;
}) {
  return (
    <div className="doc-images">
      {images.map((image, index) => (
        <div key={image.occurrence_id ?? index}>
          {image.asset_sha256 ? (
            <AuthenticatedAssetImage
              workspaceId={workspaceId}
              versionId={versionId}
              sha256={image.asset_sha256}
              alt={images.length > 1 ? `${alt} · ${index + 1}` : alt}
              width={image.asset_width}
              height={image.asset_height}
              priority={priority}
            />
          ) : null}
          {(image.fallback_reason || !image.asset_sha256) && (
            <div className="doc-asset-fallback">{image.fallback_reason || '未能生成预览，请查看原件'}</div>
          )}
        </div>
      ))}
    </div>
  );
}

function CellImages({ images, workspaceId, versionId }: {
  images?: RenderImage[];
  workspaceId: string;
  versionId: string;
}) {
  return images?.length ? <ImageList {...{ workspaceId, versionId, images }} alt="表内插图" /> : null;
}

function TableGrid({ rows, workspaceId, versionId, caption, below }: {
  rows: RenderTableCell[][];
  workspaceId: string;
  versionId: string;
  caption?: string | null;
  below?: boolean;
}) {
  const ids = { workspaceId, versionId };
  // A merged cell cannot cross the HTML thead/tbody boundary.
  let headerCount = 0;
  while (headerCount < rows.length && rows[headerCount].length &&
         rows[headerCount].every(c => c.is_header)) headerCount++;
  if (!headerCount && rows.length > 1) headerCount = 1;
  if (rows.slice(0, headerCount).some((row, i) => row.some(c => i + c.rowspan > headerCount))) {
    headerCount = 0;
  }
  const renderRow = (row: RenderTableCell[], index: number) => (
    <tr key={index}>
      {row.map(cell => {
        const Tag = cell.is_header || cell.row_index < headerCount ? 'th' : 'td';
        return (
          <Tag key={cell.col_index} rowSpan={cell.rowspan} colSpan={cell.colspan}>
            {cell.content ? cell.content.map((part, i) => (
              'rows' in part
                ? <TableGrid key={i} rows={part.rows} {...ids} />
                : <div key={i}>{part.text}<CellImages images={part.images} {...ids} /></div>
            )) : <>{cell.text}<CellImages images={cell.images} {...ids} /></>}
          </Tag>
        );
      })}
    </tr>
  );
  return (
    <table className="academic-table">
      {caption && <caption style={{ captionSide: below ? 'bottom' : 'top' }}>{caption}</caption>}
      {headerCount > 0 && <thead>{rows.slice(0, headerCount).map(renderRow)}</thead>}
      <tbody>{rows.slice(headerCount).map(renderRow)}</tbody>
    </table>
  );
}

function AcademicTableBlock({
  block,
  workspaceId,
  versionId,
  hasIssue,
  isActive,
  linkedCount,
  onClick,
}: {
  block: RenderBlock;
  workspaceId: string;
  versionId: string;
  hasIssue: boolean;
  isActive: boolean;
  linkedCount: number;
  onClick?: () => void;
}) {
  const table = block.table;
  const rows = table?.rows ?? [];

  if (rows.length === 0 && table?.asset_sha256) {
    return (
      <figure
        className="doc-figure"
        data-has-issue={hasIssue ? 'true' : undefined}
        data-active={isActive ? 'true' : undefined}
        onClick={onClick}
      >
        {block.caption && <figcaption className="doc-caption">{block.caption}</figcaption>}
        <AuthenticatedAssetImage
          workspaceId={workspaceId}
          versionId={versionId}
          sha256={table.asset_sha256}
          alt={block.caption || '论文表格原样裁剪图'}
          width={table.asset_width}
          height={table.asset_height}
        />
        <div className="doc-figure-meta mono">
          <span>表格原样保真裁剪</span>
          {block.page_no ? <span>· P{block.page_no}</span> : null}
          {hasIssue ? <span>· {linkedCount} 项格式提示</span> : null}
        </div>
      </figure>
    );
  }

  return (
    <div
      className="doc-table-block"
      data-has-issue={hasIssue ? 'true' : undefined}
      data-active={isActive ? 'true' : undefined}
      onClick={onClick}
    >
      {table?.fallback_reason && <div className="doc-asset-fallback">{table.fallback_reason}</div>}
      <div
        className="doc-table-wrap scroller"
        tabIndex={0}
        role="region"
        aria-label={block.caption || '论文表格'}
      >
        <TableGrid rows={rows} workspaceId={workspaceId} versionId={versionId}
          caption={block.caption} below={table?.caption_position === 'below'} />
      </div>
      <div className="doc-figure-meta mono">
        <span>
          {table?.row_count ?? rows.length} 行 × {table?.col_count ?? 0} 列
        </span>
        {block.page_no ? <span>· P{block.page_no}</span> : null}
        {hasIssue ? <span>· {linkedCount} 项格式提示</span> : null}
      </div>
    </div>
  );
}

export function WorkspaceReaderView({
  workspace,
  snapshot,
  selectedVersionId,
  versionDetail,
  loadingVersion,
  realtimeState = 'connecting',
  canUpload,
  submissions,
  workspaceReviews,
  onOpenSubmit,
  onOpenSpecDiff,
  onOpenDocxAssistant,
  onNotify,
  onSelectRun,
  onRejudge,
  onSelectVersion,
  onOpenUpload,
  onReanalyze,
  reanalyzing,
  activeViolationId,
  onSelectViolation,
  issueAnchor,
  onDraft,
  issues,
  activeIssueId,
  onSelectIssue,
  onIssueCreated,
}: WorkspaceReaderViewProps) {
  const paraRefs = useRef<Record<number, HTMLDivElement | null>>({});
  const [readerMode, setReaderMode] = useState<'structured' | 'pdf'>('structured');
  const [kindFilter, setKindFilter] = useState<'all' | RenderBlockKind>('all');
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [blocksPage, setBlocksPage] = useState<RenderBlocksPage | null>(null);
  const [loadingBlocks, setLoadingBlocks] = useState(false);
  const [blocksError, setBlocksError] = useState<string | null>(null);

  const isPdfVersion = versionDetail?.file_ext === 'pdf';
  const canAnnotatePdf =
    !canUpload &&
    Boolean(versionDetail) &&
    versionDetail?.file_ext === 'pdf' &&
    versionDetail?.analysis_status === 'completed' &&
    versionDetail?.run_id === versionDetail?.current_run_id;

  useEffect(() => {
    if (!isPdfVersion) {
      setReaderMode('structured');
    }
  }, [isPdfVersion, versionDetail?.id]);

  useEffect(() => {
    if (
      isPdfVersion &&
      issueAnchor &&
      issueAnchor.version_id === versionDetail?.id &&
      issueAnchor.anchor_kind === 'pdf_bbox'
    ) {
      setReaderMode('pdf');
    }
  }, [isPdfVersion, issueAnchor, versionDetail?.id]);

  function questionButton(index?: number | null) {
    if (canUpload || index == null || !versionDetail || versionDetail.run_id !== versionDetail.current_run_id) return null;
    return <button type="button" className="paragraph-question" aria-label={`针对第 ${index + 1} 段提问`}
      onClick={e => { e.stopPropagation(); onDraft(index); }}>提问</button>;
  }

  const selectedRun = versionDetail?.runs.find((run) => run.id === versionDetail.run_id);
  const basis = selectedRun ?? snapshot;
  const renderSummary = versionDetail?.render_summary ?? null;
  const availablePages = useMemo(() => renderSummary?.pages ?? [], [renderSummary]);
  const hasPolymorphicRender = Boolean(
    versionDetail &&
      renderSummary &&
      (renderSummary.render_doc_id || (renderSummary.pages?.length ?? 0) > 0),
  );

  useEffect(() => {
    setKindFilter('all');
    setCurrentPage(renderSummary?.pages?.[0] ?? 1);
    setBlocksPage(null);
    setBlocksError(null);
  }, [versionDetail?.id, renderSummary?.render_doc_id]);

  const activeViolation = useMemo(() => {
    if (!activeViolationId || !versionDetail) return null;
    return versionDetail.violations.find((v) => v.id === activeViolationId) ?? null;
  }, [activeViolationId, versionDetail]);

  const location = issueAnchor && issueAnchor.version_id === versionDetail?.id && issueAnchor.run_id === versionDetail.run_id
    ? issueAnchor : null;
  const activeParagraphIndex =
    typeof activeViolation?.location?.paragraph_index === 'number'
      ? activeViolation.location.paragraph_index
      : location?.paragraph_index ?? null;

  useEffect(() => {
    if (!hasPolymorphicRender || (!activeViolation && !location)) return;
    const target = (activeParagraphIndex !== null ? renderSummary?.paragraph_pages?.[activeParagraphIndex] : null)
      ?? activeViolation?.location.page ?? location?.page;
    setKindFilter('all');
    if (target && availablePages.includes(target)) setCurrentPage(target);
  }, [location, activeViolation, activeParagraphIndex, availablePages, hasPolymorphicRender, renderSummary]);

  useEffect(() => {
    if (!hasPolymorphicRender || !versionDetail || versionDetail.id !== selectedVersionId) return;
    const controller = new AbortController();
    const { signal } = controller;
    setBlocksPage(null);
    setLoadingBlocks(true);
    setBlocksError(null);
    const params = kindFilter === 'all' ? { page: currentPage } : { kind: kindFilter };
    const versionId = versionDetail.id;
    async function loadBlocks() {
      const items: RenderBlock[] = [];
      while (!signal.aborted) {
        const batch = await apiV2.listVersionBlocks(
          workspace.id, versionId, { ...params, offset: items.length, limit: 300 }, signal,
        );
        if (signal.aborted) return;
        items.push(...batch.items);
        if (items.length >= batch.total) {
          setBlocksPage({ ...batch, items });
          return;
        }
        if (!batch.items.length) throw new Error('文档块不完整，请刷新后重试');
      }
    }
    loadBlocks()
      .catch((err) => {
        if (!signal.aborted) setBlocksError(err instanceof Error ? err.message : '渲染块加载失败');
      })
      .finally(() => {
        if (!signal.aborted) setLoadingBlocks(false);
      });
    return () => controller.abort();
  }, [hasPolymorphicRender, workspace.id, selectedVersionId, versionDetail?.id, renderSummary?.render_doc_id, kindFilter, currentPage]);

  const violationsByParagraph = useMemo(() => {
    const map = new Map<number, string[]>();
    for (const v of versionDetail?.violations ?? []) {
      const idx = v.location?.paragraph_index;
      if (typeof idx === 'number') {
        const list = map.get(idx) ?? [];
        list.push(v.id);
        map.set(idx, list);
      }
    }
    return map;
  }, [versionDetail]);

  useEffect(() => {
    if (activeParagraphIndex !== null) {
      const node = paraRefs.current[activeParagraphIndex];
      node?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, [activeParagraphIndex, blocksPage, location]);

  const isProcessing =
    versionDetail?.analysis_status === 'pending' || versionDetail?.analysis_status === 'running';
  const isParseFailed =
    versionDetail?.analysis_status === 'failed' || versionDetail?.verdict === 'error';

  const blockCounts = renderSummary?.block_counts ?? {};
  const figureCount = blockCounts.figure ?? 0;
  const tableCount = blockCounts.table ?? 0;
  const formulaCount = blockCounts.formula ?? 0;

  const flow = renderSummary?.pagination_source === 'flow';
  const currentPagePos = availablePages.indexOf(currentPage);
  const canPrevPage = kindFilter === 'all' && currentPagePos > 0;
  const canNextPage =
    kindFilter === 'all' && currentPagePos >= 0 && currentPagePos < availablePages.length - 1;

  const renderBlockItem = (source: RenderBlock, idx: number) => {
    const block = flow ? { ...source, page_no: null } : source;
    const detail = block.figure ?? block.table;
    const indices = new Set(
      [block.paragraph_index, detail?.caption_paragraph_index, ...(detail?.paragraph_indices ?? [])]
        .filter((index): index is number => typeof index === 'number'),
    );
    const linkedIds = [...new Set([...indices].flatMap(i => violationsByParagraph.get(i) ?? []))];
    const hasIssue = linkedIds.length > 0;
    const isActive = activeParagraphIndex !== null && indices.has(activeParagraphIndex);
    const deferredClass = idx >= 12 ? ' doc-block-deferred' : '';
    const onSelect = hasIssue
      ? () => onSelectViolation(isActive ? null : linkedIds[0])
      : undefined;

    const attachRef = (el: HTMLDivElement | null) => {
      indices.forEach(index => { paraRefs.current[index] = el; });
    };

    if (block.kind === 'table' && versionDetail) {
      return (
        <div key={block.block_id} ref={attachRef} className={deferredClass.trim() || undefined}>
          <AcademicTableBlock
            block={block}
            workspaceId={workspace.id}
            versionId={versionDetail.id}
            hasIssue={hasIssue}
            isActive={isActive}
            linkedCount={linkedIds.length}
            onClick={onSelect}
          />
        </div>
      );
    }

    if (block.kind === 'figure' && versionDetail) {
      const fig = block.figure;
      return (
        <div key={block.block_id} ref={attachRef} className={deferredClass.trim() || undefined}>
          <figure
            className="doc-figure"
            data-has-issue={hasIssue ? 'true' : undefined}
            data-active={isActive ? 'true' : undefined}
            onClick={onSelect}
          >
            {block.caption && fig?.caption_position === 'above' && (
              <figcaption className="doc-caption">{block.caption}</figcaption>
            )}
            <ImageList
              workspaceId={workspace.id}
              versionId={versionDetail.id}
              images={fig?.members?.length ? fig.members : [fig ?? {}]}
              alt={block.caption || '论文插图'}
              priority={idx < 2}
            />
            {block.caption && fig?.caption_position !== 'above' && (
              <figcaption className="doc-caption">{block.caption}</figcaption>
            )}
            <div className="doc-figure-meta mono">
              <span>{fig?.source_type === 'chart' ? '原生图表' : fig?.source_type === 'vector' ? '矢量插图' : '论文插图'}</span>
              {fig?.association_status === 'ambiguous' && <span>· 请核对分组或位置</span>}
              {block.page_no ? <span>· P{block.page_no}</span> : null}
              {hasIssue ? <span>· {linkedIds.length} 项格式提示</span> : null}
            </div>
          </figure>
        </div>
      );
    }

    if (block.kind === 'formula' && versionDetail) {
      const formula = block.formula;
      return (
        <div
          key={block.block_id}
          ref={attachRef}
          className={`doc-formula${deferredClass}`}
          data-has-issue={hasIssue ? 'true' : undefined}
          data-active={isActive ? 'true' : undefined}
          onClick={onSelect}
        >
          <div className="doc-formula-body">
            {formula?.asset_sha256 ? (
              <AuthenticatedAssetImage
                workspaceId={workspace.id}
                versionId={versionDetail.id}
                sha256={formula.asset_sha256}
                alt={block.text || '数学公式'}
                width={formula.asset_width}
                height={formula.asset_height}
              />
            ) : (
              <span className="mono">{block.text}</span>
            )}
          </div>
          {formula?.number && <span className="doc-formula-num mono">{formula.number}</span>}
        </div>
      );
    }

    return (
      <div
        key={block.block_id}
        ref={attachRef}
        className={`doc-para${deferredClass}`}
        data-heading={
          block.is_heading ? String(Math.min(block.heading_level ?? 1, 2)) : undefined
        }
        data-has-issue={hasIssue ? 'true' : undefined}
        data-active={isActive ? 'true' : undefined}
        onClick={onSelect}
      >
        <span>{block.text}</span>
        {questionButton(block.paragraph_index)}
        {hasIssue && (
          <span className="doc-para-meta">
            {linkedIds.length} 项格式提示
            {block.page_no ? ` · P${block.page_no}` : ''}
          </span>
        )}
      </div>
    );
  };

  return (
    <div className="doc-page">
      <header className="doc-header">
        <div className="doc-eyebrow">
          <span>{workspace.task_title}</span>
          <MaterialButton taskId={workspace.task_id} role={canUpload ? 'student' : 'mentor'} />
          <span>·</span>
          <span>作者：{workspace.student_name}</span>
          {versionDetail && (
            <>
              <span>·</span>
              <span className="mono">v{versionDetail.version_no}</span>
            </>
          )}
          <span>·</span>
          <span
            className="status-inline"
            data-realtime-state={realtimeState}
            data-tone={
              realtimeState === 'live'
                ? 'ok'
                : realtimeState === 'reconnecting'
                  ? 'warn'
                  : realtimeState === 'error'
                    ? 'danger'
                    : 'muted'
            }
          >
            <span
              className="status-dot"
              data-tone={
                realtimeState === 'live'
                  ? 'ok'
                  : realtimeState === 'reconnecting'
                    ? 'warn'
                    : realtimeState === 'error'
                      ? 'danger'
                      : 'muted'
              }
            />
            {realtimeState === 'live'
              ? '已实时同步'
              : realtimeState === 'reconnecting'
                ? '重连同步中…'
                : realtimeState === 'error'
                  ? '实时同步未连接'
                  : '连接实时通道…'}
          </span>
        </div>
        <h1 className="doc-title">
          {versionDetail?.file_name || `${workspace.task_title} · 个人论文工作空间`}
        </h1>

        <div className="prop-sheet">
          <div className="prop-row">
            <span className="prop-key">
              <ShieldCheck size={13} strokeWidth={1.65} />
              规范快照
            </span>
            <span className="prop-val">
              {basis ? (
                <>
                  <span>{basis.name}</span>
                  <span className="mono">({basis.sha256.slice(0, 8)})</span>
                </>
              ) : (
                '已冻结任务规范'
              )}
            </span>
          </div>

          <div className="prop-row">
            <span className="prop-key">
              <FileText size={13} strokeWidth={1.65} />
              版本记录
            </span>
            <span className="prop-val mono">
              共 {workspace.versions.length} 版
              {flow ? ' · 按文档顺序' : renderSummary?.page_count ? ` · ${renderSummary.page_count} 页` : ''}
              {figureCount > 0 || tableCount > 0
                ? ` · ${figureCount} 图 ${tableCount} 表`
                : ''}
            </span>
          </div>

          {versionDetail && versionDetail.runs.length > 1 && (
            <div className="prop-row">
              <label className="prop-key" htmlFor="analysis-history">检测记录</label>
              <select id="analysis-history" className="form-input" value={versionDetail.run_id ?? ''}
                onChange={(e) => onSelectRun(e.target.value === versionDetail.current_run_id ? null : e.target.value)}>
                {versionDetail.runs.map((run) => (
                  <option key={run.id} value={run.id}>
                    {run.id === versionDetail.current_run_id ? '当前' : '历史'} · {run.sha256.slice(0, 8)} · {new Date(run.checked_at).toLocaleString()}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="prop-row">
            <span className="prop-key">自动检测</span>
            <span className="prop-val">
              {isProcessing ? (
                <span className="status-inline">
                  <Loader2 size={12} /> 正在后台分析…
                </span>
              ) : isParseFailed ? (
                <span className="status-inline" data-tone="danger">
                  <span className="status-dot" data-tone="danger" />
                  解析失败
                </span>
              ) : versionDetail?.verdict === 'pass' ? (
                <span className="status-inline" data-tone="ok">
                  <span className="status-dot" data-tone="ok" />
                  {VERDICT_LABEL.pass}
                </span>
              ) : versionDetail?.verdict === 'fail' ? (
                <span className="status-inline" data-tone="warn">
                  <span className="status-dot" data-tone="warn" />
                  {versionDetail.error_count} 错误 · {versionDetail.warning_count} 警告（辅助）
                </span>
              ) : (
                <span className="status-inline">尚未上传版本</span>
              )}
            </span>
          </div>

          <div className="prop-row">
            <span className="prop-key">导师终评</span>
            <span className="prop-val prop-val-inline">
              {(() => {
                const latestPublished = workspaceReviews.find((r) => r.status === 'submitted');
                const latestSub = submissions[0];
                if (latestPublished && (!latestSub || latestPublished.submission_id === latestSub.id)) {
                  const tone =
                    latestPublished.verdict === 'approved'
                      ? 'ok'
                      : latestPublished.verdict === 'revision_requested'
                        ? 'warn'
                        : 'danger';
                  const text =
                    latestPublished.verdict === 'approved'
                      ? '终评通过'
                      : latestPublished.verdict === 'revision_requested'
                        ? '退回修改（可重新正式提交）'
                        : '终评不通过';
                  return (
                    <span className="status-inline" data-tone={tone}>
                      <span className="status-dot" data-tone={tone} />
                      {text}
                      {latestPublished.weighted_score !== null ? ` · ${latestPublished.weighted_score} 分` : ''}
                    </span>
                  );
                }
                if (latestSub) {
                  return (
                    <span className="status-inline" data-tone="auto">
                      <span className="status-dot" data-tone="auto" />
                      已正式提交（#{latestSub.sequence} · 待导师终评）
                    </span>
                  );
                }
                return (
                  <span className="status-inline">
                    <span className="status-dot" data-tone="muted" />
                    草稿阶段（未正式提交）
                  </span>
                );
              })()}
              {canUpload &&
                versionDetail &&
                versionDetail.analysis_status === 'completed' &&
                workspace.status !== 'reviewed' && (
                  <button type="button" className="btn-subtle" onClick={onOpenSubmit}>
                    <Send size={12} strokeWidth={1.65} />
                    <span>{submissions.length > 0 ? '重新正式提交' : '正式提交定稿'}</span>
                  </button>
                )}
              {canUpload &&
                versionDetail &&
                versionDetail.file_ext === 'docx' &&
                versionDetail.analysis_status === 'completed' && (
                  <button type="button" className="btn-subtle" onClick={onOpenDocxAssistant}>
                    <Wand2 size={12} strokeWidth={1.65} />
                    <span>DOCX 辅助修订</span>
                  </button>
                )}
            </span>
          </div>
        </div>
      </header>

      <SubmissionHistorySection
        workspaceId={workspace.id}
        submissions={submissions}
        reviews={workspaceReviews}
        onNotify={onNotify}
      />

      {isProcessing && (
        <div className="info-banner" role="status">
          <span>
            正在按已冻结的规范快照异步解析与检测 <strong className="mono">v{versionDetail?.version_no}</strong>
            ，页面将自动刷新结果。
          </span>
        </div>
      )}

      {isParseFailed && (
        <div className="fault-banner" role="alert">
          <div>
            <div className="fault-banner-title">
              <AlertTriangle size={14} style={{ display: 'inline', verticalAlign: '-2px', marginRight: 5 }} />
              当前版本文档解析失败（未覆盖先前有效版本）
            </div>
            <div>{versionDetail?.parse_error || '文件可能损坏或格式不受支持，请检查后重新上传。'}</div>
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
      )}

      {canUpload && versionDetail && versionDetail.id === workspace.latest_valid_version_id &&
        (workspace.status === 'in_progress' || workspace.status === 'revision_requested') &&
        versionDetail.run_id === versionDetail.current_run_id &&
        workspace.active_spec_snapshot_id && workspace.active_spec_snapshot_id !== versionDetail.spec_snapshot_id && (
          <div className="doc-pager" role="status">
            <span>规范已更新：可查看变更差异，或复用已有解析快照免重传重判（不新增版本，保留历史记录）。</span>
            <div className="action-row-ops">
              <button type="button" className="btn-subtle" onClick={onOpenSpecDiff}>
                查看变更
              </button>
              <button type="button" className="btn-subtle" disabled={reanalyzing}
                onClick={() => onRejudge(versionDetail.id)}>按新规范免重传重判</button>
            </div>
          </div>
        )}

      {canUpload && versionDetail?.file_ext === 'docx' && !isProcessing &&
        selectedVersionId === versionDetail.id &&
        (!renderSummary?.pagination_source || isParseFailed) && (
          <div className="doc-pager">
            <span>可按当前任务规范重新分析 v{versionDetail.version_no} 原件，保留历史记录。</span>
            <button type="button" className="btn-subtle" disabled={reanalyzing}
              onClick={() => onReanalyze(versionDetail.id)}>
              {reanalyzing ? '正在创建版本…' : '重新分析并生成新版本'}
            </button>
          </div>
        )}

      {workspace.versions.length === 0 ? (
        <div className="empty-state">
          <p style={{ margin: '0 0 12px' }}>当前工作空间尚未上传论文稿件，支持 .docx 与 .pdf 格式。</p>
          {canUpload && (
            <button type="button" className="cta-primary cta-lg" onClick={onOpenUpload}>
              <Upload size={14} strokeWidth={1.65} />
              <span>上传首版论文</span>
            </button>
          )}
        </div>
      ) : loadingVersion && !versionDetail ? (
        <div className="empty-state">正在加载论文结构化正文与分析结果…</div>
      ) : versionDetail && !isParseFailed && isPdfVersion && readerMode === 'pdf' ? (
        <>
          <div className="doc-pager" role="navigation" aria-label="论文阅读模式切换">
            <div className="doc-pager-filters">
              <button
                type="button"
                className="btn-subtle"
                aria-pressed={false}
                onClick={() => setReaderMode('structured')}
              >
                结构化阅读
              </button>
              <button
                type="button"
                className="btn-subtle"
                aria-pressed={true}
                onClick={() => setReaderMode('pdf')}
              >
                原生 PDF
              </button>
            </div>
          </div>
          <Suspense fallback={<div className="empty-state">正在加载原生 PDF 批注视图…</div>}>
            <PdfAnnotationCanvas
              workspaceId={workspace.id}
              version={versionDetail}
              issues={issues}
              canAnnotate={canAnnotatePdf}
              activeIssueId={activeIssueId}
              focusAnchor={issueAnchor}
              onSelectIssue={onSelectIssue}
              onIssueCreated={onIssueCreated}
              onNotify={onNotify}
            />
          </Suspense>
        </>
      ) : hasPolymorphicRender && versionDetail && !isParseFailed ? (
        <>
          <div className="doc-pager" role="navigation" aria-label="论文页码与块视图切换">
            <div className="doc-pager-filters">
              {isPdfVersion && (
                <>
                  <button
                    type="button"
                    className="btn-subtle"
                    aria-pressed={true}
                    onClick={() => setReaderMode('structured')}
                  >
                    结构化阅读
                  </button>
                  <button
                    type="button"
                    className="btn-subtle"
                    aria-pressed={false}
                    onClick={() => setReaderMode('pdf')}
                  >
                    原生 PDF
                  </button>
                </>
              )}
              <button
                type="button"
                className="btn-subtle"
                aria-pressed={kindFilter === 'all'}
                onClick={() => setKindFilter('all')}
              >
                {flow ? '连续全文' : '按页全文'}
              </button>
              {figureCount > 0 && (
                <button
                  type="button"
                  className="btn-subtle"
                  aria-pressed={kindFilter === 'figure'}
                  onClick={() => setKindFilter('figure')}
                >
                  <ImageIcon size={12} strokeWidth={1.65} />
                  <span>插图 ({figureCount})</span>
                </button>
              )}
              {tableCount > 0 && (
                <button
                  type="button"
                  className="btn-subtle"
                  aria-pressed={kindFilter === 'table'}
                  onClick={() => setKindFilter('table')}
                >
                  <Table2 size={12} strokeWidth={1.65} />
                  <span>表格 ({tableCount})</span>
                </button>
              )}
              {formulaCount > 0 && (
                <button
                  type="button"
                  className="btn-subtle"
                  aria-pressed={kindFilter === 'formula'}
                  onClick={() => setKindFilter('formula')}
                >
                  公式 ({formulaCount})
                </button>
              )}
            </div>

            {kindFilter === 'all' && availablePages.length > (flow ? 1 : 0) && (
              <div className="doc-pager-nav">
                <button
                  type="button"
                  className="icon-btn"
                  aria-label="上一页"
                  disabled={!canPrevPage}
                  onClick={() => {
                    if (canPrevPage) setCurrentPage(availablePages[currentPagePos - 1]);
                  }}
                >
                  <ChevronLeft size={14} strokeWidth={1.75} />
                </button>
                <label className="doc-page-select-wrap mono">
                  <span className="sr-only">选择页码</span>
                  <select
                    className="doc-page-select mono"
                    aria-label="选择页码"
                    value={currentPage}
                    onChange={(e) => setCurrentPage(Number(e.target.value))}
                  >
                    {availablePages.map((p) => (
                      <option key={p} value={p}>
                        {flow ? '分段 ' : 'P'}{p} / {renderSummary?.page_count ?? availablePages.length}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label="下一页"
                  disabled={!canNextPage}
                  onClick={() => {
                    if (canNextPage) setCurrentPage(availablePages[currentPagePos + 1]);
                  }}
                >
                  <ChevronRight size={14} strokeWidth={1.75} />
                </button>
              </div>
            )}
          </div>

          {!renderSummary?.render_doc_id && (
            <p className="doc-figure-meta">此版本只保存了文字预览，图表请查看原件。</p>
          )}
          {blocksError ? (
            <div className="fault-banner" role="alert">
              <div>{blocksError}</div>
            </div>
          ) : loadingBlocks && !blocksPage ? (
            <div className="empty-state">正在从文档库加载本页多态内容…</div>
          ) : blocksPage && blocksPage.items.length > 0 ? (
            <article className="doc-stream" aria-label="论文多态结构化画布">
              {blocksPage.items.map((block, idx) => renderBlockItem(block, idx))}
            </article>
          ) : (
            <div className="empty-state">当前页暂无可展示的文档块。</div>
          )}
        </>
      ) : versionDetail && versionDetail.paragraphs.length > 0 ? (
        <article className="doc-stream" aria-label="论文结构化正文预览">
          {versionDetail.paragraphs.map((para, idx) => {
            const linkedIds = violationsByParagraph.get(para.index) ?? [];
            const hasIssue = linkedIds.length > 0;
            const isActive = activeParagraphIndex === para.index;
            return (
              <div
                key={para.index}
                ref={(el) => {
                  paraRefs.current[para.index] = el;
                }}
                className={`doc-para${idx >= 12 ? ' doc-block-deferred' : ''}`}
                data-heading={para.is_heading ? String(Math.min(para.heading_level ?? 1, 2)) : undefined}
                data-has-issue={hasIssue ? 'true' : undefined}
                data-active={isActive ? 'true' : undefined}
                onClick={
                  hasIssue
                    ? () => onSelectViolation(isActive ? null : linkedIds[0])
                    : undefined
                }
              >
                <span>{para.text}</span>
                {questionButton(para.index)}
                {hasIssue && (
                  <span className="doc-para-meta">
                    {linkedIds.length} 项格式提示
                    {para.page_no ? ` · P${para.page_no}` : ''}
                  </span>
                )}
              </div>
            );
          })}
        </article>
      ) : !isProcessing && !isParseFailed ? (
        <div className="empty-state">
          <CheckCircle2 size={18} style={{ display: 'inline', marginBottom: 4 }} />
          <div>当前版本已完成分析，未提取到可展示的文本段落。</div>
        </div>
      ) : null}
    </div>
  );
}

interface WorkspaceInspectorProps {
  discussion: DiscussionProps;
  versionDetail: VersionDetail | null;
  activeViolationId: string | null;
  onSelectViolation: (violationId: string | null) => void;
}

export function WorkspaceInspector({
  versionDetail,
  activeViolationId,
  onSelectViolation,
  discussion,
}: WorkspaceInspectorProps) {
  const [tab, setTab] = useState<'rulebook' | 'violations' | 'issues'>('rulebook');
  useEffect(() => {
    if (discussion.draftIndex !== null || discussion.activeIssueId) setTab('issues');
  }, [discussion.draftIndex, discussion.activeIssueId, discussion.issueSelectTick]);

  if (!versionDetail) {
    return (
      <div className="inspector-scroll scroller">
        <div className="empty-state">上传论文版本后，此处显示按规则聚合的自动格式检测结果。</div>
      </div>
    );
  }

  const rulebook = versionDetail.rulebook_summary ?? [];
  const violations = versionDetail.violations ?? [];

  return (
    <div className="inspector-scroll scroller">
      <div className="issue-buttons">
        <button
          type="button"
          className="btn-subtle"
          aria-pressed={tab === 'rulebook'}
          onClick={() => setTab('rulebook')}
        >
          规则聚合 ({rulebook.length})
        </button>
        <button
          type="button"
          className="btn-subtle"
          aria-pressed={tab === 'violations'}
          onClick={() => setTab('violations')}
        >
          逐条定位 ({violations.length})
        </button>
        <button type="button" className="btn-subtle" aria-pressed={tab === 'issues'}
          onClick={() => setTab('issues')}>问题讨论</button>
      </div>

      {tab === 'issues' ? (
        <IssuePanel {...discussion} version={versionDetail} />
      ) : versionDetail.analysis_status === 'failed' || versionDetail.verdict === 'error' ? (
        <div className="empty-state">当前版本解析失败，未生成自动格式检测明细。</div>
      ) : tab === 'rulebook' ? (
        rulebook.length === 0 ? (
          <div className="empty-state">未发现格式违规项（自动检测仅作格式排错辅助）。</div>
        ) : (
          rulebook.map((entry, idx) => (
            <div key={`${entry.rule_code}-${idx}`} className="issue-card">
              <div className="issue-card-top">
                <span className="issue-source">
                  <span className="status-dot" data-tone="auto" />
                  自动检测
                </span>
                <span className="mono">{entry.rule_code}</span>
              </div>
              <div className="issue-title">{entry.rule_name || entry.rule_code}</div>
              {entry.summary && <div className="issue-msg">{entry.summary}</div>}
              <div className="issue-loc mono">
                命中 {entry.total_count ?? 1} 处
                {entry.affected_pages && entry.affected_pages.length > 0
                  ? ` · 页码 ${entry.affected_pages.slice(0, 6).join(', ')}`
                  : ''}
              </div>
            </div>
          ))
        )
      ) : violations.length === 0 ? (
        <div className="empty-state">当前版本无逐条格式违规。</div>
      ) : (
        violations.map((v) => {
          const active = v.id === activeViolationId;
          return (
            <button
              key={v.id}
              type="button"
              className="issue-card"
              data-active={active ? 'true' : undefined}
              onClick={() => onSelectViolation(active ? null : v.id)}
            >
              <div className="issue-card-top">
                <span className="issue-source">
                  <span className="status-dot" data-tone="auto" />
                  {v.severity === 'error' ? '格式错误' : '格式提示'}
                </span>
                <span className="mono">
                  {v.location?.page ? `P${v.location.page}` : v.rule_code}
                </span>
              </div>
              <div className="issue-title">{v.rule_name}</div>
              <div className="issue-msg">{v.message}</div>
              <div className="issue-loc">
                期望：{v.expected} · 实际：{v.actual}
              </div>
            </button>
          );
        })
      )}
    </div>
  );
}
