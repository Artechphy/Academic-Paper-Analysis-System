import { IssuePanel, type DiscussionProps } from './IssuePanel';
import { ReportAnalyticsPanel } from './ReportAnalyticsPanel';
import { StructuredDocumentCanvas } from './StructuredDocumentCanvas';
import { SubmissionHistorySection } from './SubmissionPanel';
import { MaterialButton } from './TaskMaterials';
import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CalendarClock,
  ChevronDown,
  ChevronUp,
  ClipboardList,
  FileText,
  Loader2,
  MessageSquarePlus,
  Send,
  ShieldCheck,
  Upload,
  Wand2,
} from 'lucide-react';
import type {
  FinalReview,
  FormalSubmission,
  IssueAnchor,
  PaperTask,
  RealtimeConnectionState,
  SpecSnapshot,
  VersionDetail,
  WorkspaceIssue,
  WorkspaceSummary,
} from '../types/v2';

interface WorkspaceReaderViewProps {
  issueAnchor: IssueAnchor | null;
  issues: WorkspaceIssue[];
  workspace: WorkspaceSummary;
  task: PaperTask | null;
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
  onOpenAnnotatedPreview: () => void;
  onOpenInteractiveReader: () => void;
  onSelectIssue: (issue: WorkspaceIssue) => void;
  onIssueCreated: (issue: WorkspaceIssue) => void;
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

function formatDeadlineInfo(iso: string | null | undefined): {
  formatted: string;
  badge: string;
  tone: 'danger' | 'warn' | 'accent';
} | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) {
    return { formatted: iso, badge: '', tone: 'accent' };
  }
  const formatted = d.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
  const diffMs = d.getTime() - Date.now();
  if (diffMs <= 0) {
    return { formatted, badge: '已过截止时间', tone: 'danger' };
  }
  const hours = Math.ceil(diffMs / 3600000);
  if (hours <= 24) {
    return { formatted, badge: `剩余 ${hours} 小时`, tone: 'danger' };
  }
  const days = Math.ceil(diffMs / 86400000);
  if (days <= 7) {
    return { formatted, badge: `剩余 ${days} 天`, tone: 'warn' };
  }
  return { formatted, badge: `剩余 ${days} 天`, tone: 'accent' };
}

