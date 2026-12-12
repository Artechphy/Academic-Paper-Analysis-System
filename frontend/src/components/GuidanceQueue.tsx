import { useEffect, useState } from 'react';
import { apiV2, ApiError } from '../api/v2';
import type { PendingGuidance } from '../types/v2';

export function GuidanceQueue() {
  const [items, setItems] = useState<PendingGuidance[]>([]);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');

  useEffect(() => {
    let current = true;
    apiV2.listGuidance().then((rows) => {
      if (current) setItems(rows);
    }).catch(() => {
      if (current) setMessage('分配名单加载失败，请刷新重试');
    });
    return () => { current = false; };
  }, [refresh]);

  async function assign(item: PendingGuidance, id: string) {
    const group = item.candidates.find((candidate) => candidate.id === id);
    if (!group || busy) return;
    if (!window.confirm(`将${item.student_name}的《${item.task_title}》分配给${group.name}？${group.mentor_name}将可查看现有草稿。`)) return;
    setBusy(true);
    try {
      await apiV2.assignGuidance(item.workspace_id, id);
      setItems((rows) => rows.filter((row) => row.workspace_id !== item.workspace_id));
      setMessage(`已为${item.student_name}指定${group.name}`);
    } catch (err) {
      setMessage(err instanceof ApiError ? err.message : '分配失败，请刷新重试');
    } finally {
      setRefresh((n) => n + 1);
      setBusy(false);
    }
  }

  return (
    <section aria-label="指导班级分配">
      <div className="section-head">
        <h2 className="section-title">待指定指导班级 ({items.length})</h2>
        <button className="btn-subtle" disabled={busy} onClick={() => {
          setMessage('');
          setRefresh((n) => n + 1);
        }}>刷新分配名单</button>
      </div>
      {message && <p role="status" className="page-subtitle">{message}</p>}
      {items.map((item) => (
        <form className="action-row" key={item.workspace_id} onSubmit={(event) => {
          event.preventDefault();
          void assign(item, String(new FormData(event.currentTarget).get('group')));
        }}>
          <div className="action-row-main">
            <div className="action-row-title">{item.student_name} · {item.student_no}</div>
            <div className="action-row-meta">{item.task_title}</div>
          </div>
          {item.candidates.length ? (
            <>
              <select name="group" aria-label={`为${item.student_name}选择指导班级`}
                className="form-input" style={{ maxWidth: 'min(100%, 280px)' }} required defaultValue="">
                <option value="" disabled>请选择指导班级</option>
                {item.candidates.map((group) => (
                  <option key={group.id} value={group.id}>{group.name} · {group.mentor_name}</option>
                ))}
              </select>
              <button type="submit" className="btn-subtle" disabled={busy}>指定班级</button>
            </>
          ) : <span className="action-row-meta">等待学生加入适用班级</span>}
        </form>
      ))}
    </section>
  );
}
