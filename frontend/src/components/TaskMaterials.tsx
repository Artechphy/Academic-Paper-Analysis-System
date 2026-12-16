import { useEffect, useState, type FormEvent } from 'react';
import { Download, Files } from 'lucide-react';
import { apiV2, ApiError } from '../api/v2';
import type { ClassGroup, TaskMaterial, TaskMaterials, UserRole } from '../types/v2';
import { ModalDialog } from './ModalDialog';

function timestamp(value: string) {
  return new Date(value).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' });
}

function AdviceImage({ taskId, id }: { taskId: string; id: string }) {
  const [url, setUrl] = useState('');
  useEffect(() => {
    let disposed = false;
    let link = '';
    apiV2.materialFile(taskId, id).then((file) => {
      if (!disposed) {
        link = URL.createObjectURL(file);
        setUrl(link);
      }
    }).catch(() => { if (!disposed) setUrl('error'); });
    return () => { disposed = true; if (link) URL.revokeObjectURL(link); };
  }, [taskId, id]);
  if (url === 'error') return <p>配图读取失败，请刷新重试</p>;
  return url ? <img src={url} alt="选题建议配图" /> : null;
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

type Props = { taskId: string; role: UserRole; groups?: ClassGroup[] };

function MaterialContent({ taskId, role, groups = [] }: Props) {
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
    const image = payload.get('image');
    if (image instanceof File && !image.size) payload.delete('image');
    setBusy(true);
    setError('');
    try {
      await apiV2.publishMaterial(taskId, role === 'secretary' ? 'templates' : 'advice', payload);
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
  const { task, snapshot, templates, advice } = data;
  const classes = groups.filter((c) => c.status === 'active' && (!task.target_class_ids.length || task.target_class_ids.includes(c.id)));
  const canEdit = role === 'mentor' && task.status === 'published' && classes.length > 0;
  const latest = advice.filter((a, index) => advice.findIndex((b) => b.class_id === a.class_id) === index);
  const prior = advice.filter((a) => !latest.includes(a));
  const note = (item: TaskMaterial) => (
    <article key={item.id}>
      <div className="action-row-meta">{item.class_name} · {item.author} · {timestamp(item.created_at)}</div>
      <p>{item.body}</p>
      {item.file_name && <AdviceImage taskId={taskId} id={item.id} />}
    </article>
  );

  return (
    <div className="task-materials">
      <header>
        <div className="material-actions"><h3>{task.title}</h3>{refresh}</div>
        {task.description && <p>{task.description}</p>}
        <Countdown deadline={task.submit_deadline} />
        <p>提交截止　{timestamp(task.submit_deadline)}</p>
        <p>评审截止　{task.review_deadline ? timestamp(task.review_deadline) : '尚未设置'}</p>
        <p>交付格式　{task.submission_policy.formats.join(' / ').toUpperCase()} · {task.submission_policy.allow_resubmit ? '允许重交' : '不允许自主重交'}</p>
        <p>提交时须确认未解决的问题。自动检测结果仅供参考，终评由老师完成。</p>
      </header>
      {error && <div className="inline-error" role="alert">{error}</div>}
      <section>
        <h3>规范与模板</h3>
        {snapshot ? <details>
          <summary>{snapshot.name} · v{snapshot.version} · {snapshot.rules_payload.filter((r) => r.enabled).length} 条启用规则</summary>
          <p className="mono">快照 {snapshot.sha256.slice(0, 12)}</p>
          {snapshot.rules_payload.filter((r) => r.enabled).map((rule) => (
            <details key={rule.id}><summary>{rule.name} · {rule.severity === 'error' ? '错误' : '警告'}</summary>
              <p>{rule.description}</p><code>{JSON.stringify(rule.params)}</code></details>
          ))}
          {snapshot.manual_checklist.map((item) => <p key={item}>人工核对 · {item}</p>)}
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
      <section>
        <h3>导师选题建议{prior.length > 0 && ' · 已更新'}</h3>
        {!advice.length && <p>当前没有可查看的建议。</p>}
        {latest.map(note)}
        {prior.length > 0 && <details><summary>建议历史（{prior.length}）</summary>{prior.map(note)}</details>}
        {canEdit && (
          <form onSubmit={publish}>
            <select name="class_id" className="form-input" aria-label="建议适用班级" required>
              {classes.map((c) => <option value={c.id} key={c.id}>{c.name}</option>)}
            </select>
            <textarea name="body" aria-label="选题建议正文" className="form-input" rows={3} maxLength={5000} required placeholder="向所选班级发布选题方向和研究建议"/>
            <label>配图（可选，PNG 或 JPEG，最多 5 MB）<input name="image" type="file" accept="image/png,image/jpeg" /></label>
            <button className="cta-primary" disabled={busy}>发布选题建议</button>
          </form>
        )}
      </section>
      <section>
        <h3>终评标准</h3>
        {task.rubric_config.map((row) => <div key={row.id} className="material-actions"><span>{row.label}</span><strong>{row.weight}%</strong></div>)}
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