export function WorkspaceReaderView({
  workspace,
  task,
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
  onOpenAnnotatedPreview,
  onOpenInteractiveReader,
  onSelectIssue,
  onIssueCreated,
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
  issues,
}: WorkspaceReaderViewProps) {
  const [showStructuredText, setShowStructuredText] = useState(false);
  const [showAnalytics, setShowAnalytics] = useState(false);

  const selectedRun = versionDetail?.runs.find((run) => run.id === versionDetail.run_id);
  const basis = selectedRun ?? snapshot;
  const renderSummary = versionDetail?.render_summary ?? null;

  useEffect(() => {
    setShowStructuredText(false);
    setShowAnalytics(false);
  }, [versionDetail?.id, renderSummary?.render_doc_id]);

  const activeViolation =
    activeViolationId && versionDetail
      ? (versionDetail.violations.find((v) => v.id === activeViolationId) ?? null)
      : null;

  const location =
    issueAnchor &&
    issueAnchor.version_id === versionDetail?.id &&
    issueAnchor.run_id === versionDetail.run_id
      ? issueAnchor
      : null;

  useEffect(() => {
    if (activeViolation || (location && location.anchor_kind !== 'pdf_bbox')) {
      setShowStructuredText(true);
    }
  }, [activeViolation, location]);

  const isProcessing =
    versionDetail?.analysis_status === 'pending' || versionDetail?.analysis_status === 'running';
  const isParseFailed =
    versionDetail?.analysis_status === 'failed' || versionDetail?.verdict === 'error';

  const blockCounts = renderSummary?.block_counts ?? {};
  const figureCount = blockCounts.figure ?? 0;
  const tableCount = blockCounts.table ?? 0;
  const flow = renderSummary?.pagination_source === 'flow';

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

        {task && (() => {
          const deadline = formatDeadlineInfo(task.submit_deadline);
          const reviewDeadline = formatDeadlineInfo(task.review_deadline);
          const allowedFormats = (task.submission_policy?.formats ?? ['docx', 'pdf'])
            .map((fmt) => fmt.toUpperCase())
            .join(' / ');
          const allowResubmit = task.submission_policy?.allow_resubmit ?? true;
          return (
            <section className="task-req-banner" aria-label="任务提交截止与要求">
              <div className="task-req-row">
                {deadline && (
                  <div className="task-deadline-block" data-tone={deadline.tone}>
                    <CalendarClock size={15} strokeWidth={1.85} aria-hidden="true" />
                    <span className="task-deadline-label">提交截止</span>
                    <strong className="task-deadline-value mono">{deadline.formatted}</strong>
                    {deadline.badge && (
                      <span className="deadline-pill" data-tone={deadline.tone}>
                        {deadline.badge}
                      </span>
                    )}
                  </div>
                )}
                {reviewDeadline && (
                  <span className="task-req-meta mono">评审截止：{reviewDeadline.formatted}</span>
                )}
              </div>

              <div className="task-req-detail">
                <span className="task-req-tag">
                  <ClipboardList size={13} strokeWidth={1.75} aria-hidden="true" />
                  <strong>提交要求</strong>
                </span>
                <span className="task-req-chip mono">允许格式：{allowedFormats}</span>
                <span className="task-req-chip">
                  {allowResubmit ? '退回后允许重新提交' : '仅支持单次正式提交'}
                </span>
                {task.active_spec_version && (
                  <span className="task-req-chip mono">生效规范 v{task.active_spec_version}</span>
                )}
              </div>

              {task.description?.trim() && (
                <p className="task-req-desc">{task.description.trim()}</p>
              )}
            </section>
          );
        })()}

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
            <span className="prop-val prop-val-inline">
              <span className="mono">
                共 {workspace.versions.length} 版
                {flow ? ' · 按文档顺序' : renderSummary?.page_count ? ` · ${renderSummary.page_count} 页` : ''}
                {figureCount > 0 || tableCount > 0
                  ? ` · ${figureCount} 图 ${tableCount} 表`
                  : ''}
              </span>
              {versionDetail && versionDetail.analysis_status === 'completed' && !isParseFailed && (
                <button
                  type="button"
                  className="btn-subtle btn-reader-entry"
                  onClick={onOpenInteractiveReader}
                >
                  <MessageSquarePlus size={12} strokeWidth={1.75} aria-hidden="true" />
                  <span>{canUpload ? '打开原文渲染页（+ 提问）' : '打开原文渲染页（+ 批注）'}</span>
                </button>
              )}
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
        <div className="empty-state">正在加载检测报告与分析结果…</div>
      ) : versionDetail && !isParseFailed && !isProcessing ? (
        <>
          <section className="structured-drawer" aria-label="格式检测分析报告折叠区">
            <button
              type="button"
              className="structured-drawer-toggle"
              aria-expanded={showAnalytics}
              onClick={() => setShowAnalytics((open) => !open)}
            >
              <span className="structured-drawer-title">
                <ClipboardList size={14} strokeWidth={1.65} aria-hidden="true" />
                <span>检测分析仪表盘与诊断报告</span>
                <span className="structured-drawer-meta mono">
                  {versionDetail.error_count} 错误 · {versionDetail.warning_count} 警告
                  {versionDetail.score !== null ? ` · ${versionDetail.score.toFixed(0)} 分` : ''}
                </span>
              </span>
              <span className="structured-drawer-action">
                <span>{showAnalytics ? '收起分析' : '展开分析'}</span>
                {showAnalytics ? (
                  <ChevronUp size={15} strokeWidth={1.75} aria-hidden="true" />
                ) : (
                  <ChevronDown size={15} strokeWidth={1.75} aria-hidden="true" />
                )}
              </span>
            </button>

            {showAnalytics && (
              <div className="structured-drawer-body">
                <ReportAnalyticsPanel
                  workspace={workspace}
                  snapshot={snapshot}
                  versionDetail={versionDetail}
                  issues={issues}
                  onOpenAnnotatedPreview={onOpenAnnotatedPreview}
                  onSelectViolation={(vid) => onSelectViolation(vid)}
                  onSelectVersion={onSelectVersion}
                />
              </div>
            )}
          </section>

          <section className="structured-drawer" aria-label="论文结构化原文折叠区">
            <button
              type="button"
              className="structured-drawer-toggle"
              aria-expanded={showStructuredText}
              onClick={() => setShowStructuredText((open) => !open)}
            >
              <span className="structured-drawer-title">
                <FileText size={14} strokeWidth={1.65} aria-hidden="true" />
                <span>论文结构化原文与段落定位</span>
                <span className="structured-drawer-meta mono">
                  {flow ? '流式全文' : renderSummary?.page_count ? `${renderSummary.page_count} 页` : `${versionDetail.paragraphs.length} 段`}
                  {figureCount > 0 || tableCount > 0 ? ` · ${figureCount} 图 ${tableCount} 表` : ''}
                </span>
              </span>
              <span className="structured-drawer-action">
                <span>{showStructuredText ? '收起原文' : '展开原文'}</span>
                {showStructuredText ? (
                  <ChevronUp size={15} strokeWidth={1.75} aria-hidden="true" />
                ) : (
                  <ChevronDown size={15} strokeWidth={1.75} aria-hidden="true" />
                )}
              </span>
            </button>

            {showStructuredText && (
              <div className="structured-drawer-body">
                <StructuredDocumentCanvas
                  workspaceId={workspace.id}
                  selectedVersionId={selectedVersionId}
                  versionDetail={versionDetail}
                  actorRole={canUpload ? 'student' : 'mentor'}
                  issues={issues}
                  issueAnchor={issueAnchor}
                  activeViolationId={activeViolationId}
                  onSelectViolation={onSelectViolation}
                  onSelectIssue={onSelectIssue}
                  onIssueCreated={onIssueCreated}
                  onNotify={onNotify}
                />
              </div>
            )}
          </section>
        </>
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
