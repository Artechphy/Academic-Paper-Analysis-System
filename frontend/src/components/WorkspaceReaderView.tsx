import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, FileText, Loader2, ShieldCheck, Upload } from 'lucide-react';
import type { SpecSnapshot, VersionDetail, WorkspaceSummary } from '../types/v2';

interface WorkspaceReaderViewProps {
  workspace: WorkspaceSummary;
  snapshot: SpecSnapshot | null;
  selectedVersionId: string | null;
  versionDetail: VersionDetail | null;
  loadingVersion: boolean;
  canUpload: boolean;
  onSelectVersion: (versionId: string) => void;
  onOpenUpload: () => void;
  activeViolationId: string | null;
  onSelectViolation: (violationId: string | null) => void;
}

const VERDICT_LABEL: Record<string, string> = {
  pass: '自动检测通过（辅助）',
  fail: '存在待修格式项（辅助）',
  error: '文档解析失败',
};

export function WorkspaceReaderView({
  workspace,
  snapshot,
  selectedVersionId,
  versionDetail,
  loadingVersion,
  canUpload,
  onSelectVersion,
  onOpenUpload,
  activeViolationId,
  onSelectViolation,
}: WorkspaceReaderViewProps) {
  const paraRefs = useRef<Record<number, HTMLDivElement | null>>({});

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

  const activeParagraphIndex = useMemo(() => {
    if (!activeViolationId || !versionDetail) return null;
    const hit = versionDetail.violations.find((v) => v.id === activeViolationId);
    return typeof hit?.location?.paragraph_index === 'number'
      ? hit.location.paragraph_index
      : null;
  }, [activeViolationId, versionDetail]);

  useEffect(() => {
    if (activeParagraphIndex !== null) {
      const node = paraRefs.current[activeParagraphIndex];
      node?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, [activeParagraphIndex]);

  const isProcessing =
    versionDetail?.analysis_status === 'pending' || versionDetail?.analysis_status === 'running';
  const isParseFailed =
    versionDetail?.analysis_status === 'failed' || versionDetail?.verdict === 'error';

  return (
    <div className="doc-page">
      <header className="doc-header">
        <div className="doc-eyebrow">
          <span>{workspace.task_title}</span>
          <span>·</span>
          <span>作者：{workspace.student_name}</span>
          {versionDetail && (
            <>
              <span>·</span>
              <span className="mono">v{versionDetail.version_no}</span>
            </>
          )}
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
              {snapshot ? (
                <>
                  <span>{snapshot.name}</span>
                  <span className="mono">({snapshot.sha256.slice(0, 8)})</span>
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
              {workspace.latest_valid_version_id ? ' · 保留有效版本' : ''}
            </span>
          </div>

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
            <span className="prop-val">
              <span className="status-inline">
                <span className="status-dot" data-tone="muted" />
                草稿阶段（未正式提交）
              </span>
            </span>
          </div>
        </div>
      </header>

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
      ) : versionDetail && versionDetail.paragraphs.length > 0 ? (
        <article className="doc-stream" aria-label="论文结构化正文预览">
          {versionDetail.paragraphs.slice(0, 260).map((para) => {
            const linkedIds = violationsByParagraph.get(para.index) ?? [];
            const hasIssue = linkedIds.length > 0;
            const isActive = activeParagraphIndex === para.index;
            return (
              <div
                key={para.index}
                ref={(el) => {
                  paraRefs.current[para.index] = el;
                }}
                className="doc-para"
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
                {hasIssue && (
                  <span className="doc-para-meta">
                    {linkedIds.length} 项格式提示
                    {para.page_no ? ` · P${para.page_no}` : ''}
                  </span>
                )}
              </div>
            );
          })}
          {versionDetail.paragraphs.length > 260 && (
            <div className="empty-state">
              已展示前 260 段结构化正文（全文共 {versionDetail.paragraphs.length} 段），全部格式问题均已在右侧检查器列出。
            </div>
          )}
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
  versionDetail: VersionDetail | null;
  activeViolationId: string | null;
  onSelectViolation: (violationId: string | null) => void;
}

export function WorkspaceInspector({
  versionDetail,
  activeViolationId,
  onSelectViolation,
}: WorkspaceInspectorProps) {
  const [tab, setTab] = useState<'rulebook' | 'violations'>('rulebook');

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
      <div style={{ display: 'flex', gap: 6 }}>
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
      </div>

      {versionDetail.analysis_status === 'failed' || versionDetail.verdict === 'error' ? (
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
