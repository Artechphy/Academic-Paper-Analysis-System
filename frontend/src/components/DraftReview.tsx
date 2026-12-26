import { useCallback, useEffect, useState, type ChangeEvent } from 'react';
import { ApiError, apiV2 } from '../api/v2';
import type { CommentDraft, CommentImport, DraftDecision, IssueAnchor, VersionDetail } from '../types/v2';
import { FixedNotice } from './Declarations';
import { ISSUE_CATEGORIES, ISSUE_STATUS_LABEL, selectable } from './IssuePanel';

const MAX_OPTIONS = 60;

interface DraftReviewProps {
  workspaceId: string;
  version: VersionDetail;
  onLocate: (anchor: IssueAnchor) => void;
  onApproved: () => void;
  /** The number of waiting drafts changed. */
  onChanged: () => void;
}

/** Opinions drafted by the mentor's own agent. Students see nothing of them until they are approved, one at a time. */
export function DraftReview({ workspaceId, version, onLocate, onApproved, onChanged }: DraftReviewProps) {
  const [batches, setBatches] = useState<CommentImport[]>([]);
  const [importing, setImporting] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const load = useCallback(async () => setBatches(await apiV2.listCommentImports(workspaceId)), [workspaceId]);
  useEffect(() => {
    load().catch((err) => setError(err instanceof ApiError ? err.message : '意见草稿加载失败，请刷新重试'));
  }, [load]);

  async function importFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    setImporting(true);
    setMessage('');
    setError('');
    try {
      const batch = await apiV2.importComments(workspaceId, version.id, file);
      setBatches((prev) => [batch, ...prev]);
      const unlocated = batch.drafts.filter((draft) => draft.locate_status === 'unlocated').length;
      setMessage(`已导入 ${batch.item_count} 条草稿${unlocated ? `，其中 ${unlocated} 条没有对应到原文，要先选定位置` : ''}`);
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '导入失败，请重试');
    } finally {
      setImporting(false);
    }
  }

  async function decide(draft: CommentDraft, data: DraftDecision) {
    try {
      const decided = await apiV2.decideCommentDraft(draft.id, data);
      setBatches((prev) => prev.map((batch) => ({
        ...batch, drafts: batch.drafts.map((row) => (row.id === decided.id ? decided : row)),
      })));
      setMessage(data.decision === 'approve' ? '已通过，学生现在可以看到' : '已驳回，学生不会看到');
      if (data.decision === 'approve') onApproved();
      onChanged();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) await load().catch(() => {});
      throw err;
    }
  }

  const waiting = batches
    .map((batch) => ({ ...batch, waiting: batch.drafts.filter((draft) => draft.review_status === 'pending') }))
    .filter((batch) => batch.waiting.length > 0);
  const here = waiting.filter((batch) => batch.version_id === version.id);
  const elsewhere = waiting.filter((batch) => batch.version_id !== version.id);

  return (
    <section className="discussion draft-review" aria-label="导入的意见草稿">
      <div className="issue-buttons answer-list-head">
        {version.analysis_status === 'completed' && (
          <label className="btn-subtle" aria-disabled={importing}>
            {importing ? '正在导入…' : `导入 v${version.version_no} 的意见草稿`}
            <input type="file" accept=".json,application/json" disabled={importing} onChange={importFile} />
          </label>
        )}
      </div>
      {message && <p role="status">{message}</p>}
      {error && <p className="inline-error" role="alert">{error}</p>}
      {here.length > 0 && <FixedNotice />}
      {here.map((batch) => (
        <div key={batch.id} className="draft-batch">
          <p className="issue-sync-hint">
            {batch.file_name}：共 {batch.item_count} 条，还有 {batch.waiting.length} 条待审核。通过之前学生看不到。
          </p>
          {batch.waiting.map((draft) => (
            <DraftCard key={draft.id} draft={draft} version={version} onLocate={onLocate} onDecide={decide} />
          ))}
        </div>
      ))}
      {elsewhere.map((batch) => (
        <div key={batch.id} className="issue-version-hint">
          v{batch.version_no} 还有 {batch.waiting.length} 条意见草稿待审核。
          <button type="button" className="btn-subtle" onClick={() => onLocate({ version_id: batch.version_id })}>
            切到 v{batch.version_no} 审核
          </button>
        </div>
      ))}
    </section>
  );
}

interface DraftCardProps {
  draft: CommentDraft;
  version: VersionDetail;
  onLocate: (anchor: IssueAnchor) => void;
  /** Rejects when refused, so the card can stay as edited and show why. */
  onDecide: (draft: CommentDraft, data: DraftDecision) => Promise<void>;
}

