import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Crosshair,
  Loader2,
  MessageSquarePlus,
  MousePointer2,
  Plus,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import {
  GlobalWorkerOptions,
  TextLayer,
  getDocument,
  type PDFDocumentProxy,
  type RenderTask,
} from 'pdfjs-dist';
import { ApiError, apiV2, getStoredToken } from '../api/v2';
import { InlineAnnotationBubble } from './InlineAnnotationBubble';
import { ModalDialog } from './ModalDialog';
import type {
  IssueAnchor,
  NormalizedBbox,
  VersionDetail,
  WorkspaceIssue,
} from '../types/v2';

GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.min.mjs',
  import.meta.url,
).toString();

interface PdfOverlayItem {
  id: string;
  issue: WorkspaceIssue;
  track: 'manual' | 'student';
  page: number;
  bbox: NormalizedBbox;
  quads: [number, number, number, number][];
  title: string;
}

interface PdfParagraphPin {
  index: number;
  pageNo: number;
  text: string;
  bbox: NormalizedBbox;
  triggerTopPct: number;
}

interface PendingDraft {
  page: number;
  bbox: NormalizedBbox;
  quads: [number, number, number, number][];
  excerpt: string;
  paragraphIndex: string;
}

interface PdfAnnotationCanvasProps {
  workspaceId: string;
  version: VersionDetail;
  issues: WorkspaceIssue[];
  canAnnotate: boolean;
  actorRole?: 'student' | 'mentor';
  activeIssueId: string | null;
  focusAnchor: IssueAnchor | null;
  onSelectIssue: (issue: WorkspaceIssue) => void;
  onIssueCreated: (issue: WorkspaceIssue) => void;
  onNotify: (msg: string) => void;
}

function isNormalizedBbox(value: unknown): value is NormalizedBbox {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
  const candidate = value as Record<string, unknown>;
  const { x0, y0, x1, y1 } = candidate;
  return (
    typeof x0 === 'number' &&
    typeof y0 === 'number' &&
    typeof x1 === 'number' &&
    typeof y1 === 'number' &&
    Number.isFinite(x0) &&
    Number.isFinite(y0) &&
    Number.isFinite(x1) &&
    Number.isFinite(y1) &&
    x0 >= 0 &&
    x0 < x1 &&
    x1 <= 1 &&
    y0 >= 0 &&
    y0 < y1 &&
    y1 <= 1
  );
}

function clamp01(val: number): number {
  return Math.round(Math.min(1, Math.max(0, val)) * 1_000_000) / 1_000_000;
}

