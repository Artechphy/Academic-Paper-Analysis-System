import { useCallback, useEffect, useState, type ChangeEvent, type FormEvent } from 'react';
import { Upload } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import type { OpinionResponse, VersionUpload, WorkspaceIssue } from '../types/v2';
import { AiDeclaration, FixedNotice } from './Declarations';
import { ISSUE_STATUS_LABEL } from './IssuePanel';
import { ModalDialog } from './ModalDialog';

const MAX_MESSAGE = 2000;

type Answer = { resolution: OpinionResponse['resolution'] | ''; message: string };
const BLANK: Answer = { resolution: '', message: '' };

export function opinionCode(id: string) {
  return `M-${id}`;
}

/** Unclosed opinions raised by a mentor. A student's own questions need no answer. */
function needsAnswer(issue: WorkspaceIssue) {
  return issue.status !== 'closed' && issue.events[0]?.role === 'mentor';
}

/** What the student said last time, as long as nobody has said anything since. */
function lastAnswer(issue: WorkspaceIssue): Answer {
  const last = issue.events[issue.events.length - 1];
  return last?.action === 'respond' ? { resolution: last.resolution ?? '', message: last.message } : BLANK;
}

function readAnswers(text: string): Map<string, Answer> {
  const rows: unknown = JSON.parse(text);
  if (!Array.isArray(rows)) throw new Error('文件内容应是一个列表');
  const answers = new Map<string, Answer>();
  rows.forEach((row: Partial<OpinionResponse> | null, index) => {
    const valid = row && typeof row.issue_id === 'string' && typeof row.message === 'string'
      && (row.resolution === 'changed' || row.resolution === 'not_changed');
    if (!valid) throw new Error(`第 ${index + 1} 条缺少意见编号、已改或未改，或说明`);
    if (answers.has(row.issue_id!)) throw new Error(`第 ${index + 1} 条的意见编号重复`);
    if (row.message!.length > MAX_MESSAGE) throw new Error(`第 ${index + 1} 条的说明超过 ${MAX_MESSAGE} 字`);
    answers.set(row.issue_id!, { resolution: row.resolution!, message: row.message! });
  });
  return answers;
}

interface UploadVersionDialogProps {
  open: boolean;
  workspaceId: string;
  onClose: () => void;
  /** Rejects when the upload is refused, so the form can stay open with what was typed. */
  onUpload: (upload: VersionUpload) => Promise<void>;
}

export function UploadVersionDialog({ open, onClose, ...props }: UploadVersionDialogProps) {
  return (
    <ModalDialog open={open} title="上传新论文版本" onClose={onClose}>
      {open && <UploadForm key={props.workspaceId} onClose={onClose} {...props} />}
    </ModalDialog>
  );
}

