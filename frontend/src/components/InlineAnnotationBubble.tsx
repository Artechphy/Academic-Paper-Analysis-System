import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Loader2, Send, X } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import type { NormalizedBbox, WorkspaceIssue } from '../types/v2';

export interface InlineBubbleTarget {
  paragraphIndex: number;
  pageNo: number | null;
  text: string;
  bbox?: NormalizedBbox | null;
}

interface InlineAnnotationBubbleProps {
  workspaceId: string;
  versionId: string;
  versionNo: number;
  actorRole: 'student' | 'mentor';
  target: InlineBubbleTarget;
  flipUp?: boolean;
  onCreated: (issue: WorkspaceIssue) => void;
  onClose: () => void;
  onNotify: (msg: string) => void;
}

export function InlineAnnotationBubble({
  workspaceId,
  versionId,
  versionNo,
  actorRole,
  target,
  flipUp = false,
  onCreated,
  onClose,
  onNotify,
}: InlineAnnotationBubbleProps) {
  const isStudent = actorRole === 'student';
  const [category, setCategory] = useState('内容');
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [aiAssisted, setAiAssisted] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const bubbleRef = useRef<HTMLDivElement | null>(null);
  const titleInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    titleInputRef.current?.focus();
  }, [target.paragraphIndex]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        onClose();
      }
    };
    const onPointerDown = (e: MouseEvent) => {
      const node = bubbleRef.current;
      if (node && !node.contains(e.target as Node)) {
        onClose();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    document.addEventListener('mousedown', onPointerDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      document.removeEventListener('mousedown', onPointerDown);
    };
  }, [onClose]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const cleanTitle = title.trim();
    const cleanBody = body.trim();
    if (!cleanTitle || !cleanBody) return;
    setSubmitting(true);
    setError('');
    try {
      const payload =
        target.bbox && target.pageNo
          ? {
              anchor_kind: 'pdf_bbox' as const,
              version_id: versionId,
              page: target.pageNo,
              bbox: target.bbox,
              excerpt: target.text.trim().slice(0, 120) || undefined,
              paragraph_index: target.paragraphIndex,
              category,
              title: cleanTitle,
              body: cleanBody,
              ai_assisted: aiAssisted,
            }
          : {
              anchor_kind: 'paragraph' as const,
              version_id: versionId,
              paragraph_index: target.paragraphIndex,
              category,
              title: cleanTitle,
              body: cleanBody,
              ai_assisted: aiAssisted,
            };

      const created = isStudent
        ? await apiV2.createQuestion(workspaceId, payload)
        : await apiV2.createIssue(workspaceId, payload);

      onCreated(created);
      onClose();
      onNotify(
        isStudent
          ? `已在${target.pageNo ? `第 ${target.pageNo} 页` : `第 ${target.paragraphIndex + 1} 段`}提交提问，已同步至批注版 PDF`
          : `已在${target.pageNo ? `第 ${target.pageNo} 页` : `第 ${target.paragraphIndex + 1} 段`}发布导师批注`,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : isStudent ? '提交提问失败' : '发布批注失败');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      ref={bubbleRef}
      className="inline-annot-bubble"
      data-role={actorRole}
      data-flip-up={flipUp ? 'true' : undefined}
      role="dialog"
      aria-label={isStudent ? '段落提问气泡' : '段落批注气泡'}
      onClick={(e) => e.stopPropagation()}
      onPointerDown={(e) => e.stopPropagation()}
    >
      <div className="inline-bubble-head">
        <span className="inline-bubble-title">
          {isStudent ? '向导师提问' : '新增导师批注'}
          <span className="inline-bubble-loc mono">
            v{versionNo}
            {target.pageNo ? ` · P${target.pageNo}` : ''} · 段落
          </span>
        </span>
        <button
          type="button"
          className="icon-btn"
          aria-label="关闭编辑气泡"
          onClick={onClose}
        >
          <X size={14} strokeWidth={1.7} aria-hidden="true" />
        </button>
      </div>

      <blockquote className="inline-bubble-quote">
        {target.text.trim().slice(0, 72)}
        {target.text.trim().length > 72 ? '…' : ''}
      </blockquote>

      {error && (
        <div className="inline-error" role="alert">
          {error}
        </div>
      )}

      <form
        className="inline-bubble-form"
        onSubmit={handleSubmit}
        onKeyDown={(e) => {
          if ((e.metaKey || e.ctrlKey) && e.key === 'Enter' && !submitting) {
            e.preventDefault();
            void handleSubmit(e as unknown as FormEvent);
          }
        }}
      >
        <div className="inline-bubble-row">
          <select
            className="form-input inline-bubble-cat"
            aria-label={isStudent ? '提问类别' : '批注类别'}
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          >
            {['内容', '方法', '逻辑', '其他'].map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <input
            ref={titleInputRef}
            className="form-input"
            aria-label={isStudent ? '提问标题' : '批注标题'}
            placeholder={isStudent ? '输入疑问标题…' : '输入批注标题…'}
            maxLength={100}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            required
          />
        </div>

        <textarea
          className="form-input"
          rows={3}
          aria-label={isStudent ? '提问详情' : '修改建议'}
          placeholder={
            isStudent
              ? '写下你对这一段的疑问（Ctrl/⌘ + Enter 快速提交）'
              : '写下批注意见或修改建议（Ctrl/⌘ + Enter 快速提交）'
          }
          maxLength={3000}
          value={body}
          onChange={(e) => setBody(e.target.value)}
          required
        />

        <label className="checkbox-inline">
          <input type="checkbox" checked={aiAssisted} onChange={(e) => setAiAssisted(e.target.checked)} />
          <span>{isStudent ? '这个问题使用了 AI 辅助' : '这条意见使用了 AI 辅助'}</span>
        </label>

        <div className="inline-bubble-actions">
          <span className="inline-bubble-hint">提交后自动渲染至批注版 PDF</span>
          <button type="submit" className="cta-accent" disabled={submitting}>
            {submitting ? (
              <Loader2 size={13} strokeWidth={1.9} className="spin-icon" aria-hidden="true" />
            ) : (
              <Send size={13} strokeWidth={1.8} aria-hidden="true" />
            )}
            <span>{submitting ? '提交中…' : isStudent ? '提交提问' : '发布批注'}</span>
          </button>
        </div>
      </form>
    </div>
  );
}
