import { useEffect, useMemo, useRef, useState } from 'react';
import { MessageSquarePlus } from 'lucide-react';
import { InlineAnnotationBubble } from './InlineAnnotationBubble';
import type {
  DocumentParagraph,
  IssueAnchor,
  VersionDetail,
  WorkspaceIssue,
} from '../types/v2';

export interface StructuredDocumentCanvasProps {
  workspaceId: string;
  selectedVersionId: string | null;
  versionDetail: VersionDetail;
  actorRole?: 'student' | 'mentor';
  issues: WorkspaceIssue[];
  issueAnchor: IssueAnchor | null;
  showAnnotationHint?: boolean;
  onSelectIssue: (issue: WorkspaceIssue) => void;
  onIssueCreated?: (issue: WorkspaceIssue) => void;
  onNotify?: (msg: string) => void;
}

const SECTION_LABEL: Record<string, string> = {
  cover: '封面',
  declaration: '独创性声明',
  abstract_cn: '中文摘要',
  abstract_en: '英文摘要',
  toc: '目录',
  introduction: '绪论',
  body: '正文',
  conclusion: '结论',
  references: '参考文献',
  acknowledgements: '致谢',
  appendix: '附录',
};

/**
 * Lightweight text-fallback canvas rendered only when a DOCX version has no preview PDF
 * (e.g. LibreOffice unavailable in runtime). Preserves paragraph-level issue markers and inline annotation.
 */
export function StructuredDocumentCanvas({
  workspaceId,
  versionDetail,
  actorRole = 'mentor',
  issues,
  issueAnchor,
  showAnnotationHint = false,
  onSelectIssue,
  onIssueCreated,
  onNotify,
}: StructuredDocumentCanvasProps) {
  const [draftParagraph, setDraftParagraph] = useState<DocumentParagraph | null>(null);
  const paraRefs = useRef(new Map<number, HTMLDivElement>());

  const canAnnotate = versionDetail.analysis_status === 'completed';

  const issuesByPara = useMemo(() => {
    const map = new Map<number, WorkspaceIssue[]>();
    for (const item of issues) {
      if (item.anchor?.version_id !== versionDetail.id) continue;
      const idx = item.anchor?.paragraph_index;
      if (typeof idx === 'number') {
        const list = map.get(idx) ?? [];
        list.push(item);
        map.set(idx, list);
      }
    }
    return map;
  }, [issues, versionDetail.id]);

  useEffect(() => {
    const targetIdx =
      issueAnchor && issueAnchor.version_id === versionDetail.id
        ? issueAnchor.paragraph_index
        : null;
    if (typeof targetIdx === 'number') {
      paraRefs.current.get(targetIdx)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, [issueAnchor, versionDetail.id]);

  return (
    <div className="fallback-text-canvas">
      <div className="info-banner" role="status">
        <span>
          当前版本暂未生成 PDF 排版预览，已自动切换为轻量文本兜底视图（仍支持段落定位与
          {actorRole === 'student' ? '内联提问' : '段落批注'}）。
        </span>
      </div>

      {showAnnotationHint && canAnnotate && (
        <div className="fallback-hint">
          点击任意可批注段落右侧按钮即可{actorRole === 'student' ? '发起提问' : '添加批注'}。
        </div>
      )}

      <div className="fallback-para-list">
        {versionDetail.paragraphs.map((para) => {
          const pIssues = issuesByPara.get(para.index) ?? [];
          const highlighted =
            issueAnchor?.version_id === versionDetail.id &&
            issueAnchor?.paragraph_index === para.index;

          return (
            <div
              key={para.index}
              ref={(el) => {
                if (el) paraRefs.current.set(para.index, el);
                else paraRefs.current.delete(para.index);
              }}
              className="fallback-para-row"
              data-highlighted={highlighted ? 'true' : undefined}
              data-has-manual={pIssues.length > 0 ? 'true' : undefined}
            >
              <div className="fallback-para-meta mono">
                <span>#{para.index}</span>
                {para.section && <span>{SECTION_LABEL[para.section] ?? para.section}</span>}
                {para.page_no && <span>P{para.page_no}</span>}
              </div>

              <div className={para.is_heading ? 'fallback-para-heading' : 'fallback-para-text'}>
                {para.text}
              </div>

              <div className="fallback-para-actions">
                {pIssues.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className="badge-pill"
                    data-tone="manual"
                    onClick={() => onSelectIssue(item)}
                  >
                    {item.title}
                  </button>
                ))}
                {canAnnotate && para.annotatable !== false && (
                  <button
                    type="button"
                    className="btn-subtle"
                    onClick={() => setDraftParagraph(para)}
                  >
                    <MessageSquarePlus size={12} strokeWidth={1.75} aria-hidden="true" />
                    <span>{actorRole === 'student' ? '提问' : '批注'}</span>
                  </button>
                )}
              </div>

              {draftParagraph?.index === para.index && (
                <InlineAnnotationBubble
                  workspaceId={workspaceId}
                  versionId={versionDetail.id}
                  versionNo={versionDetail.version_no}
                  actorRole={actorRole}
                  target={{
                    paragraphIndex: para.index,
                    pageNo: para.page_no,
                    text: para.text,
                    bbox: para.normalized_bbox ?? null,
                  }}
                  onClose={() => setDraftParagraph(null)}
                  onNotify={(msg) => onNotify?.(msg)}
                  onCreated={(created) => {
                    setDraftParagraph(null);
                    onIssueCreated?.(created);
                  }}
                />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