function UploadForm({ workspaceId, onClose, onUpload }: Omit<UploadVersionDialogProps, 'open'>) {
  const [file, setFile] = useState<File | null>(null);
  const [note, setNote] = useState('');
  const [aiAssisted, setAiAssisted] = useState<boolean | null>(null);
  const [opinions, setOpinions] = useState<WorkspaceIssue[] | null>(null);
  const [answers, setAnswers] = useState<Record<string, Answer>>({});
  const [imported, setImported] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const loadOpinions = useCallback(async () => {
    const rows = (await apiV2.listIssues(workspaceId)).filter(needsAnswer);
    setOpinions(rows);
    // Keep what is already typed. Only opinions new to this form are filled in from the last answer.
    setAnswers((prev) => Object.fromEntries(rows.map((row) => [row.id, prev[row.id] ?? lastAnswer(row)])));
    return rows;
  }, [workspaceId]);

  useEffect(() => {
    loadOpinions().catch((err) => setError(err instanceof ApiError ? err.message : '导师意见加载失败，请关闭后重试'));
  }, [loadOpinions]);

  function edit(id: string, change: Partial<Answer>) {
    setAnswers((prev) => ({ ...prev, [id]: { ...(prev[id] ?? BLANK), ...change } }));
  }

  async function importAnswers(event: ChangeEvent<HTMLInputElement>) {
    const source = event.target.files?.[0];
    event.target.value = '';
    if (!source || !opinions) return;
    setImported('');
    setError('');
    try {
      const read = readAnswers(await source.text());
      const known = opinions.filter((row) => read.has(opinionCode(row.id)));
      setAnswers((prev) => ({ ...prev, ...Object.fromEntries(known.map((row) => [row.id, read.get(opinionCode(row.id))!])) }));
      const missing = opinions.length - known.length;
      const extra = read.size - known.length;
      setImported([
        `已填入 ${known.length} 条，请逐条核对后再上传`,
        missing > 0 && `还有 ${missing} 条意见文件里没有，请手工填写`,
        extra > 0 && `文件中 ${extra} 条的编号不在当前意见里，已忽略`,
      ].filter(Boolean).join('；'));
    } catch (err) {
      setError(`处理说明文件读取失败：${err instanceof SyntaxError ? '不是有效的 JSON 文件' : (err as Error).message}`);
    }
  }

  const unanswered = (opinions ?? []).filter((row) => !answers[row.id]?.resolution || !answers[row.id]?.message.trim());

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file || aiAssisted === null || !opinions || unanswered.length > 0) return;
    setBusy(true);
    setError('');
    try {
      await onUpload({
        file,
        note,
        aiAssisted,
        expectedIssueIds: opinions.map((row) => opinionCode(row.id)),
        responses: opinions.map((row) => ({
          issue_id: opinionCode(row.id),
          resolution: answers[row.id].resolution as OpinionResponse['resolution'],
          message: answers[row.id].message.trim(),
        })),
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '上传失败');
      if (err instanceof ApiError && err.status === 409) {
        // A mentor may have closed or added an opinion meanwhile. Show the current list and keep what is written.
        const rows = await loadOpinions().catch(() => opinions);
        if (rows.map((row) => row.id).join() !== opinions.map((row) => row.id).join()) {
          setError('填写期间导师的意见有变化，列表已更新，已写的内容保留。请核对后重新上传');
        }
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="dialog-stack">
      <div className="info-banner">
        <span>草稿推荐上传 .docx，平台会生成排版预览；终稿与盲审按任务要求的格式提交。</span>
      </div>
      <div className="form-field">
        <label htmlFor="paper-file-input">选择论文原件（.docx 或 .pdf）</label>
        <input
          id="paper-file-input"
          type="file"
          accept=".docx,.pdf"
          className="form-input"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          required
        />
      </div>
      <div className="form-field">
        <label htmlFor="paper-note-input">版本说明（可选）</label>
        <input
          id="paper-note-input"
          className="form-input"
          placeholder="例如：修订第三章图题与参考文献编号"
          value={note}
          maxLength={4000}
          onChange={(e) => setNote(e.target.value)}
        />
      </div>

      {opinions === null && !error && <div className="empty-state">正在加载需要回应的导师意见…</div>}
      {opinions !== null && opinions.length > 0 && (
        <section className="answer-list" aria-label="处理说明">
          <div className="answer-list-head">
            <h3>处理说明：逐条回应 {opinions.length} 条未关闭的导师意见</h3>
            <label className="btn-subtle">
              导入 Agent 的处理说明.json
              <input type="file" accept=".json,application/json" onChange={importAnswers} />
            </label>
          </div>
          {imported && <p role="status">{imported}</p>}
          {opinions.map((row) => {
            const answer = answers[row.id] ?? BLANK;
            const last = row.events[row.events.length - 1];
            const carried = last.action === 'respond' && answer.message === last.message;
            return (
              <article key={row.id} className="answer-card">
                <div className="issue-card-top">
                  <strong>{row.title}</strong>
                  <span>{ISSUE_STATUS_LABEL[row.status]}</span>
                </div>
                <p>{row.body}</p>
                {row.anchor.excerpt && <blockquote>{row.anchor.excerpt}</blockquote>}
                {last.role === 'mentor' && last.action !== 'create' && last.message && <p>导师最近说：{last.message}</p>}
                <div className="answer-choice" role="radiogroup" aria-label={`「${row.title}」是否已改`}>
                  {([['changed', '已改'], ['not_changed', '未改']] as const).map(([value, label]) => (
                    <label key={value} className="checkbox-item">
                      <input
                        type="radio"
                        name={`resolution-${row.id}`}
                        checked={answer.resolution === value}
                        onChange={() => edit(row.id, { resolution: value })}
                        required
                      />
                      <span>{label}</span>
                    </label>
                  ))}
                </div>
                <textarea
                  className="form-input"
                  rows={2}
                  aria-label={`「${row.title}」的说明`}
                  placeholder={answer.resolution === 'not_changed' ? '写明为什么没有改' : '写明改了哪里、怎么改的'}
                  maxLength={MAX_MESSAGE}
                  value={answer.message}
                  onChange={(e) => edit(row.id, { message: e.target.value })}
                  required
                />
                {carried && <small>这是上一版（v{last.version_no}）的说明，请按这一版核对。</small>}
              </article>
            );
          })}
        </section>
      )}

      <AiDeclaration
        name="upload-ai"
        question="这一版论文或处理说明是否使用了 AI？"
        value={aiAssisted}
        onChange={setAiAssisted}
      />
      <FixedNotice />
      {error && <div className="inline-error" role="alert">{error}</div>}
      <div className="dialog-actions">
        {unanswered.length > 0 && <span className="cell-sub">还有 {unanswered.length} 条意见没有写完</span>}
        <button type="button" className="btn-subtle" onClick={onClose}>取消</button>
        <button
          type="submit"
          className="cta-primary"
          disabled={busy || !file || aiAssisted === null || opinions === null || unanswered.length > 0}
        >
          <Upload size={13} strokeWidth={1.65} />
          <span>{busy ? '上传中…' : '上传新版本'}</span>
        </button>
      </div>
    </form>
  );
}
