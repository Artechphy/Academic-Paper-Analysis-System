import { Fragment, useCallback, useEffect, useRef, useState } from 'react';
import { Download, FileCheck2, Loader2, PackageCheck } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import type {
  FormatCheckBatch,
  FormatCheckCounts,
  FormatCheckMode,
  FormatCheckResult,
  FormatCheckRow,
  PaperTask,
  ParagraphAnchor,
  VersionDetail,
} from '../types/v2';

const MODE_LABEL: Record<FormatCheckMode, string> = { draft: '中途稿', final: '定稿' };
const TASK_STORAGE_KEY = 'paper_platform_v2_format_task';

export function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function accuracy({ passed, checked, percent }: FormatCheckCounts) {
  return percent === null ? '没有可核对的检查项' : `${passed}/${checked}，${percent}%`;
}

const messageOf = (err: unknown, fallback: string) => (err instanceof ApiError ? err.message : fallback);

/** Loads now, and again every second for as long as `running` says so. */
function usePolled<T>(load: () => Promise<T | null>, running: (value: T) => boolean) {
  const [value, setValue] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  const runningRef = useRef(running);

  useEffect(() => {
    let active = true;
    let timer = 0;
    const run = async () => {
      let again = false;
      try {
        const next = await load();
        if (!active) return;
        setValue(next);
        setError(null);
        again = next !== null && runningRef.current(next);
      } catch (err) {
        if (!active) return;
        setError(messageOf(err, '连接中断，正在重试'));
        again = !(err instanceof ApiError);
      }
      setLoading(false);
      if (again) timer = window.setTimeout(run, 1000);
    };
    setLoading(true);
    void run();
    return () => { active = false; window.clearTimeout(timer); };
  }, [load, tick]);

  return { value, error, loading, setValue, reload: useCallback(() => setTick((n) => n + 1), []) };
}

const missing = (err: unknown) => {
  if (err instanceof ApiError && err.status === 404) return null;
  throw err;
};

function CheckFindings({ result, onLocate }: { result: FormatCheckResult; onLocate?: (paragraph: number) => void }) {
  const findings = result.items.flatMap((item) => item.issues.map((issue) => ({ ...issue, check: item.check, title: item.title })));
  return (
    <>
      <p className="check-total">
        剩余问题 {result.remaining} 条 · 格式正确率 {accuracy(result)}
      </p>
      <p className="check-note">{result.scope}</p>
      {findings.length > 0 && (
        <ul className="check-list">
          {findings.map((issue, index) => (
            <li key={index}>
              <strong>{issue.title}</strong>：{issue.message}
              {issue.section && `（${issue.section}）`}{' '}
              {onLocate && issue.paragraph_index !== null && (
                <button type="button" className="check-link" onClick={() => onLocate(issue.paragraph_index!)}>
                  看原文位置
                </button>
              )}
              {issue.evidence.map((text, i) => <q key={i}>{text}</q>)}
            </li>
          ))}
        </ul>
      )}
      <details className="check-note">
        <summary>
          没有问题 {result.passed} 项 · 没有核对 {result.not_checked.length} 项
        </summary>
        <p>没有问题：{result.items.filter((item) => item.status === 'passed').map((item) => item.title).join('、') || '无'}</p>
        <p>没有核对：{result.not_checked.map((item) => `${item.title}（${item.reason}）`).join('、') || '无'}</p>
      </details>
    </>
  );
}

interface AnnotatedPdfProps {
  workspaceId: string;
  versionId: string;
  mode: FormatCheckMode;
  onNotify: (msg: string) => void;
}