function PdfPageSlot({
  pdfDoc,
  pageNo,
  width,
  aspectRatio,
  shouldRender,
  overlays,
  paragraphs,
  workspaceId,
  versionId,
  versionNo,
  actorRole,
  activeIssueId,
  activeBubbleParaIndex,
  boxMode,
  canAnnotate,
  onSelectIssue,
  onOpenBubble,
  onCloseBubble,
  onIssueCreated,
  onNotify,
  onBoxDraft,
  onTextSelection,
  onRegisterNode,
}: {
  pdfDoc: PDFDocumentProxy;
  pageNo: number;
  width: number;
  aspectRatio: number;
  shouldRender: boolean;
  overlays: PdfOverlayItem[];
  paragraphs: PdfParagraphPin[];
  workspaceId: string;
  versionId: string;
  versionNo: number;
  actorRole: 'student' | 'mentor';
  activeIssueId: string | null;
  activeBubbleParaIndex: number | null;
  boxMode: boolean;
  canAnnotate: boolean;
  onSelectIssue: (issue: WorkspaceIssue) => void;
  onOpenBubble: (paraIndex: number) => void;
  onCloseBubble: () => void;
  onIssueCreated: (issue: WorkspaceIssue) => void;
  onNotify: (msg: string) => void;
  onBoxDraft: (page: number, bbox: NormalizedBbox) => void;
  onTextSelection: (
    page: number,
    bbox: NormalizedBbox,
    quads: [number, number, number, number][],
    excerpt: string,
  ) => void;
  onRegisterNode: (pageNo: number, node: HTMLDivElement | null) => void;
}) {
  const slotRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const textLayerRef = useRef<HTMLDivElement | null>(null);
  const [rendered, setRendered] = useState(false);
  const [hoveredParaIndex, setHoveredParaIndex] = useState<number | null>(null);
  const dragRef = useRef<{ startX: number; startY: number } | null>(null);
  const [dragBox, setDragBox] = useState<{
    startX: number;
    startY: number;
    curX: number;
    curY: number;
  } | null>(null);

  const height = Math.max(120, Math.round(width * aspectRatio));

  useEffect(() => {
    onRegisterNode(pageNo, slotRef.current);
    return () => onRegisterNode(pageNo, null);
  }, [pageNo, onRegisterNode]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const textHost = textLayerRef.current;
    if (!shouldRender) {
      if (canvas) {
        canvas.width = 0;
        canvas.height = 0;
      }
      if (textHost) {
        textHost.replaceChildren();
      }
      setRendered(false);
      return;
    }

    let cancelled = false;
    let renderTask: RenderTask | null = null;
    let textLayer: TextLayer | null = null;

    async function paint() {
      const page = await pdfDoc.getPage(pageNo);
      if (cancelled) return;
      const baseViewport = page.getViewport({ scale: 1 });
      const cssScale = width / Math.max(1, baseViewport.width);
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const viewport = page.getViewport({ scale: cssScale });
      const renderViewport = page.getViewport({ scale: cssScale * dpr });

      if (!canvasRef.current) return;
      const targetCanvas = canvasRef.current;
      targetCanvas.width = Math.max(1, Math.floor(renderViewport.width));
      targetCanvas.height = Math.max(1, Math.floor(renderViewport.height));
      targetCanvas.style.width = `${viewport.width}px`;
      targetCanvas.style.height = `${viewport.height}px`;

      renderTask = page.render({
        canvas: targetCanvas,
        viewport: renderViewport,
      });
      await renderTask.promise;
      if (cancelled) return;
      setRendered(true);

      if (textLayerRef.current) {
        textLayerRef.current.replaceChildren();
        textLayerRef.current.style.setProperty('--scale-factor', String(cssScale));
        const textContent = await page.getTextContent();
        if (cancelled || !textLayerRef.current) return;
        textLayer = new TextLayer({
          textContentSource: textContent,
          container: textLayerRef.current,
          viewport,
        });
        await textLayer.render();
      }
    }

    paint().catch(() => {
      // Ignore cancelled render tasks when scrolling rapidly across pages.
    });

    return () => {
      cancelled = true;
      if (renderTask) {
        try {
          renderTask.cancel();
        } catch {
          // Ignore cancellation error.
        }
      }
      if (textLayer) {
        try {
          textLayer.cancel();
        } catch {
          // Ignore cancellation error.
        }
      }
    };
  }, [pdfDoc, pageNo, width, shouldRender]);

  function relativeCoords(event: ReactPointerEvent<HTMLDivElement>): { x: number; y: number } | null {
    const el = slotRef.current;
    if (!el) return null;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    return {
      x: clamp01((event.clientX - rect.left) / rect.width),
      y: clamp01((event.clientY - rect.top) / rect.height),
    };
  }

  function handlePointerDown(event: ReactPointerEvent<HTMLDivElement>) {
    if (!canAnnotate || !boxMode || event.button !== 0) return;
    const pt = relativeCoords(event);
    if (!pt) return;
    event.preventDefault();
    try {
      event.currentTarget.setPointerCapture(event.pointerId);
    } catch {
      // Synthetic pointer events may not have an active capturable pointerId.
    }
    dragRef.current = { startX: pt.x, startY: pt.y };
    setDragBox({ startX: pt.x, startY: pt.y, curX: pt.x, curY: pt.y });
  }

  function handlePointerMove(event: ReactPointerEvent<HTMLDivElement>) {
    const origin = dragRef.current;
    if (!origin) return;
    const pt = relativeCoords(event);
    if (!pt) return;
    setDragBox({ startX: origin.startX, startY: origin.startY, curX: pt.x, curY: pt.y });
  }

  function handlePointerUp(event: ReactPointerEvent<HTMLDivElement>) {
    const origin = dragRef.current;
    if (!origin) return;
    dragRef.current = null;
    try {
      if (event.currentTarget.hasPointerCapture(event.pointerId)) {
        event.currentTarget.releasePointerCapture(event.pointerId);
      }
    } catch {
      // Ignore release errors when pointer capture was not active.
    }
    const pt = relativeCoords(event);
    setDragBox(null);
    if (!pt) return;
    const x0 = clamp01(Math.min(origin.startX, pt.x));
    const y0 = clamp01(Math.min(origin.startY, pt.y));
    const x1 = clamp01(Math.max(origin.startX, pt.x));
    const y1 = clamp01(Math.max(origin.startY, pt.y));
    if (x1 - x0 >= 0.015 && y1 - y0 >= 0.015) {
      onBoxDraft(pageNo, { x0, y0, x1, y1 });
    }
  }

  function handleTextMouseUp() {
    if (!canAnnotate || boxMode) return;
    const sel = window.getSelection();
    const host = textLayerRef.current;
    const pageEl = slotRef.current;
    if (!sel || sel.isCollapsed || !host || !pageEl || sel.rangeCount === 0) return;
    const range = sel.getRangeAt(0);
    if (!host.contains(range.commonAncestorContainer)) return;
    const excerpt = sel.toString().replace(/\s+/g, ' ').trim().slice(0, 120);
    if (!excerpt) return;
    const pageRect = pageEl.getBoundingClientRect();
    if (pageRect.width <= 0 || pageRect.height <= 0) return;
    const quads: [number, number, number, number][] = [];
    for (const r of Array.from(range.getClientRects())) {
      if (r.width < 2 || r.height < 2) continue;
      const qx0 = clamp01((r.left - pageRect.left) / pageRect.width);
      const qy0 = clamp01((r.top - pageRect.top) / pageRect.height);
      const qx1 = clamp01((r.right - pageRect.left) / pageRect.width);
      const qy1 = clamp01((r.bottom - pageRect.top) / pageRect.height);
      if (qx1 > qx0 && qy1 > qy0) {
        quads.push([qx0, qy0, qx1, qy1]);
        if (quads.length >= 64) break;
      }
    }
    if (!quads.length) return;
    const bbox: NormalizedBbox = {
      x0: clamp01(Math.min(...quads.map((q) => q[0]))),
      y0: clamp01(Math.min(...quads.map((q) => q[1]))),
      x1: clamp01(Math.max(...quads.map((q) => q[2]))),
      y1: clamp01(Math.max(...quads.map((q) => q[3]))),
    };
    if (bbox.x1 > bbox.x0 && bbox.y1 > bbox.y0) {
      onTextSelection(pageNo, bbox, quads, excerpt);
    }
  }

  const previewRect = dragBox
    ? {
        left: `${Math.min(dragBox.startX, dragBox.curX) * 100}%`,
        top: `${Math.min(dragBox.startY, dragBox.curY) * 100}%`,
        width: `${Math.abs(dragBox.curX - dragBox.startX) * 100}%`,
        height: `${Math.abs(dragBox.curY - dragBox.startY) * 100}%`,
      }
    : null;

  const activePin =
    activeBubbleParaIndex !== null
      ? paragraphs.find((pin) => pin.index === activeBubbleParaIndex) ?? null
      : null;
  const highlightedPin =
    activePin ?? (hoveredParaIndex !== null ? paragraphs.find((pin) => pin.index === hoveredParaIndex) ?? null : null);

  return (
    <div
      ref={slotRef}
      className="pdf-page-slot"
      data-pdf-page={pageNo}
      data-pdf-rendered={shouldRender && rendered ? 'true' : 'false'}
      data-has-bubble={activePin ? 'true' : undefined}
      style={{
        width: `${width}px`,
        height: `${height}px`,
        containIntrinsicSize: `auto ${width}px ${height}px`,
      }}
      onMouseUp={handleTextMouseUp}
    >
      {shouldRender ? (
        <>
          <canvas ref={canvasRef} className="pdf-page-canvas" />
          <div
            ref={textLayerRef}
            className="pdf-text-layer"
            data-box-mode={boxMode ? 'true' : undefined}
          />
          <div className="pdf-overlay-layer" aria-label={`第 ${pageNo} 页批注叠加层`}>
            {highlightedPin && (
              <div
                className="pdf-para-hover-box"
                data-role={actorRole}
                style={{
                  left: `${highlightedPin.bbox.x0 * 100}%`,
                  top: `${highlightedPin.bbox.y0 * 100}%`,
                  width: `${(highlightedPin.bbox.x1 - highlightedPin.bbox.x0) * 100}%`,
                  height: `${(highlightedPin.bbox.y1 - highlightedPin.bbox.y0) * 100}%`,
                }}
              />
            )}
            {overlays.map((item) => {
              const active = item.id === activeIssueId;
              return (
                <button
                  key={item.id}
                  type="button"
                  className="pdf-annot-box"
                  data-track={item.track}
                  data-active={active ? 'true' : undefined}
                  data-issue-id={item.id}
                  aria-label={`${
                    item.track === 'student' ? '学生提问' : '导师批注'
                  }：${item.title}`}
                  title={item.title}
                  style={{
                    left: `${item.bbox.x0 * 100}%`,
                    top: `${item.bbox.y0 * 100}%`,
                    width: `${(item.bbox.x1 - item.bbox.x0) * 100}%`,
                    height: `${(item.bbox.y1 - item.bbox.y0) * 100}%`,
                  }}
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelectIssue(item.issue);
                  }}
                />
              );
            })}
            {canAnnotate && !boxMode && paragraphs.length > 0 && (
              <div className="pdf-para-triggers" aria-label={`第 ${pageNo} 页段落快捷批注`}>
                {paragraphs.map((pin) => {
                  const isOpen = activeBubbleParaIndex === pin.index;
                  return (
                    <button
                      key={pin.index}
                      type="button"
                      className="pdf-para-plus-btn"
                      data-role={actorRole}
                      data-active={isOpen ? 'true' : undefined}
                      aria-label={
                        actorRole === 'student'
                          ? `针对第 ${pageNo} 页本段向导师提问：${pin.text.slice(0, 20)}`
                          : `针对第 ${pageNo} 页本段新增批注：${pin.text.slice(0, 20)}`
                      }
                      title={actorRole === 'student' ? '点击针对本段向导师提问' : '点击针对本段新增批注'}
                      style={{ top: `${pin.triggerTopPct}%` }}
                      onMouseEnter={() => setHoveredParaIndex(pin.index)}
                      onMouseLeave={() => setHoveredParaIndex((cur) => (cur === pin.index ? null : cur))}
                      onFocus={() => setHoveredParaIndex(pin.index)}
                      onBlur={() => setHoveredParaIndex((cur) => (cur === pin.index ? null : cur))}
                      onClick={(e) => {
                        e.stopPropagation();
                        if (isOpen) onCloseBubble();
                        else onOpenBubble(pin.index);
                      }}
                    >
                      <Plus size={13} strokeWidth={2.2} aria-hidden="true" />
                    </button>
                  );
                })}
              </div>
            )}
            {activePin && (
              <div
                className="pdf-inline-bubble-anchor"
                style={
                  activePin.triggerTopPct > 58
                    ? { bottom: `${Math.max(4, 100 - activePin.triggerTopPct - 2)}%` }
                    : { top: `${Math.max(2, activePin.triggerTopPct - 1)}%` }
                }
              >
                <InlineAnnotationBubble
                  workspaceId={workspaceId}
                  versionId={versionId}
                  versionNo={versionNo}
                  actorRole={actorRole}
                  flipUp={activePin.triggerTopPct > 58}
                  target={{
                    paragraphIndex: activePin.index,
                    pageNo: activePin.pageNo,
                    text: activePin.text,
                    bbox: activePin.bbox,
                  }}
                  onCreated={onIssueCreated}
                  onClose={onCloseBubble}
                  onNotify={onNotify}
                />
              </div>
            )}
            {boxMode && canAnnotate && (
              <div
                className="pdf-draw-capture"
                role="presentation"
                onPointerDown={handlePointerDown}
                onPointerMove={handlePointerMove}
                onPointerUp={handlePointerUp}
              />
            )}
            {previewRect && <div className="pdf-draw-preview" style={previewRect} />}
          </div>
        </>
      ) : (
        <div className="pdf-page-placeholder mono">P{pageNo}</div>
      )}
      <span className="pdf-page-badge mono">P{pageNo}</span>
    </div>
  );
}

