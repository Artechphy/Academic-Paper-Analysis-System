import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Loader2, ZoomIn, ZoomOut } from 'lucide-react';
import {
  GlobalWorkerOptions,
  TextLayer,
  getDocument,
  type PDFDocumentProxy,
  type RenderTask,
} from 'pdfjs-dist';
import { apiV2, getStoredToken } from '../api/v2';
import type { NormalizedBbox, PaperFocus, VersionDetail } from '../types/v2';

GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.min.mjs',
  import.meta.url,
).toString();

interface PdfReaderProps {
  workspaceId: string;
  version: VersionDetail;
  focusAnchor: PaperFocus | null;
}

function PdfPageSlot({
  pdfDoc,
  pageNo,
  width,
  aspectRatio,
  shouldRender,
  mark,
  onRegisterNode,
}: {
  pdfDoc: PDFDocumentProxy;
  pageNo: number;
  width: number;
  aspectRatio: number;
  shouldRender: boolean;
  mark: NormalizedBbox | null;
  onRegisterNode: (pageNo: number, node: HTMLDivElement | null) => void;
}) {
  const slotRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const textLayerRef = useRef<HTMLDivElement | null>(null);
  const [rendered, setRendered] = useState(false);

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

  return (
    <div
      ref={slotRef}
      className="pdf-page-slot"
      data-pdf-page={pageNo}
      data-pdf-rendered={shouldRender && rendered ? 'true' : 'false'}
      style={{
        width: `${width}px`,
        height: `${height}px`,
        containIntrinsicSize: `auto ${width}px ${height}px`,
      }}
    >
      {shouldRender ? (
        <>
          <canvas ref={canvasRef} className="pdf-page-canvas" />
          <div ref={textLayerRef} className="pdf-text-layer" />
        </>
      ) : (
        <div className="pdf-page-placeholder mono">P{pageNo}</div>
      )}
      {mark && (
        <div
          className="pdf-mark"
          style={{
            left: `${mark.x0 * 100}%`,
            top: `${mark.y0 * 100}%`,
            width: `${(mark.x1 - mark.x0) * 100}%`,
            height: `${(mark.y1 - mark.y0) * 100}%`,
          }}
        />
      )}
      <span className="pdf-page-badge mono">P{pageNo}</span>
    </div>
  );
}

export function PdfReader({ workspaceId, version, focusAnchor }: PdfReaderProps) {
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
  const [visiblePages, setVisiblePages] = useState<number[]>([1]);
  const [focusPage, setFocusPage] = useState<number>(1);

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
        setLoadError(msg.includes('409') ? '原版 PDF 不可用或已失效，请刷新页面重试' : `原版 PDF 加载失败：${msg}`);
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
    (targetPage: number, mark?: NormalizedBbox) => {
      const clamped = Math.min(Math.max(1, targetPage), Math.max(1, pageCount));
      setFocusPage(clamped);
      setVisiblePages([clamped]);
      const node = pageNodesRef.current.get(clamped);
      if (node) {
        const scroller = mark ? node.closest('.doc-scroller') : null;
        if (mark && scroller) {
          // Put the place in the upper part of the screen, with some of the text before it.
          const markTop = node.getBoundingClientRect().top + mark.y0 * node.clientHeight;
          const above = scroller.getBoundingClientRect().top + scroller.clientHeight * 0.25;
          scroller.scrollBy({ top: markTop - above, behavior: 'instant' });
        } else {
          node.scrollIntoView({ behavior: 'auto', block: 'start' });
        }
      }
    },
    [pageCount],
  );

  // Scroll to the place when focusAnchor belongs to the currently displayed version.
  const focused = focusAnchor?.version_id === version.id ? focusAnchor.place : null;
  useEffect(() => {
    if (focused) jumpToPage(focused.page_no, focused.bbox);
  }, [focusAnchor, focused, jumpToPage]);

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

  return (
    <section
      ref={stageRef}
      className="pdf-stage"
      aria-label="论文原文"
      data-pdf-canvas="true"
      data-pdf-page-count={pageCount}
      data-pdf-rendered-pages={mountedSet.size}
      data-pdf-current-page={currentPageDisplay}
    >
      <div className="pdf-toolbar" role="toolbar" aria-label="翻页和缩放">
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
        </div>
      </div>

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
              mark={focused?.page_no === pageNo ? focused.bbox : null}
              onRegisterNode={registerPageNode}
            />
          ))}
        </div>
      )}

    </section>
  );
}