/** The annotated PDF, shown on the page and offered for download. */
function AnnotatedPdf({ workspaceId, versionId, mode, onNotify }: AnnotatedPdfProps) {
  const [busy, setBusy] = useState(false);
  const [file, setFile] = useState<{ blob: Blob; filename: string; url: string } | null>(null);
  const abort = useRef<AbortController | null>(null);

  useEffect(() => () => abort.current?.abort(), []);
  useEffect(() => () => { if (file) URL.revokeObjectURL(file.url); }, [file]);

  async function show() {
    const controller = new AbortController();
    abort.current = controller;
    setBusy(true);
    try {
      const made = await apiV2.makeFormatCheckPdf(workspaceId, versionId, mode, controller.signal);
      if (!controller.signal.aborted) setFile({ ...made, url: URL.createObjectURL(made.blob) });
    } catch (err) {
      if (!controller.signal.aborted) onNotify(messageOf(err, '批注版 PDF 没有生成成功，请重试'));
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <>
      <div className="check-actions" style={{ marginTop: 12 }}>
        <button type="button" className="btn-subtle" disabled={busy} onClick={() => (file ? setFile(null) : void show())}>
          {busy ? <Loader2 size={13} className="spin-icon" aria-hidden="true" /> : <FileCheck2 size={13} strokeWidth={1.65} />}
          <span>{busy ? '正在生成批注版…' : file ? '收起批注版 PDF' : '看批注版 PDF'}</span>
        </button>
        {file && (
          <button type="button" className="btn-subtle" onClick={() => triggerBlobDownload(file.blob, file.filename)}>
            <Download size={13} strokeWidth={1.65} />
            <span>下载批注版</span>
          </button>
        )}
      </div>
      {file && <iframe className="check-pdf" title="批注版 PDF" src={file.url} />}
    </>
  );
}

interface VersionCheckPanelProps {
  workspaceId: string;
  version: VersionDetail;
  student: boolean;
  onLocate: (anchor: ParagraphAnchor) => void;
  onNotify: (msg: string) => void;
}

/** Students check a version here. A mentor only sees versions they have checked themselves. */
export function VersionCheckPanel({ workspaceId, version, student, onLocate, onNotify }: VersionCheckPanelProps) {
  const [mode, setMode] = useState<FormatCheckMode>('draft');
  const [starting, setStarting] = useState(false);
  const load = useCallback(
    () => apiV2.getFormatCheck(workspaceId, version.id, mode).catch(missing),
    [workspaceId, version.id, mode],
  );
  const { value: result, error, loading, setValue, reload } = usePolled(load, (r: FormatCheckResult) => r.status === 'running');

  if (version.file_ext !== 'docx') {
    return student ? (
      <section className="check-panel" aria-label="格式自查">
        <div className="check-bar"><h2>格式自查</h2></div>
        <p className="check-note">只能检查 Word 稿，这个版本是 PDF。</p>
      </section>
    ) : null;
  }
  if (!student && !result) return null;

  async function start() {
    setStarting(true);
    try {
      setValue(await apiV2.startFormatCheck(workspaceId, version.id, mode));
      reload();
    } catch (err) {
      onNotify(messageOf(err, '没有开始检查，请重试'));
    } finally {
      setStarting(false);
    }
  }

  const running = starting || result?.status === 'running';
  return (
    <section className="check-panel" aria-label="格式自查">
      <div className="check-bar">
        <h2>{student ? '格式自查' : '格式检查结果'} · v{version.version_no}</h2>
        <div className="check-actions">
          {(['draft', 'final'] as const).map((value) => (
            <button key={value} type="button" className="btn-subtle" aria-pressed={mode === value} onClick={() => setMode(value)}>
              按{MODE_LABEL[value]}
            </button>
          ))}
          {student && result?.status !== 'completed' && (
            <button type="button" className="cta-primary" disabled={running || loading} onClick={() => void start()}>
              {running && <Loader2 size={13} className="spin-icon" aria-hidden="true" />}
              <span>{running ? '正在检查…' : result?.status === 'failed' ? '重新检查' : '检查这一版'}</span>
            </button>
          )}
        </div>
      </div>
      <div aria-live="polite">
        {error && <p className="check-note" role="alert">{error}</p>}
        {!result && !loading && !error && (
          <p className="check-note">这一版还没有检查过。结果只有你能看到；导师检查全部学生时，会看到你最新的草稿或正式提交的版本。</p>
        )}
        {result?.status === 'failed' && <p className="check-note" role="alert">没有查成：{result.error}</p>}
        {result?.status === 'completed' && (
          <CheckFindings result={result} onLocate={(index) => onLocate({ version_id: version.id, paragraph_index: index })} />
        )}
      </div>
      {result?.status === 'completed' && (
        <AnnotatedPdf key={mode} workspaceId={workspaceId} versionId={version.id} mode={mode} onNotify={onNotify} />
      )}
    </section>
  );
}

function RowDetail({ row, onOpenWorkspace, onNotify }: {
  row: FormatCheckRow & { workspace_id: string; version_id: string; mode: FormatCheckMode };
  onOpenWorkspace: (workspaceId: string, versionId?: string) => void;
  onNotify: (msg: string) => void;
}) {
  const { workspace_id: workspaceId, version_id: versionId, mode } = row;
  const load = useCallback(() => apiV2.getFormatCheck(workspaceId, versionId, mode), [workspaceId, versionId, mode]);
  const { value, error } = usePolled(load, () => false);
  if (!value) return <p className="check-note" role={error ? 'alert' : undefined}>{error ?? '正在加载…'}</p>;
  return (
    <div>
      <CheckFindings result={value} />
      <AnnotatedPdf workspaceId={workspaceId} versionId={versionId} mode={mode} onNotify={onNotify} />
      <p className="check-note">
        <button type="button" className="check-link" onClick={() => onOpenWorkspace(workspaceId, versionId)}>打开论文</button>
      </p>
    </div>
  );
}

interface FormatBatchViewProps {
  tasks: PaperTask[];
  onOpenWorkspace: (workspaceId: string, versionId?: string) => void;
  onNotify: (msg: string) => void;
}

/** The mentor's page: check every student, read the report, hand the package to the secretary. */
export function FormatBatchView({ tasks, onOpenWorkspace, onNotify }: FormatBatchViewProps) {
  const open = tasks.filter((task) => task.status !== 'draft');
  const [chosen, setChosen] = useState(() => sessionStorage.getItem(TASK_STORAGE_KEY));
  const task = open.find((item) => item.id === chosen) ?? open[0] ?? null;

  function choose(id: string) {
    sessionStorage.setItem(TASK_STORAGE_KEY, id);
    setChosen(id);
  }

  return (
    <div className="board-page">
      <header className="doc-header">
        <h1 className="doc-title">格式检测</h1>
        <p className="page-subtitle">检查全部学生的论文，查看整批报告，再把报告、原稿和批注版一起打包交给教秘。</p>
      </header>
      {task ? (
        <>
          <div className="check-bar">
            <label className="check-actions">
              <span>论文任务</span>
              <select value={task.id} onChange={(event) => choose(event.target.value)}>
                {open.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
              </select>
            </label>
          </div>
          <BatchReport key={task.id} taskId={task.id} onOpenWorkspace={onOpenWorkspace} onNotify={onNotify} />
        </>
      ) : (
        <div className="empty-state">还没有发布的论文任务。</div>
      )}
    </div>
  );
}

function BatchReport({ taskId, onOpenWorkspace, onNotify }: { taskId: string } & Omit<FormatBatchViewProps, 'tasks'>) {
  const load = useCallback(() => apiV2.latestFormatCheckBatch(taskId).catch(missing), [taskId]);
  const { value: batch, error, loading, setValue, reload } = usePolled(load, (b: FormatCheckBatch) => b.running);
  const [starting, setStarting] = useState(false);
  const [packing, setPacking] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  useEffect(() => () => abort.current?.abort(), []);

  async function start() {
    setStarting(true);
    try {
      setValue(await apiV2.startFormatCheckBatch(taskId));
      setExpanded(null);
      reload();
    } catch (err) {
      onNotify(messageOf(err, '没有开始检查，请重试'));
    } finally {
      setStarting(false);
    }
  }

  async function pack(batchId: string) {
    const controller = new AbortController();
    abort.current = controller;
    setPacking('正在准备打包…');
    try {
      const { blob, filename } = await apiV2.makeFormatCheckPackage(batchId, controller.signal, (job) =>
        setPacking(job.done < job.total ? `正在打包 ${job.done}/${job.total} 篇` : '正在生成整批报告'));
      if (!controller.signal.aborted) triggerBlobDownload(blob, filename);
    } catch (err) {
      if (!controller.signal.aborted) {
        onNotify(messageOf(err, '打包失败，请重试'));
        reload();
      }
    } finally {
      if (!controller.signal.aborted) setPacking(null);
    }
  }

  const rows = batch?.rows ?? [];
  const submitted = rows.filter((row) => row.submitted).length;
  const stale = rows.filter((row) => row.stale).map((row) => row.student.name);
  const running = starting || Boolean(batch?.running);

  return (
    <>
      <div className="check-bar" style={{ marginTop: 14 }}>
        <p className="check-note" style={{ margin: 0 }} aria-live="polite">
          {batch
            ? batch.running
              ? `正在检查 ${batch.done}/${batch.total} 篇`
              : `${new Date(batch.created_at).toLocaleString('zh-CN')} 检查 · 共 ${rows.length} 名学生，${submitted} 名已提交`
            : loading ? '正在加载…' : '这个任务还没有检查过。'}
        </p>
        <div className="check-actions">
          <button type="button" className={batch ? 'btn-subtle' : 'cta-primary'} disabled={running || loading || packing !== null} onClick={() => void start()}>
            {running && <Loader2 size={13} className="spin-icon" aria-hidden="true" />}
            <span>{running ? '正在检查…' : batch ? '重新检查全部学生' : '检查全部学生'}</span>
          </button>
          {batch && (
            <button type="button" className="cta-primary" disabled={running || packing !== null || submitted === 0}
              title={submitted === 0 ? '还没有学生正式提交' : undefined} onClick={() => void pack(batch.id)}>
              {packing ? <Loader2 size={13} className="spin-icon" aria-hidden="true" /> : <PackageCheck size={13} strokeWidth={1.65} />}
              <span>{packing ?? `打包交教秘（${submitted} 篇）`}</span>
            </button>
          )}
        </div>
      </div>
      {error && <p className="check-note" role="alert">{error}</p>}
      {batch && !batch.running && (stale.length > 0 || batch.added_students.length > 0) && (
        <div className="info-banner" role="status" style={{ marginTop: 12 }}>
          <span>
            {stale.length > 0 && `检查之后有更新：${stale.join('、')}。`}
            {batch.added_students.length > 0 && `检查之后新加入：${batch.added_students.join('、')}。`}
            重新检查后再打包。
          </span>
        </div>
      )}
      {batch && (rows.length === 0 ? (
        <div className="empty-state">你的班级里还没有这个任务的学生。</div>
      ) : (
        <>
          <p className="check-note">{batch.scope}</p>
          <div className="notion-table-wrap">
            <table className="notion-table check-table">
              <thead>
                <tr><th>学生</th><th>班级</th><th>检查的版本</th><th>剩余问题</th><th>格式正确率</th><th>没有核对</th><th>操作</th></tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const { student, workspace_id, version_id, mode } = row;
                  const isOpen = expanded === student.id;
                  return (
                    <Fragment key={student.id}>
                      <tr>
                        <td data-label="学生" className="cell-primary">
                          {student.name}
                          {student.student_no && <span className="cell-sub mono"> {student.student_no}</span>}
                        </td>
                        <td data-label="班级">{row.class_name}</td>
                        <td data-label="检查的版本">
                          {row.version_no === null ? '—' : `v${row.version_no} · ${row.submitted ? '已提交' : '草稿'}`}
                          {row.stale && <span className="status-inline" data-tone="warn"> 已有更新</span>}
                        </td>
                        {row.outcome === 'checked' ? (
                          <>
                            <td data-label="剩余问题" className="cell-num">{row.remaining} 条</td>
                            <td data-label="格式正确率" className="cell-num">{accuracy(row)}</td>
                            <td data-label="没有核对" className="cell-num" title={row.not_checked.map((item) => `${item.title}：${item.reason}`).join('\n')}>
                              {row.not_checked.length} 项
                            </td>
                          </>
                        ) : (
                          <td data-label="情况" colSpan={3}>{row.outcome === 'pending' ? '等待检查' : row.reason}</td>
                        )}
                        <td data-label="操作">
                          {row.outcome === 'checked' ? (
                            <button type="button" className="btn-subtle" aria-expanded={isOpen} onClick={() => setExpanded(isOpen ? null : student.id)}>
                              {isOpen ? '收起' : '看问题和批注版'}
                            </button>
                          ) : '—'}
                        </td>
                      </tr>
                      {isOpen && row.outcome === 'checked' && workspace_id && version_id && mode && (
                        <tr className="check-detail">
                          <td colSpan={7}>
                            <RowDetail key={version_id} row={{ ...row, workspace_id, version_id, mode }} onOpenWorkspace={onOpenWorkspace} onNotify={onNotify} />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      ))}
    </>
  );
}
