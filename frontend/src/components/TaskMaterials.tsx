import { useEffect, useState, type FormEvent } from 'react';
import { Download, Files } from 'lucide-react';
import { apiV2, ApiError } from '../api/v2';
import type { TaskMaterial, TaskMaterials, UserRole } from '../types/v2';
import { ModalDialog } from './ModalDialog';

function timestamp(value: string) {
  return new Date(value).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' });
}

function Countdown({ deadline }: { deadline: string }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 30000);
    return () => window.clearInterval(timer);
  }, []);
  const remaining = Math.ceil((Date.parse(deadline) - now) / 60000);
  return <strong>{remaining <= 0 ? '提交已截止' : `距提交截止 ${Math.floor(remaining / 1440)} 天 ${Math.floor(remaining / 60) % 24} 小时 ${remaining % 60} 分`}</strong>;
}

type Props = { taskId: string; role: UserRole };

function MaterialContent({ taskId, role }: Props) {
  const [data, setData] = useState<TaskMaterials | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    let active = true;
    setError('');
    apiV2.materials(taskId).then((res) => {
      if (active) setData(res);
    }).catch((err) => {
      if (active) { setData(null); setError(err instanceof ApiError ? err.message : '资料加载失败'); }
    });
    return () => { active = false; };
  }, [taskId, reload]);

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const payload = new FormData(form);
    setBusy(true);
    setError('');
    try {
      await apiV2.publishTemplate(taskId, payload);
      form.reset();
      setReload((n) => n + 1);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '资料发布失败');
    } finally {
      setBusy(false);
    }
  }

  async function download(item: TaskMaterial) {
    setError('');
    try {
      const link = document.createElement('a');
      link.href = URL.createObjectURL(await apiV2.materialFile(taskId, item.id));
      link.download = item.file_name || '论文模板';
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } catch {
      setError('模板下载失败，请刷新资料并检查权限');
    }
  }

  const refresh = <button className="btn-subtle" onClick={() => setReload((n) => n + 1)}>刷新资料</button>;
  if (!data) return error ? <div role="alert">{error} {refresh}</div> : <p>正在加载任务资料…</p>;
  const { task, snapshot, templates } = data;

  return (
    <div className="task-materials">
      <header>
        <div className="material-actions"><h3>{task.title}</h3>{refresh}</div>
        {task.description && <p>{task.description}</p>}
        <Countdown deadline={task.submit_deadline} />
        <p>提交截止　{timestamp(task.submit_deadline)}</p>
        <p>交付格式　{task.submission_policy.formats.join(' / ').toUpperCase()} · {task.submission_policy.allow_resubmit ? '截止前可以重新提交' : '只能提交一次'}</p>
      </header>
      {error && <div className="inline-error" role="alert">{error}</div>}
      <section>
        <h3>规范与模板</h3>
        {snapshot ? <details>
          <summary>{snapshot.name} · v{snapshot.version} · 提交前清单 {snapshot.manual_checklist.length} 项</summary>
          <p className="mono">快照 {snapshot.sha256.slice(0, 12)}</p>
          {snapshot.manual_checklist.map((item) => <p key={item}>{item}</p>)}
          {snapshot.agent_constraints && <>
            <h4>给 Agent 的约束说明</h4>
            <p className="constraints-text">{snapshot.agent_constraints}</p>
          </>}
        </details> : <p>发布后显示冻结规范。</p>}
        {!templates.length && <p>尚未上传模板。</p>}
        {templates.map((item, index) => (
          <div key={item.id} className="material-actions">
            <span>{index === 0 && templates.length > 1 ? '已更新 · ' : ''}{item.file_name} · {timestamp(item.created_at)}</span>
            <button className="btn-subtle" onClick={() => download(item)}><Download size={13} />下载模板</button>
          </div>
        ))}
        {role === 'secretary' && ['draft', 'published'].includes(task.status) && (
          <form onSubmit={publish}>
            <input name="file" type="file" aria-label="选择模板文件" accept=".docx,.pdf" required />
            <button className="btn-subtle" disabled={busy}>上传模板</button>
          </form>
        )}
      </section>
    </div>
  );
}

export function MaterialButton(props: Props) {
  const [open, setOpen] = useState(false);
  return <>
    <button type="button" className="btn-subtle" onClick={() => setOpen(true)}><Files size={13} />任务资料</button>
    {open && <ModalDialog open title="任务资料" onClose={() => setOpen(false)}><MaterialContent {...props} /></ModalDialog>}
  </>;
}
