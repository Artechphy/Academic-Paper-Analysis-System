import { lazy, Suspense } from 'react';
import { AiMark } from './Declarations';
import { PaperWithReport } from './FormatCheck';
import { SelfCheckList } from './SelfCheckList';
import { SubmissionHistorySection } from './SubmissionPanel';
import { MaterialButton } from './TaskMaterials';
import { TextReader } from './TextReader';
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

const PdfReader = lazy(() => import('./PdfReader').then((mod) => ({ default: mod.PdfReader })));
import type {
  FormalSubmission,
  PaperTask,
  PaperFocus,
  RealtimeConnectionState,
  SpecSnapshot,
  VersionDetail,
  WorkspaceSummary,
} from '../types/v2';

interface WorkspaceReaderViewProps {
  focusAnchor: PaperFocus | null;
  workspace: WorkspaceSummary;
  task: PaperTask | null;
  snapshot: SpecSnapshot | null;
  selectedVersionId: string | null;
  versionDetail: VersionDetail | null;
  loadingVersion: boolean;
  realtimeState?: RealtimeConnectionState;
  canUpload: boolean;
  submissions: FormalSubmission[];
  onOpenSubmit: () => void;
  onOpenSpecDiff: () => void;
  onLocate: (anchor: PaperFocus) => void;
  onNotify: (msg: string) => void;
  onSelectVersion: (versionId: string) => void;
  onOpenUpload: () => void;
  onReanalyze: (versionId: string) => void;
  onBackToBatch?: () => void;
  reanalyzing: boolean;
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
  onOpenSubmit,
  onOpenSpecDiff,
  onLocate,
  onNotify,
  onSelectVersion,
  onOpenUpload,
  onReanalyze,
  reanalyzing,
  onBackToBatch,
  focusAnchor,
}: WorkspaceReaderViewProps) {
  const renderSummary = versionDetail?.render_summary ?? null;
  // Papers reviewed or returned before those features were retired keep the rules they had.
  const last = submissions[0];
  const isSubmitted =
    last?.snapshot.version_id === versionDetail?.id && last?.snapshot.spec_snapshot_id === task?.active_spec_snapshot_id;
  const canSubmit =
    !last ||
    (!isSubmitted &&
      workspace.status !== 'reviewed' &&
      (workspace.status === 'revision_requested' || (task?.submission_policy?.allow_resubmit ?? true)));

  const usePdfCanvas = Boolean(
    versionDetail &&
      (versionDetail.file_ext === 'pdf' || versionDetail.preview_pdf_ready),
  );

  const isProcessing =
    versionDetail?.analysis_status === 'pending' || versionDetail?.analysis_status === 'running';
  const isParseFailed = versionDetail?.analysis_status === 'failed';

  const blockCounts = renderSummary?.block_counts ?? {};
  const figureCount = blockCounts.figure ?? 0;
  const tableCount = blockCounts.table ?? 0;
  const flow = renderSummary?.pagination_source === 'flow';

  return (
    <div className="doc-page paper-page">
      <div className="paper-top">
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
                </div>

                <div className="task-req-detail">
                  <span className="task-req-tag">
                    <ClipboardList size={13} strokeWidth={1.75} aria-hidden="true" />
                    <strong>提交要求</strong>
                  </span>
                  <span className="task-req-chip mono">允许格式：{allowedFormats}</span>
                  <span className="task-req-chip">
                    {allowResubmit ? '截止前可以重新提交' : '只能提交一次'}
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
                  <span>
                    {snapshot.name} <span className="mono">v{snapshot.version}</span>
                  </span>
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
              <span className="prop-key">提交</span>
              <span className="prop-val prop-val-inline">
                <span className="status-inline" data-tone={submissions.length > 0 ? 'ok' : undefined}>
                  <span className="status-dot" data-tone={submissions.length > 0 ? 'ok' : 'muted'} />
                  {submissions.length > 0
                    ? `已提交 v${submissions[0].snapshot.version_no}（第 ${submissions[0].sequence} 次）`
                    : '未提交'}
                </span>
                {canUpload && versionDetail && canSubmit && (
                  <button type="button" className="btn-subtle" onClick={onOpenSubmit}>
                    <Send size={12} strokeWidth={1.65} />
                    <span>{submissions.length > 0 ? `改为提交 v${versionDetail.version_no}` : `正式提交 v${versionDetail.version_no}`}</span>
                  </button>
                )}
              </span>
            </div>
          </div>
        </header>

        <SubmissionHistorySection
          workspaceId={workspace.id}
          submissions={submissions}
          onNotify={onNotify}
        />

        {isProcessing && (
          <div className="info-banner" role="status">
            <span>
              正在解析 <strong className="mono">v{versionDetail?.version_no}</strong>
              ，完成后页面会自动刷新，届时可以在线阅读。{canUpload && '不必等待解析，现在就可以正式提交。'}
            </span>
          </div>
        )}

        {isParseFailed && (
          <div className="fault-banner" role="alert">
            <div>
              <div className="fault-banner-title">
                <AlertTriangle size={14} style={{ display: 'inline', verticalAlign: '-2px', marginRight: 5 }} />
                这一版解析失败，无法在线阅读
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
      </div>

      {versionDetail ? (
        <PaperWithReport
          key={versionDetail.id}
          workspaceId={workspace.id}
          version={versionDetail}
          student={canUpload}
          submitted={submissions.some((item) => item.snapshot.version_id === versionDetail.id)}
          onLocate={onLocate}
          onNotify={onNotify}
          onBackToBatch={onBackToBatch}
        >
          {!isParseFailed && !isProcessing && (
            <section className="unified-reader-stage" aria-label="论文阅读">
              {usePdfCanvas ? (
                <Suspense fallback={<div className="empty-state">正在加载论文…</div>}>
                  <PdfReader workspaceId={workspace.id} version={versionDetail} focusAnchor={focusAnchor} />
                </Suspense>
              ) : (
                <TextReader versionDetail={versionDetail} focusAnchor={focusAnchor} />
              )}
            </section>
          )}
        </PaperWithReport>
      ) : workspace.versions.length === 0 ? (
        <div className="empty-state">
          <p style={{ margin: '0 0 12px' }}>当前工作空间尚未上传论文稿件，支持 .docx 与 .pdf 格式。</p>
          {canUpload && (
            <button type="button" className="cta-primary cta-lg" onClick={onOpenUpload}>
              <Upload size={14} strokeWidth={1.65} />
              <span>上传首版论文</span>
            </button>
          )}
        </div>
      ) : loadingVersion ? (
        <div className="empty-state">正在加载论文…</div>
      ) : null}
    </div>
  );
}