export function PdfAnnotationCanvas({
  workspaceId,
  version,
  issues,
  canAnnotate,
  actorRole = 'mentor',
  activeIssueId,
  focusAnchor,
  onSelectIssue,
  onIssueCreated,
  onNotify,
}: PdfAnnotationCanvasProps) {
  const isStudent = actorRole === 'student';
  const stageRef = useRef<HTMLDivElement | null>(null);
  const pageNodesRef = useRef<Map<number, HTMLDivElement>>(new Map());
  const observerRef = useRef<IntersectionObserver | null>(null);

  const [pdfDoc, setPdfDoc] = useState<PDFDocumentProxy | null>(null);
  const [pageCount, setPageCount] = useState<number>(version.render_summary?.page_count ?? 0);
  const [aspectRatio, setAspectRatio] = useState<number>(1.4142);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [stageWidth, setStageWidth] = useState<number>(700);
  const [zoom, setZoom] = useState<number>(1);
  const [boxMode, setBoxMode] = useState<boolean>(false);
  const [visiblePages, setVisiblePages] = useState<number[]>([1]);
  const [focusPage, setFocusPage] = useState<number>(1);

  const [selectionHint, setSelectionHint] = useState<PendingDraft | null>(null);
  const [activeBubbleParaIndex, setActiveBubbleParaIndex] = useState<number | null>(null);
  const [draft, setDraft] = useState<PendingDraft | null>(null);
  const [draftCategory, setDraftCategory] = useState<string>('内容');
  const [draftTitle, setDraftTitle] = useState<string>('');
  const [draftBody, setDraftBody] = useState<string>('');
  const [draftAi, setDraftAi] = useState(false);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [submitError, setSubmitError] = useState<string>('');

  // Load PDF document via authenticated range stream (206 Partial Content).
  useEffect(() => {
    let active = true;
    const token = getStoredToken();
    const loadingTask = getDocument({
      url: apiV2.sourcePdfUrl(workspaceId, version.id),
      httpHeaders: token ? { Authorization: `Bearer ${token}` } : undefined,
      disableAutoFetch: true,
      disableStream: false,
      rangeChunkSize: 65536,
    });

    setLoading(true);
    setLoadError(null);
    setPdfDoc(null);
    setVisiblePages([1]);
    setFocusPage(1);

    let loadedDoc: PDFDocumentProxy | null = null;

    loadingTask.promise
      .then(async (doc) => {
        if (!active) {
          await doc.cleanup();
          return;
        }
        loadedDoc = doc;
        setPageCount(doc.numPages);
        try {
          const firstPage = await doc.getPage(1);
          if (!active) return;
          const vp = firstPage.getViewport({ scale: 1 });
          if (vp.width > 0 && vp.height > 0) {
            setAspectRatio(vp.height / vp.width);
          }
        } catch {
          // Keep default A4 ratio if page 1 dimensions cannot be read.
        }
        setPdfDoc(doc);
      })
      .catch((err) => {
        if (!active) return;
        const msg = err instanceof Error ? err.message : '原版 PDF 加载失败';
        setLoadError(msg.includes('409') ? '原版 PDF 不可用或已失效，请切回结构化阅读' : `原版 PDF 加载失败：${msg}`);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      if (loadedDoc) {
        loadedDoc.cleanup().catch(() => {});
      }
      loadingTask.destroy().catch(() => {});
    };
  }, [workspaceId, version.id]);

  // Fit PDF width responsively to container without horizontal overflow.
  useEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const updateWidth = () => {
      const available = Math.max(240, Math.floor(el.clientWidth - 24));
      setStageWidth(available);
    };
    updateWidth();
    const ro = new ResizeObserver(updateWidth);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Observe visible page slots to enforce ±2 page virtualization window.
  useEffect(() => {
    if (!pdfDoc || pageCount <= 0) return;
    const scrollRoot = stageRef.current?.closest('.doc-scroller') ?? null;
    const visible = new Set<number>([focusPage]);
    const observer = new IntersectionObserver(
      (entries) => {
        let changed = false;
        for (const entry of entries) {
          const p = Number((entry.target as HTMLElement).dataset.pdfPage);
          if (!Number.isFinite(p) || p < 1) continue;
          if (entry.isIntersecting) {
            if (!visible.has(p)) {
              visible.add(p);
              changed = true;
            }
          } else if (visible.has(p)) {
            visible.delete(p);
            changed = true;
          }
        }
        if (changed) {
          const next = Array.from(visible).sort((a, b) => a - b);
          setVisiblePages(next.length > 0 ? next : [focusPage]);
        }
      },
      { root: scrollRoot, rootMargin: '180px 0px', threshold: 0.01 },
    );
    observerRef.current = observer;
    for (const node of pageNodesRef.current.values()) {
      observer.observe(node);
    }
    return () => {
      observer.disconnect();
      observerRef.current = null;
    };
  }, [pdfDoc, pageCount, focusPage]);

  const registerPageNode = useCallback((pageNo: number, node: HTMLDivElement | null) => {
    const map = pageNodesRef.current;
    const existing = map.get(pageNo);
    if (existing && observerRef.current) {
      observerRef.current.unobserve(existing);
    }
    if (node) {
      map.set(pageNo, node);
      if (observerRef.current) {
        observerRef.current.observe(node);
      }
    } else {
      map.delete(pageNo);
    }
  }, []);

  const jumpToPage = useCallback(
    (targetPage: number) => {
      const clamped = Math.min(Math.max(1, targetPage), Math.max(1, pageCount));
      setFocusPage(clamped);
      setVisiblePages([clamped]);
      const node = pageNodesRef.current.get(clamped);
      if (node) {
        node.scrollIntoView({ behavior: 'auto', block: 'start' });
      }
    },
    [pageCount],
  );

  // Read through a ref: a version refreshed in the background must not scroll the reader back.
  const paragraphsRef = useRef(version.paragraphs);
  paragraphsRef.current = version.paragraphs;

  // Scroll to target page when focusAnchor belongs to the currently displayed version.
  useEffect(() => {
    if (!focusAnchor || focusAnchor.version_id !== version.id) return;
    // Opinions on a Word file carry no page. The preview knows which page their paragraph is on.
    const page = focusAnchor.page
      ?? paragraphsRef.current.find((p) => p.index === focusAnchor.paragraph_index)?.page_no;
    if (page) jumpToPage(page);
  }, [focusAnchor, version.id, jumpToPage]);

  // Strict same-version overlay projection: never fabricate cross-version bbox alignment.
  const overlaysByPage = useMemo(() => {
    const byPage = new Map<number, PdfOverlayItem[]>();
    for (const issue of issues) {
      const anchor = issue.anchor;
      if (!anchor || anchor.version_id !== version.id || !anchor.page) continue;
      if (anchor.anchor_kind !== 'pdf_bbox' || !isNormalizedBbox(anchor.bbox)) continue;
      const isStudentQ = anchor.authored_by_role === 'student' || issue.events[0]?.role === 'student';
      const list = byPage.get(anchor.page) ?? [];
      list.push({
        id: issue.id,
        issue,
        track: isStudentQ ? 'student' : 'manual',
        page: anchor.page,
        bbox: anchor.bbox,
        quads: Array.isArray(anchor.quads) ? anchor.quads : [],
        title: issue.title,
      });
      byPage.set(anchor.page, list);
    }
    return byPage;
  }, [issues, version.id]);

  // Whole-paragraph right-margin triggers (excluding TOC, page numbers, and non-paragraph noise).
  const paragraphsByPage = useMemo(() => {
    const raw = new Map<number, { index: number; pageNo: number; text: string; bbox: NormalizedBbox }[]>();
    for (const p of version.paragraphs) {
      if (p.annotatable === false || !p.page_no || !isNormalizedBbox(p.normalized_bbox)) continue;
      const list = raw.get(p.page_no) ?? [];
      list.push({ index: p.index, pageNo: p.page_no, text: p.text, bbox: p.normalized_bbox });
      raw.set(p.page_no, list);
    }
    const result = new Map<number, PdfParagraphPin[]>();
    for (const [pageNo, items] of raw.entries()) {
      items.sort((a, b) => a.bbox.y0 - b.bbox.y0);
      const pins: PdfParagraphPin[] = [];
      let lastTop = -4;
      for (const item of items) {
        const naturalTop = Math.min(94, Math.max(2, item.bbox.y0 * 100));
        const triggerTopPct = Math.min(95, Math.max(naturalTop, lastTop + 3.2));
        lastTop = triggerTopPct;
        pins.push({ ...item, triggerTopPct });
      }
      result.set(pageNo, pins);
    }
    return result;
  }, [version.paragraphs]);

  useEffect(() => {
    setActiveBubbleParaIndex(null);
  }, [version.id, boxMode]);

  const mountedSet = useMemo(() => {
    if (pageCount <= 0) return new Set<number>();
    const minV = visiblePages[0] ?? focusPage;
    const maxV = visiblePages[visiblePages.length - 1] ?? focusPage;
    const start = Math.max(1, minV - 2);
    const end = Math.min(pageCount, maxV + 2);
    const set = new Set<number>();
    for (let p = start; p <= end; p++) set.add(p);
    if (focusPage >= 1 && focusPage <= pageCount) set.add(focusPage);
    return set;
  }, [visiblePages, focusPage, pageCount]);

  const currentPageDisplay = visiblePages[0] ?? focusPage;
  const pageWidth = Math.max(240, Math.min(stageWidth, Math.round(stageWidth * zoom)));

  const pageParagraphs = useMemo(() => {
    if (!draft) return [];
    const filtered = version.paragraphs.filter((p) => p.page_no === draft.page && p.annotatable !== false);
    return filtered.length > 0 ? filtered : version.paragraphs.filter((p) => p.page_no === draft.page);
  }, [draft, version.paragraphs]);

  const openDraftDialog = useCallback(
    (next: PendingDraft) => {
      setSelectionHint(null);
      setDraft(next);
      setDraftCategory('内容');
      setDraftTitle('');
      setDraftBody('');
      setSubmitError('');
    },
    [],
  );

  const handleBoxDraft = useCallback(
    (page: number, bbox: NormalizedBbox) => {
      // Defer opening past the current pointerup/click gesture so native closedby="any"
      // does not treat the drag release as an outside light-dismiss.
      window.setTimeout(() => {
        openDraftDialog({ page, bbox, quads: [], excerpt: '', paragraphIndex: '' });
      }, 0);
    },
    [openDraftDialog],
  );

  const handleTextSelection = useCallback(
    (
      page: number,
      bbox: NormalizedBbox,
      quads: [number, number, number, number][],
      excerpt: string,
    ) => {
      const matchedPara = version.paragraphs.find(
        (p) => p.page_no === page && p.text.includes(excerpt.slice(0, 12)),
      );
      setSelectionHint({
        page,
        bbox,
        quads,
        excerpt,
        paragraphIndex: matchedPara ? String(matchedPara.index) : '',
      });
    },
    [version.paragraphs],
  );

  async function handleCreateSubmit(event: FormEvent) {
    event.preventDefault();
    if (!draft) return;
    setSubmitting(true);
    setSubmitError('');
    try {
      const payload = {
        anchor_kind: 'pdf_bbox' as const,
        version_id: version.id,
        page: draft.page,
        bbox: draft.bbox,
        quads: draft.quads.length > 0 ? draft.quads : undefined,
        excerpt: draft.excerpt.trim() || undefined,
        paragraph_index: draft.paragraphIndex === '' ? null : Number(draft.paragraphIndex),
        category: draftCategory,
        title: draftTitle.trim(),
        body: draftBody.trim(),
        ai_assisted: draftAi,
      };
      const created = isStudent
        ? await apiV2.createQuestion(workspaceId, payload)
        : await apiV2.createIssue(workspaceId, payload);
      setDraft(null);
      setDraftAi(false);
      setBoxMode(false);
      onIssueCreated(created);
      onNotify(
        isStudent
          ? `已在第 ${draft.page} 页提交提问，并自动同步至批注版 PDF`
          : `已在第 ${draft.page} 页创建 PDF 坐标批注`,
      );
    } catch (err) {
      setSubmitError(
        err instanceof ApiError
          ? err.message
          : isStudent
            ? '提交提问失败，请重试'
            : '创建 PDF 批注失败，请重试',
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section
      ref={stageRef}
      className="pdf-stage"
      aria-label="原生 PDF 虚拟化批注画布"
      data-pdf-canvas="true"
      data-pdf-page-count={pageCount}
      data-pdf-rendered-pages={mountedSet.size}
      data-pdf-current-page={currentPageDisplay}
    >
      <div className="pdf-toolbar" role="toolbar" aria-label="原生 PDF 阅读与批注控制">
        <div className="pdf-toolbar-group">
          <button
            type="button"
            className="icon-btn"
            aria-label="上一页"
            disabled={currentPageDisplay <= 1}
            onClick={() => jumpToPage(currentPageDisplay - 1)}
          >
            <ChevronLeft size={14} strokeWidth={1.75} />
          </button>
          <label className="doc-page-select-wrap mono">
            <span className="sr-only">跳转 PDF 页码</span>
            <select
              className="doc-page-select mono"
              aria-label="跳转 PDF 页码"
              value={currentPageDisplay}
              onChange={(e) => jumpToPage(Number(e.target.value))}
            >
              {Array.from({ length: Math.max(1, pageCount) }, (_, idx) => idx + 1).map((p) => (
                <option key={p} value={p}>
                  P{p} / {pageCount || 1}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="icon-btn"
            aria-label="下一页"
            disabled={currentPageDisplay >= pageCount}
            onClick={() => jumpToPage(currentPageDisplay + 1)}
          >
            <ChevronRight size={14} strokeWidth={1.75} />
          </button>
        </div>

        <div className="pdf-toolbar-group">
          <button
            type="button"
            className="icon-btn"
            aria-label="缩小页面"
            disabled={zoom <= 0.75}
            onClick={() => setZoom((z) => Math.max(0.75, Math.round((z - 0.15) * 100) / 100))}
          >
            <ZoomOut size={14} strokeWidth={1.65} />
          </button>
          <span className="pdf-zoom-label mono">{Math.round(zoom * 100)}%</span>
          <button
            type="button"
            className="icon-btn"
            aria-label="放大页面"
            disabled={zoom >= 1.25}
            onClick={() => setZoom((z) => Math.min(1.25, Math.round((z + 0.15) * 100) / 100))}
          >
            <ZoomIn size={14} strokeWidth={1.65} />
          </button>
          {canAnnotate && (
            <button
              type="button"
              className="btn-subtle"
              aria-pressed={boxMode}
              onClick={() => {
                setBoxMode((prev) => !prev);
                setSelectionHint(null);
              }}
            >
              {boxMode ? <Crosshair size={12} strokeWidth={1.65} /> : <MousePointer2 size={12} strokeWidth={1.65} />}
              <span>{boxMode ? '退出框选' : isStudent ? '框选向导师提问' : '框选建批注'}</span>
            </button>
          )}
        </div>
      </div>

      {canAnnotate && selectionHint && (
        <div className="pdf-selection-bar" role="status">
          <span className="pdf-selection-excerpt">
            已选第 {selectionHint.page} 页文本：「{selectionHint.excerpt.slice(0, 48)}
            {selectionHint.excerpt.length > 48 ? '…' : ''}」
          </span>
          <div className="action-row-ops">
            <button
              type="button"
              className="btn-subtle"
              onClick={() => openDraftDialog(selectionHint)}
            >
              <MessageSquarePlus size={12} strokeWidth={1.65} />
              <span>{isStudent ? '针对选区提问' : '新建坐标批注'}</span>
            </button>
            <button
              type="button"
              className="btn-subtle"
              onClick={() => setSelectionHint(null)}
            >
              取消
            </button>
          </div>
        </div>
      )}

      {loadError ? (
        <div className="fault-banner" role="alert">
          <div>{loadError}</div>
        </div>
      ) : loading || !pdfDoc ? (
        <div className="empty-state">
          <Loader2 size={16} style={{ display: 'inline', verticalAlign: '-3px', marginRight: 6 }} />
          <span>正在按分片加载原版 PDF…</span>
        </div>
      ) : (
        <div className="pdf-pages-list">
          {Array.from({ length: pageCount }, (_, idx) => idx + 1).map((pageNo) => (
            <PdfPageSlot
              key={pageNo}
              pdfDoc={pdfDoc}
              pageNo={pageNo}
              width={pageWidth}
              aspectRatio={aspectRatio}
              shouldRender={mountedSet.has(pageNo)}
              overlays={overlaysByPage.get(pageNo) ?? []}
              paragraphs={paragraphsByPage.get(pageNo) ?? []}
              workspaceId={workspaceId}
              versionId={version.id}
              versionNo={version.version_no}
              actorRole={actorRole}
              activeIssueId={activeIssueId}
              activeBubbleParaIndex={activeBubbleParaIndex}
              boxMode={boxMode}
              canAnnotate={canAnnotate}
              onSelectIssue={onSelectIssue}
              onOpenBubble={(idx) => {
                setSelectionHint(null);
                setActiveBubbleParaIndex(idx);
              }}
              onCloseBubble={() => setActiveBubbleParaIndex(null)}
              onIssueCreated={onIssueCreated}
              onNotify={onNotify}
              onBoxDraft={handleBoxDraft}
              onTextSelection={handleTextSelection}
              onRegisterNode={registerPageNode}
            />
          ))}
        </div>
      )}

      <ModalDialog
        open={draft !== null}
        title={
          draft
            ? isStudent
              ? `在第 ${draft.page} 页向导师提问`
              : `新建第 ${draft.page} 页 PDF 批注`
            : isStudent
              ? '在 PDF 上向导师提问'
              : '新建 PDF 批注'
        }
        onClose={() => setDraft(null)}
      >
        {draft && (
          <form className="pdf-annot-form" onSubmit={handleCreateSubmit}>
            <div className="pdf-annot-meta mono">
              v{version.version_no} · P{draft.page} · ({draft.bbox.x0.toFixed(2)}, {draft.bbox.y0.toFixed(2)}) → (
              {draft.bbox.x1.toFixed(2)}, {draft.bbox.y1.toFixed(2)})
            </div>
            {submitError && <div className="inline-error" role="alert">{submitError}</div>}
            <div className="form-field">
              <label htmlFor="pdf-annot-category">问题类别</label>
              <select
                id="pdf-annot-category"
                className="form-input"
                value={draftCategory}
                onChange={(e) => setDraftCategory(e.target.value)}
              >
                {['内容', '方法', '逻辑', '其他'].map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-field">
              <label htmlFor="pdf-annot-title">批注标题</label>
              <input
                id="pdf-annot-title"
                className="form-input"
                placeholder="简明指出图表、公式或正文问题"
                maxLength={100}
                value={draftTitle}
                onChange={(e) => setDraftTitle(e.target.value)}
                required
              />
            </div>
            <div className="form-field">
              <label htmlFor="pdf-annot-excerpt">选区摘录（可选，最多 120 字）</label>
              <input
                id="pdf-annot-excerpt"
                className="form-input"
                placeholder="可选摘录或图表说明"
                maxLength={120}
                value={draft.excerpt}
                onChange={(e) => setDraft({ ...draft, excerpt: e.target.value })}
              />
            </div>
            <div className="form-field">
              <label htmlFor="pdf-annot-para">关联段落（图表/空白区可留空）</label>
              <select
                id="pdf-annot-para"
                className="form-input"
                value={draft.paragraphIndex}
                onChange={(e) => setDraft({ ...draft, paragraphIndex: e.target.value })}
              >
                <option value="">不关联段落（图表/公式/留白区）</option>
                {pageParagraphs.map((p) => (
                  <option key={p.index} value={String(p.index)}>
                    ¶{p.index + 1} {p.text.slice(0, 36)}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-field">
              <label htmlFor="pdf-annot-body">修改建议</label>
              <textarea
                id="pdf-annot-body"
                className="form-input"
                rows={4}
                placeholder="详细说明问题原因与建议修改方式"
                maxLength={3000}
                value={draftBody}
                onChange={(e) => setDraftBody(e.target.value)}
                required
              />
            </div>
            <label className="checkbox-inline">
              <input type="checkbox" checked={draftAi} onChange={(e) => setDraftAi(e.target.checked)} />
              <span>{isStudent ? '这个问题使用了 AI 辅助' : '这条意见使用了 AI 辅助'}</span>
            </label>
            <div className="dialog-actions">
              <button type="button" className="btn-subtle" onClick={() => setDraft(null)}>
                取消
              </button>
              <button type="submit" className="cta-primary" disabled={submitting}>
                {submitting ? '正在保存…' : isStudent ? '提交提问' : '发布批注'}
              </button>
            </div>
          </form>
        )}
      </ModalDialog>
    </section>
  );
}