function DraftCard({ draft, version, onLocate, onDecide }: DraftCardProps) {
  const located = draft.locate_status === 'located';
  const [title, setTitle] = useState(draft.title ?? '');
  const [body, setBody] = useState(draft.body);
  const [category, setCategory] = useState(draft.category ?? '');
  const [picked, setPicked] = useState<number | null>(null);
  const [choosing, setChoosing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function decide(data: DraftDecision) {
    setBusy(true);
    setError('');
    try {
      await onDecide(draft, data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '未能保存，请重试');
      setBusy(false);
    }
  }

  const approval: DraftDecision = { decision: 'approve' };
  if (body !== draft.body) approval.body = body;
  if (!draft.reply_to && title !== draft.title) approval.title = title;
  if (!draft.reply_to && category !== draft.category) approval.category = category;
  if (picked !== null) approval.position = { paragraph_index: picked };

  const index = picked ?? (located ? draft.anchor?.paragraph_index : null);
  const page = (picked === null ? draft.anchor?.page : null) ?? version.paragraphs.find((p) => p.index === index)?.page_no;
  const incomplete = !body.trim() || (!draft.reply_to && !title.trim());

  return (
    <article className="issue-card" data-source="manual" aria-label={`第 ${draft.seq} 条草稿`}>
      <span className="issue-card-top">
        <span className="issue-source">第 {draft.seq} 条 · {draft.reply_to ? '回复意见' : '新意见'}</span>
        <span>待审核</span>
      </span>
      {draft.reply_to ? (
        <p>回复「{draft.reply_to.title}」（{ISSUE_STATUS_LABEL[draft.reply_to.status]}）。通过后不改变这条意见的状态。</p>
      ) : (
        <>
          <input aria-label="标题" value={title} maxLength={100} onChange={(e) => setTitle(e.target.value)} />
          <select aria-label="类别" value={category} onChange={(e) => setCategory(e.target.value)}>
            {ISSUE_CATEGORIES.map((name) => <option key={name}>{name}</option>)}
          </select>
        </>
      )}
      <textarea aria-label="正文" value={body} maxLength={3000} rows={4} onChange={(e) => setBody(e.target.value)} />
      {draft.anchor && (
        <>
          {draft.anchor.excerpt && <blockquote>{draft.anchor.excerpt}</blockquote>}
          {index != null ? (
            <div className="issue-buttons">
              <span>原文第 {index + 1} 段{page != null && ` · 第 ${page} 页`}</span>
              <button type="button" className="btn-subtle"
                onClick={() => onLocate({ version_id: version.id, paragraph_index: index, page })}>查看原文</button>
              <button type="button" className="btn-subtle" aria-expanded={choosing} onClick={() => setChoosing(!choosing)}>
                换位置
              </button>
            </div>
          ) : (
            <p className="inline-error">{draft.anchor.reason}。请在下面选定位置后再通过。</p>
          )}
          {(choosing || index == null) && (
            <PositionPicker version={version} onPick={(value) => { setPicked(value); setChoosing(false); }} />
          )}
        </>
      )}
      {error && <p className="inline-error" role="alert">{error}</p>}
      <div className="issue-buttons draft-actions">
        <button type="button" className="cta-primary" disabled={busy || incomplete || (draft.anchor !== null && index == null)}
          onClick={() => void decide(approval)}>
          {Object.keys(approval).length > 1 ? '按修改后的内容通过' : '通过'}
        </button>
        <button type="button" className="btn-subtle" disabled={busy} onClick={() => void decide({ decision: 'reject' })}>
          驳回
        </button>
      </div>
    </article>
  );
}

function PositionPicker({ version, onPick }: { version: VersionDetail; onPick: (index: number) => void }) {
  const [query, setQuery] = useState('');
  const words = query.replace(/\s/g, '');
  const found = words
    ? selectable(version.paragraphs).filter((p) => p.text.replace(/\s/g, '').includes(words))
    : [];
  return (
    <div className="position-picker">
      <input aria-label="按原文文字查找段落" placeholder="输入原文里的几个字，查找段落" value={query}
        onChange={(e) => setQuery(e.target.value)} />
      {words && found.length === 0 && <p>没有找到包含这些字的段落。</p>}
      {found.length > 0 && (
        <ul>
          {found.slice(0, MAX_OPTIONS).map((p) => (
            <li key={p.index}>
              <button type="button" onClick={() => onPick(p.index)}>
                第 {p.index + 1} 段{p.page_no ? ` · 第 ${p.page_no} 页` : ''}：{p.text.slice(0, 60)}
              </button>
            </li>
          ))}
        </ul>
      )}
      {found.length > MAX_OPTIONS && <p>共 {found.length} 段，只列出前 {MAX_OPTIONS} 段，请多输入几个字。</p>}
    </div>
  );
}
