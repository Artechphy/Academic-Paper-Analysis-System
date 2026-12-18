import { useEffect, useRef, useState } from 'react';
import { apiV2 } from '../api/v2';
import type { IssueAction, IssueAnchor, VersionDetail, WorkspaceIssue, WorkspaceSummary } from '../types/v2';

const statuses = { open: '待修改', awaiting_review: '待导师复核', pending_confirmation: '待确认', closed: '已关闭' };
const actions = {
  create: '提出问题', update: '复检仍命中', uncertain: '点位待确认', comment: '评论',
  request_review: '已修改请复核', close: '关闭', reopen: '重新打开',
};

export interface DiscussionProps {
  workspace: WorkspaceSummary;
  mentor: boolean;
  draftIndex: number | null;
  onDraft: (index: number | null) => void;
  onLocate: (anchor: IssueAnchor, issueId?: string) => void;
  issues?: WorkspaceIssue[];
  activeIssueId?: string | null;
  issueSelectTick?: number;
  onIssuesRefresh?: () => void;
}

export function IssuePanel({
  workspace,
  mentor,
  draftIndex,
  onDraft,
  onLocate,
  version,
  issues: externalIssues,
  activeIssueId,
  onIssuesRefresh,
}: DiscussionProps & { version: VersionDetail }) {
  const [localItems, setLocalItems] = useState<WorkspaceIssue[]>([]);
  const [refresh, setRefresh] = useState(0);
  const [source, setSource] = useState('');
  const [status, setStatus] = useState('');
  const [category, setCategory] = useState('');
  const [expanded, setExpanded] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [messages, setMessages] = useState<Record<string, string>>({});
  const cardRefs = useRef<Record<string, HTMLElement | null>>({});
  const editable = version.analysis_status === 'completed' && version.run_id === version.current_run_id;
  const annotatableParagraphs = version.paragraphs.filter((p) => p.annotatable !== false);
  const selectableParagraphs = annotatableParagraphs.length > 0 ? annotatableParagraphs : version.paragraphs;
  const paragraph = version.paragraphs.find(p => p.index === draftIndex);
  const items = externalIssues ?? localItems;
  const filtered = items.filter(i => (!source || i.source === source) && (!status || status === i.status)
    && (!category || category === i.category));

  useEffect(() => {
    if (externalIssues !== undefined) return;
    let live = true;
    apiV2.listIssues(workspace.id).then(rows => {
      if (live) { setLocalItems(rows); setError(''); }
    }).catch(e => { if (live) { setLocalItems([]); setError(e.message); } });
    return () => { live = false; };
  }, [externalIssues, workspace.id, version.id, version.run_id, refresh]);

  useEffect(() => {
    if (!activeIssueId) return;
    setExpanded(activeIssueId);
    const card = cardRefs.current[activeIssueId];
    if (card) {
      card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }, [activeIssueId]);

  function triggerRefresh() {
    if (onIssuesRefresh) {
      onIssuesRefresh();
    } else {
      setRefresh(n => n + 1);
    }
  }

  async function save(operation: Promise<WorkspaceIssue>, creating = false) {
    setBusy(true);
    setError('');
    try {
      const item = await operation;
      if (creating) {
        onDraft(null);
        setSource('manual');
        setCategory('');
      }
      setStatus('');
      setExpanded(item.id);
      setMessages(prev => ({ ...prev, [item.id]: '' }));
      triggerRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : '未能保存，请刷新重试');
    } finally {
      setBusy(false);
    }
  }

  return <section className="discussion" aria-label="问题协作">
    <div className="issue-buttons">
      {editable && selectableParagraphs.length > 0 &&
        <button type="button" className="btn-subtle" onClick={() => onDraft(paragraph ? null : selectableParagraphs[0].index)}>
          {paragraph ? (mentor ? '取消批注' : '取消提问') : (mentor ? '新建导师批注' : '向导师提问')}
        </button>}
      <button type="button" className="btn-subtle" onClick={triggerRefresh}>刷新讨论</button>
    </div>
    <p className="issue-sync-hint">导师批注、学生提问与回复均会自动渲染进「批注版预览」PDF 边缘。</p>
    {!editable && <p>请选择解析完成的版本及其当前运行后参与讨论。</p>}
    {error && <p role="alert">{error}</p>}
    {editable && paragraph && <form className="issue-card" onSubmit={e => {
      e.preventDefault();
      const fields = new FormData(e.currentTarget);
      const payload = {
        version_id: version.id, run_id: version.run_id!, paragraph_index: paragraph.index,
        title: String(fields.get('title')), body: String(fields.get('body')), category: String(fields.get('category')),
      };
      void save(mentor ? apiV2.createIssue(workspace.id, payload) : apiV2.createQuestion(workspace.id, payload), true);
    }}>
      <label>v{version.version_no} 段落定位（已过滤目录与页码）
        <select value={paragraph.index} onChange={e => onDraft(Number(e.target.value))}>
          {selectableParagraphs.map(p => (
            <option key={p.index} value={p.index}>
              {p.page_no ? `P${p.page_no} · ` : ''}{p.text.slice(0, 36)}
            </option>
          ))}
        </select>
      </label>
      <blockquote>{paragraph.text.slice(0, 120)}</blockquote>
      <select name="category" aria-label={mentor ? '批注类别' : '提问类别'}>{['内容', '方法', '逻辑', '其他'].map(k => <option key={k}>{k}</option>)}</select>
      <input name="title" aria-label={mentor ? '批注标题' : '提问标题'} placeholder={mentor ? '批注标题' : '简明描述你的疑问'} maxLength={100} required />
      <textarea name="body" aria-label={mentor ? '修改建议' : '提问详情'} placeholder={mentor ? '说明问题和修改建议' : '详细说明遇到的问题或需要导师确认的地方'} maxLength={3000} required />
      <button type="submit" className="cta-primary" disabled={busy}>{mentor ? '发布批注' : '提交提问'}</button>
    </form>}
    <div className="issue-filters">
      <select aria-label="问题来源" value={source} onChange={e => setSource(e.target.value)}>
        <option value="">全部来源</option><option value="manual">人工评审</option><option value="auto">自动纠错</option>
      </select>
      <select aria-label="问题状态" value={status} onChange={e => setStatus(e.target.value)}>
        <option value="">全部状态</option>
        {Object.entries(statuses).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      <select aria-label="问题类别" value={category} onChange={e => setCategory(e.target.value)}>
        <option value="">全部类别</option>
        {[...new Set(items.map(i => i.category))].map(k => <option key={k}>{k}</option>)}
      </select>
    </div>
    {!filtered.length && !error && <p>当前条件下暂无问题。</p>}
    {filtered.map(i => {
      const manual = i.source === 'manual';
      const isStudentQuestion =
        manual && (i.anchor?.authored_by_role === 'student' || i.events[0]?.role === 'student');
      const open = expanded === i.id;
      const message = messages[i.id] ?? '';
      const act = (action: IssueAction) => save(apiV2.issueEvent(workspace.id, i.id, version.id, version.run_id!, action, message));
      const origin = i.events[0].version_no;
      const anchorVerNo = i.events.find(e => e.version_id === i.anchor.version_id)?.version_no ?? origin;
      const crossVersion = i.anchor.version_id !== version.id;
      const isPdfBbox = i.anchor.anchor_kind === 'pdf_bbox';
      return <article
        key={i.id}
        ref={(el) => { cardRefs.current[i.id] = el; }}
        className="issue-card"
        data-source={i.source}
        data-issue-card={i.id}
        data-active={activeIssueId === i.id ? 'true' : undefined}
      >
        <button className="issue-toggle" aria-expanded={open} onClick={() => setExpanded(open ? '' : i.id)}>
          <span className="issue-card-top">
            <span className="issue-source">
              {isStudentQuestion ? '学生提问' : manual ? '导师批注' : '自动检测'} · {i.category}
            </span>
            <span>{statuses[i.status]} {i.remaining !== null && `· ${i.remaining} 项`}</span>
          </span>
          <span className="issue-title">{i.title}</span>
          <small>v{anchorVerNo}
            {isPdfBbox && ' · PDF 坐标'}
            {i.anchor.page != null && ` · 第 ${i.anchor.page} 页`}
            {i.anchor.paragraph_index != null && ` · 原文第 ${i.anchor.paragraph_index + 1} 段`}
          </small>
        </button>
        {open && <>
          <p>{i.body}</p>
          {crossVersion && (
            <div className="issue-version-hint">
              原批注锚点属于 v{anchorVerNo}，当前查看 v{version.version_no}（不跨版本伪造坐标对齐）
            </div>
          )}
          {i.anchor.excerpt && <blockquote>{i.anchor.excerpt}</blockquote>}
          <button className="btn-subtle" onClick={() => onLocate(i.anchor, i.id)}>
            {crossVersion ? `切回 v${anchorVerNo} 查看原文` : '查看原文'}
          </button>
          <ol>{i.events.map(e => <li key={e.id}>
            <button title={new Date(e.created_at).toLocaleString()} onClick={() => onLocate({
              ...(e.anchor.version_id === e.version_id ? e.anchor : {}), version_id: e.version_id, run_id: e.run_id,
            }, i.id)}>v{e.version_no} · {e.author} · {actions[e.action]}{e.remaining !== null && ` · ${e.remaining} 项`}</button>
            {e.message && <p>{e.message}</p>}
          </li>)}</ol>
          {editable && <>
            <textarea aria-label="评论" placeholder={`针对 v${version.version_no} 留言`} maxLength={3000} value={message}
              onChange={e => setMessages({ ...messages, [i.id]: e.target.value })} />
            <div className="issue-buttons">
              <button className="btn-subtle" disabled={busy || !message.trim()} onClick={() => act('comment')}>发送评论</button>
              {manual && mentor && <button className="btn-subtle" disabled={busy}
                onClick={() => act(i.status === 'closed' ? 'reopen' : 'close')}>
                {i.status === 'closed' ? '重新打开' : '确认关闭'}
              </button>}
              {manual && !mentor && i.status === 'open' &&
                <button className="btn-subtle" disabled={busy || version.version_no <= origin || version.id !== workspace.latest_valid_version_id}
                  onClick={() => act('request_review')}>已修改请复核</button>}
            </div>
            {manual && !mentor && i.status === 'open' && (version.version_no <= origin || version.id !== workspace.latest_valid_version_id)
              && <small>上传修改稿后，选择最新有效版本申请复核。</small>}
          </>}
        </>}
      </article>;
    })}
  </section>;
}
