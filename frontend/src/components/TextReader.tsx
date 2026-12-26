import { useEffect, useRef } from 'react';
import type { ParagraphAnchor, VersionDetail } from '../types/v2';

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

interface TextReaderProps {
  versionDetail: VersionDetail;
  focusAnchor: ParagraphAnchor | null;
}

/** Shown only when a Word version has no preview PDF, for example because LibreOffice is unavailable. */
export function TextReader({ versionDetail, focusAnchor }: TextReaderProps) {
  const paraRefs = useRef(new Map<number, HTMLDivElement>());
  const focused = focusAnchor?.version_id === versionDetail.id ? focusAnchor.paragraph_index : null;

  useEffect(() => {
    if (focused !== null) paraRefs.current.get(focused)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [focusAnchor, focused]);

  return (
    <div className="fallback-text-canvas">
      <div className="info-banner" role="status">
        <span>这个版本没有排版预览，下面只显示文字。</span>
      </div>
      <div className="fallback-para-list">
        {versionDetail.paragraphs.map((para) => (
          <div
            key={para.index}
            ref={(el) => {
              if (el) paraRefs.current.set(para.index, el);
              else paraRefs.current.delete(para.index);
            }}
            className="fallback-para-row"
            data-highlighted={focused === para.index ? 'true' : undefined}
          >
            <div className="fallback-para-meta mono">
              <span>#{para.index}</span>
              {para.section && <span>{SECTION_LABEL[para.section] ?? para.section}</span>}
              {para.page_no && <span>P{para.page_no}</span>}
            </div>
            <div className={para.is_heading ? 'fallback-para-heading' : 'fallback-para-text'}>{para.text}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
