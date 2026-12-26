import { lazy, Suspense } from 'react';
import { AiMark } from './Declarations';
import { VersionCheckPanel } from './FormatCheck';
import { DraftReview } from './DraftReview';
import { IssuePanel, type DiscussionProps } from './IssuePanel';
import { SelfCheckList } from './SelfCheckList';
import { StructuredDocumentCanvas } from './StructuredDocumentCanvas';
import { SubmissionHistorySection } from './SubmissionPanel';
import { MaterialButton } from './TaskMaterials';
import {
  AlertTriangle,
  CalendarClock,
  ClipboardList,
  FileText,
  Loader2,
  Send,
  ShieldCheck,
  Upload,
} from 'lucide-react';

const PdfAnnotationCanvas = lazy(() =>
  import('./PdfAnnotationCanvas').then((mod) => ({ default: mod.PdfAnnotationCanvas })),
);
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

const CONCLUSION_META = {
  approved: { tone: 'ok', text: '终评通过' },
  revision_requested: { tone: 'warn', text: '退回修改（可重新正式提交）' },
  rejected: { tone: 'danger', text: '终评不通过' },
} as const;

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
  onLocate: (anchor: IssueAnchor) => void;
  onSelectIssue: (issue: WorkspaceIssue) => void;
  onIssueCreated: (issue: WorkspaceIssue) => void;
  onNotify: (msg: string) => void;
  onSelectVersion: (versionId: string) => void;
  onOpenUpload: () => void;
  onReanalyze: (versionId: string) => void;
  reanalyzing: boolean;
  activeIssueId: string | null;
}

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
  onLocate,
  onSelectIssue,
  onIssueCreated,
  onNotify,
  onSelectVersion,
  onOpenUpload,
  onReanalyze,
  reanalyzing,
  activeIssueId,
  issueAnchor,
  issues,
}: WorkspaceReaderViewProps) {
  const renderSummary = versionDetail?.render_summary ?? null;

  const usePdfCanvas = Boolean(
    versionDetail &&
      (versionDetail.file_ext === 'pdf' || versionDetail.preview_pdf_ready),
  );
  const canAnnotateCanvas = versionDetail?.analysis_status === 'completed';

  const isProcessing =
    versionDetail?.analysis_status === 'pending' || versionDetail?.analysis_status === 'running';
  const isParseFailed = versionDetail?.analysis_status === 'failed';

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
              <AiMark show={versionDetail.ai_assisted} />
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
              当前规范
            </span>
            <span className="prop-val">
              {snapshot ? (
                <>
                  <span>{snapshot.name}</span>
                  <span className="mono">v{snapshot.version}</span>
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
                {versionDetail?.preview_page_count
                  ? ` · ${versionDetail.preview_page_count} 页`
                  : flow
                    ? ' · 按文档顺序'
                    : renderSummary?.page_count
                      ? ` · ${renderSummary.page_count} 页`
                      : ''}
                {figureCount > 0 || tableCount > 0
                  ? ` · ${figureCount} 图 ${tableCount} 表`
                  : ''}
                {versionDetail?.file_ext === 'docx' && versionDetail.preview_pdf_ready
                  ? ' · DOCX 排版预览'
                  : ''}
              </span>
            </span>
          </div>

          <div className="prop-row">
            <span className="prop-key">文档解析</span>
            <span className="prop-val">
              {isProcessing ? (
                <span className="status-inline">
                  <Loader2 size={12} /> 正在解析…
                </span>
              ) : isParseFailed ? (
                <span className="status-inline" data-tone="danger">
                  <span className="status-dot" data-tone="danger" />
                  解析失败
                </span>
              ) : versionDetail ? (
                <span className="status-inline" data-tone="ok">
                  <span className="status-dot" data-tone="ok" />
                  完成
                </span>
              ) : (
                <span className="status-inline">尚未上传版本</span>
              )}
            </span>
          </div>

          <div className="prop-row">
            <span className="prop-key">终评</span>
            <span className="prop-val prop-val-inline">
              {(() => {
                const latestSub = submissions[0];
                const conclusion = latestSub?.conclusion;
                if (conclusion?.state === 'final' && conclusion.verdict) {
                  const { tone, text } = CONCLUSION_META[conclusion.verdict];
                  return (
                    <span className="status-inline" data-tone={tone}>
                      <span className="status-dot" data-tone={tone} />
                      {text}
                      {conclusion.weighted_score !== null ? ` · ${conclusion.weighted_score} 分` : ''}
                    </span>
                  );
                }
                if (latestSub) {
                  return (
                    <span className="status-inline" data-tone="auto">
                      <span className="status-dot" data-tone="auto" />
                      已正式提交（#{latestSub.sequence} · {conclusion?.state === 'reviewing' ? '评委评审中' : '待导师终评'}）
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
                workspace.status !== 'reviewed' && (
                  <button type="button" className="btn-subtle" onClick={onOpenSubmit}>
                    <Send size={12} strokeWidth={1.65} />
                    <span>{submissions.length > 0 ? '重新正式提交' : '正式提交定稿'}</span>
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
            正在解析 <strong className="mono">v{versionDetail?.version_no}</strong>
            ，完成后页面会自动刷新，届时可以阅读和提意见。{canUpload && '不必等待解析，现在就可以正式提交。'}
          </span>
        </div>
      )}

      {isParseFailed && (
        <div className="fault-banner" role="alert">
          <div>
            <div className="fault-banner-title">
              <AlertTriangle size={14} style={{ display: 'inline', verticalAlign: '-2px', marginRight: 5 }} />
              这一版解析失败，无法在线阅读和提意见
            </div>
            <div>{versionDetail?.parse_error || '文件可能损坏或格式不受支持。'}</div>
            {canUpload && <div>可以重新解析或上传新版本。文件本身能打开时，也可以直接正式提交。</div>}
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

      {canUpload && workspace.spec_changed && (
        <div className="doc-pager" role="status">
          <span>规范已更新。最新一版是按旧规范上传的，正式提交时以新规范为准，请对照变更检查论文。</span>
          <button type="button" className="btn-subtle" onClick={onOpenSpecDiff}>
            查看变更
          </button>
        </div>
      )}

      {canUpload && versionDetail && !isProcessing &&
        selectedVersionId === versionDetail.id &&
        (isParseFailed || (versionDetail.file_ext === 'docx' && !renderSummary?.pagination_source)) && (
          <div className="doc-pager">
            <span>用 v{versionDetail.version_no} 的原件重新解析，会生成一个新版本，原来的版本保留。</span>
            <button type="button" className="btn-subtle" disabled={reanalyzing}
              onClick={() => onReanalyze(versionDetail.id)}>
              {reanalyzing ? '正在创建版本…' : '重新解析'}
            </button>
          </div>
        )}

      {canUpload && versionDetail && snapshot && snapshot.manual_checklist.length > 0 && (
        <SelfCheckList key={versionDetail.id} versionId={versionDetail.id} items={snapshot.manual_checklist} />
      )}

      {versionDetail && versionDetail.id === selectedVersionId && (
        <VersionCheckPanel
          key={`check-${versionDetail.id}`}
          workspaceId={workspace.id}
          version={versionDetail}
          student={canUpload}
          onLocate={onLocate}
          onNotify={onNotify}
        />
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
        <div className="empty-state">正在加载论文…</div>
      ) : versionDetail && !isParseFailed && !isProcessing ? (
          <section className="unified-reader-stage" aria-label="论文阅读与批注画布">
            {usePdfCanvas ? (
              <Suspense fallback={<div className="empty-state">正在加载 PDF 阅读与批注画布…</div>}>
                <PdfAnnotationCanvas
                  workspaceId={workspace.id}
                  version={versionDetail}
                  issues={issues}
                  canAnnotate={canAnnotateCanvas}
                  actorRole={canUpload ? 'student' : 'mentor'}
                  activeIssueId={activeIssueId}
                  focusAnchor={issueAnchor}
                  onSelectIssue={onSelectIssue}
                  onIssueCreated={onIssueCreated}
                  onNotify={onNotify}
                />
              </Suspense>
            ) : (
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
            )}
          </section>
      ) : null}
    </div>
  );
}

interface WorkspaceInspectorProps {
  discussion: DiscussionProps;
  versionDetail: VersionDetail | null;
  onDraftsChanged: () => void;
}

export function WorkspaceInspector({ versionDetail, discussion, onDraftsChanged }: WorkspaceInspectorProps) {
  return (
    <div className="inspector-scroll scroller">
      {versionDetail && discussion.mentor && (
        <DraftReview
          workspaceId={discussion.workspace.id}
          version={versionDetail}
          onLocate={discussion.onLocate}
          onApproved={() => discussion.onIssuesRefresh?.()}
          onChanged={onDraftsChanged}
        />
      )}
      {versionDetail
        ? <IssuePanel {...discussion} version={versionDetail} />
        : <div className="empty-state">上传论文版本后，此处显示导师批注与提问。</div>}
    </div>
  );
}
