import { useEffect, useMemo, useRef, useState } from 'react';
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Image as ImageIcon,
  Loader2,
  MessageSquarePlus,
  Plus,
  Table2,
} from 'lucide-react';
import { apiV2 } from '../api/v2';
import { InlineAnnotationBubble } from './InlineAnnotationBubble';
import type {
  IssueAnchor,
  RenderBlock,
  RenderBlockKind,
  RenderBlocksPage,
  RenderImage,
  RenderTableCell,
  VersionDetail,
  WorkspaceIssue,
} from '../types/v2';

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

function ImageList({
  images,
  workspaceId,
  versionId,
  alt,
  priority,
}: {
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

function CellImages({
  images,
  workspaceId,
  versionId,
}: {
  images?: RenderImage[];
  workspaceId: string;
  versionId: string;
}) {
  return images?.length ? <ImageList {...{ workspaceId, versionId, images }} alt="表内插图" /> : null;
}

function TableGrid({
  rows,
  workspaceId,
  versionId,
  caption,
  below,
}: {
  rows: RenderTableCell[][];
  workspaceId: string;
  versionId: string;
  caption?: string | null;
  below?: boolean;
}) {
  const ids = { workspaceId, versionId };
  let headerCount = 0;
  while (headerCount < rows.length && rows[headerCount].length && rows[headerCount].every((c) => c.is_header)) {
    headerCount++;
  }
  if (!headerCount && rows.length > 1) headerCount = 1;
  if (rows.slice(0, headerCount).some((row, i) => row.some((c) => i + c.rowspan > headerCount))) {
    headerCount = 0;
  }
  const renderRow = (row: RenderTableCell[], index: number) => (
    <tr key={index}>
      {row.map((cell) => {
        const Tag = cell.is_header || cell.row_index < headerCount ? 'th' : 'td';
        return (
          <Tag key={cell.col_index} rowSpan={cell.rowspan} colSpan={cell.colspan}>
            {cell.content ? (
              cell.content.map((part, i) =>
                'rows' in part ? (
                  <TableGrid key={i} rows={part.rows} {...ids} />
                ) : (
                  <div key={i}>
                    {part.text}
                    <CellImages images={part.images} {...ids} />
                  </div>
                ),
              )
            ) : (
              <>
                {cell.text}
                <CellImages images={cell.images} {...ids} />
              </>
            )}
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
        <TableGrid
          rows={rows}
          workspaceId={workspaceId}
          versionId={versionId}
          caption={block.caption}
          below={table?.caption_position === 'below'}
        />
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

export interface StructuredDocumentCanvasProps {
  workspaceId: string;
  selectedVersionId: string | null;
  versionDetail: VersionDetail;
  actorRole: 'mentor' | 'student';
  issues?: WorkspaceIssue[];
  issueAnchor?: IssueAnchor | null;
  activeViolationId?: string | null;
  showAnnotationHint?: boolean;
  onSelectViolation?: (violationId: string | null) => void;
  onSelectIssue?: (issue: WorkspaceIssue) => void;
  onIssueCreated: (issue: WorkspaceIssue) => void;
  onNotify: (msg: string) => void;
}

export function StructuredDocumentCanvas({
  workspaceId,
  selectedVersionId,
  versionDetail,
  actorRole,
  issues = [],
  issueAnchor = null,
  activeViolationId = null,
  showAnnotationHint = false,
  onSelectViolation,
  onSelectIssue,
  onIssueCreated,
  onNotify,
}: StructuredDocumentCanvasProps) {
  const paraRefs = useRef<Record<number, HTMLDivElement | null>>({});
  const [activeBubbleParaIndex, setActiveBubbleParaIndex] = useState<number | null>(null);
  const [kindFilter, setKindFilter] = useState<'all' | RenderBlockKind>('all');
  const [currentPage, setCurrentPage] = useState<number>(versionDetail.render_summary?.pages?.[0] ?? 1);
  const [blocksPage, setBlocksPage] = useState<RenderBlocksPage | null>(null);
  const [loadingBlocks, setLoadingBlocks] = useState(false);
  const [blocksError, setBlocksError] = useState<string | null>(null);

  const renderSummary = versionDetail.render_summary ?? null;
  const availablePages = useMemo(() => renderSummary?.pages ?? [], [renderSummary]);
  const hasPolymorphicRender = Boolean(
    renderSummary && (renderSummary.render_doc_id || (renderSummary.pages?.length ?? 0) > 0),
  );

  const paragraphByIndex = useMemo(() => {
    const map = new Map<number, VersionDetail['paragraphs'][number]>();
    for (const p of versionDetail.paragraphs ?? []) {
      map.set(p.index, p);
    }
    return map;
  }, [versionDetail.paragraphs]);

  const manualIssuesByParagraph = useMemo(() => {
    const map = new Map<number, WorkspaceIssue[]>();
    for (const item of issues) {
      if (item.source !== 'manual') continue;
      if (item.anchor?.version_id !== versionDetail.id) continue;
      const pIdx = item.anchor?.paragraph_index;
      if (typeof pIdx !== 'number') continue;
      const list = map.get(pIdx) ?? [];
      list.push(item);
      map.set(pIdx, list);
    }
    return map;
  }, [issues, versionDetail.id]);

  useEffect(() => {
    setActiveBubbleParaIndex(null);
    setKindFilter('all');
    setCurrentPage(renderSummary?.pages?.[0] ?? 1);
    setBlocksPage(null);
    setBlocksError(null);
  }, [versionDetail.id, renderSummary?.render_doc_id]);

  const activeViolation = useMemo(() => {
    if (!activeViolationId) return null;
    return versionDetail.violations.find((v) => v.id === activeViolationId) ?? null;
  }, [activeViolationId, versionDetail.violations]);

  const location =
    issueAnchor &&
    issueAnchor.version_id === versionDetail.id &&
    (!issueAnchor.run_id || issueAnchor.run_id === versionDetail.run_id)
      ? issueAnchor
      : null;

  const activeParagraphIndex =
    typeof activeViolation?.location?.paragraph_index === 'number'
      ? activeViolation.location.paragraph_index
      : location?.paragraph_index ?? null;

  useEffect(() => {
    if (!hasPolymorphicRender || (!activeViolation && !location)) return;
    const target =
      (activeParagraphIndex !== null ? renderSummary?.paragraph_pages?.[activeParagraphIndex] : null) ??
      activeViolation?.location.page ??
      location?.page;
    setKindFilter('all');
    if (target && availablePages.includes(target)) {
      setCurrentPage(target);
    }
  }, [location, activeViolation, activeParagraphIndex, availablePages, hasPolymorphicRender, renderSummary]);

  useEffect(() => {
    if (!hasPolymorphicRender || versionDetail.id !== selectedVersionId) return;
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
          workspaceId,
          versionId,
          { ...params, offset: items.length, limit: 300 },
          signal,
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
  }, [
    hasPolymorphicRender,
    workspaceId,
    selectedVersionId,
    versionDetail.id,
    renderSummary?.render_doc_id,
    kindFilter,
    currentPage,
  ]);

  const violationsByParagraph = useMemo(() => {
    const map = new Map<number, string[]>();
    for (const v of versionDetail.violations ?? []) {
      const idx = v.location?.paragraph_index;
      if (typeof idx === 'number') {
        const list = map.get(idx) ?? [];
        list.push(v.id);
        map.set(idx, list);
      }
    }
    return map;
  }, [versionDetail.violations]);

  useEffect(() => {
    if (activeParagraphIndex !== null) {
      const node = paraRefs.current[activeParagraphIndex];
      node?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, [activeParagraphIndex, blocksPage, location]);

  const canAnnotate = Boolean(
    versionDetail.run_id && versionDetail.run_id === versionDetail.current_run_id,
  );

  function annotationTrigger(index?: number | null, fallbackText?: string | null, fallbackPageNo?: number | null) {
    if (index == null || !canAnnotate || !versionDetail.run_id) {
      return null;
    }
    const meta = paragraphByIndex.get(index);
    if (meta && meta.annotatable === false) return null;
    const isOpen = activeBubbleParaIndex === index;
    return (
      <>
        <button
          type="button"
          className="para-plus-btn"
          data-role={actorRole}
          data-active={isOpen ? 'true' : undefined}
          aria-label={actorRole === 'student' ? '针对本段向导师提问' : '针对本段新增批注'}
          title={actorRole === 'student' ? '点击针对本段向导师提问' : '点击针对本段新增批注'}
          onClick={(e) => {
            e.stopPropagation();
            setActiveBubbleParaIndex(isOpen ? null : index);
          }}
        >
          <Plus size={13} strokeWidth={2.2} aria-hidden="true" />
        </button>
        {isOpen && (
          <div className="para-bubble-anchor">
            <InlineAnnotationBubble
              workspaceId={workspaceId}
              versionId={versionDetail.id}
              versionNo={versionDetail.version_no}
              runId={versionDetail.run_id}
              actorRole={actorRole}
              target={{
                paragraphIndex: index,
                pageNo: meta?.page_no ?? fallbackPageNo ?? null,
                text: meta?.text ?? fallbackText ?? '',
                bbox: meta?.normalized_bbox ?? null,
              }}
              onCreated={onIssueCreated}
              onClose={() => setActiveBubbleParaIndex(null)}
              onNotify={onNotify}
            />
          </div>
        )}
      </>
    );
  }

  function renderManualBadges(index?: number | null) {
    if (index == null) return null;
    const linked = manualIssuesByParagraph.get(index);
    if (!linked || linked.length === 0) return null;
    return (
      <div className="para-manual-badges">
        {linked.map((item) => {
          const isStu = item.anchor?.authored_by_role === 'student' || item.events[0]?.role === 'student';
          return (
            <button
              key={item.id}
              type="button"
              className="para-manual-pill"
              data-role={isStu ? 'student' : 'mentor'}
              onClick={(e) => {
                e.stopPropagation();
                onSelectIssue?.(item);
              }}
            >
              <span>{isStu ? '学生提问' : '导师批注'}</span>
              <span>· {item.title}</span>
            </button>
          );
        })}
      </div>
    );
  }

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
      [block.paragraph_index, detail?.caption_paragraph_index, ...(detail?.paragraph_indices ?? [])].filter(
        (index): index is number => typeof index === 'number',
      ),
    );
    const linkedIds = [...new Set([...indices].flatMap((i) => violationsByParagraph.get(i) ?? []))];
    const hasIssue = linkedIds.length > 0;
    const isActive = activeParagraphIndex !== null && indices.has(activeParagraphIndex);
    const deferredClass = idx >= 12 ? ' doc-block-deferred' : '';
    const onSelect =
      hasIssue && onSelectViolation
        ? () => onSelectViolation(isActive ? null : linkedIds[0])
        : undefined;

    const attachRef = (el: HTMLDivElement | null) => {
      indices.forEach((index) => {
        paraRefs.current[index] = el;
      });
    };

    if (block.kind === 'table') {
      return (
        <div key={block.block_id} ref={attachRef} className={deferredClass.trim() || undefined}>
          <AcademicTableBlock
            block={block}
            workspaceId={workspaceId}
            versionId={versionDetail.id}
            hasIssue={hasIssue}
            isActive={isActive}
            linkedCount={linkedIds.length}
            onClick={onSelect}
          />
        </div>
      );
    }

    if (block.kind === 'figure') {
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
              workspaceId={workspaceId}
              versionId={versionDetail.id}
              images={fig?.members?.length ? fig.members : [fig ?? {}]}
              alt={block.caption || '论文插图'}
              priority={idx < 2}
            />
            {block.caption && fig?.caption_position !== 'above' && (
              <figcaption className="doc-caption">{block.caption}</figcaption>
            )}
            <div className="doc-figure-meta mono">
              <span>
                {fig?.source_type === 'chart'
                  ? '原生图表'
                  : fig?.source_type === 'vector'
                    ? '矢量插图'
                    : '论文插图'}
              </span>
              {fig?.association_status === 'ambiguous' && <span>· 请核对分组或位置</span>}
              {block.page_no ? <span>· P{block.page_no}</span> : null}
              {hasIssue ? <span>· {linkedIds.length} 项格式提示</span> : null}
            </div>
          </figure>
        </div>
      );
    }

    if (block.kind === 'formula') {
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
                workspaceId={workspaceId}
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
        data-heading={block.is_heading ? String(Math.min(block.heading_level ?? 1, 2)) : undefined}
        data-has-issue={hasIssue ? 'true' : undefined}
        data-active={isActive ? 'true' : undefined}
        data-bubble-open={activeBubbleParaIndex === block.paragraph_index ? 'true' : undefined}
        onClick={onSelect}
      >
        <span>{block.text}</span>
        {annotationTrigger(block.paragraph_index, block.text, block.page_no)}
        {renderManualBadges(block.paragraph_index)}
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
    <div className="structured-doc-canvas">
      {showAnnotationHint && (
        <div className="doc-annot-guide" data-role={actorRole}>
          <MessageSquarePlus size={15} strokeWidth={1.75} aria-hidden="true" />
          <span>
            {canAnnotate
              ? actorRole === 'mentor'
                ? '点击任意正文段落右侧的「+」按钮，即可弹出气泡直接新增导师批注；提交后将同步显示在右侧讨论区与批注版 PDF 中。'
                : '点击任意正文段落右侧的「+」按钮，即可弹出气泡针对整段向导师提问；提问与导师回复将同步渲染到批注版 PDF 中。'
              : '当前正在查看历史检测记录，切回当前检测记录后即可在段落右侧点击「+」新增批注。'}
          </span>
        </div>
      )}

      {hasPolymorphicRender ? (
        <>
          <div className="doc-pager" role="navigation" aria-label="论文页码与块视图切换">
            <div className="doc-pager-filters">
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
                        {flow ? '分段 ' : 'P'}
                        {p} / {renderSummary?.page_count ?? availablePages.length}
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
      ) : versionDetail.paragraphs.length > 0 ? (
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
                data-bubble-open={activeBubbleParaIndex === para.index ? 'true' : undefined}
                onClick={
                  hasIssue && onSelectViolation
                    ? () => onSelectViolation(isActive ? null : linkedIds[0])
                    : undefined
                }
              >
                <span>{para.text}</span>
                {annotationTrigger(para.index, para.text, para.page_no)}
                {renderManualBadges(para.index)}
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
      ) : (
        <div className="empty-state">
          <CheckCircle2 size={18} style={{ display: 'inline', marginBottom: 4 }} />
          <div>当前版本已完成分析，未提取到可展示的文本段落。</div>
        </div>
      )}
    </div>
  );
}
