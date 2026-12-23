import { useState, type FormEvent } from 'react';
import { Send } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import type { PaperTask, SpecTemplate } from '../types/v2';
import { FixedNotice } from './Declarations';
import { ModalDialog } from './ModalDialog';
import { MaterialButton } from './TaskMaterials';

const MAX_CONSTRAINTS = 10000;

/** Offered only when neither the template nor the specification in force has any text. */
export const SUGGESTED_CONSTRAINTS = [
  '只修改文字内容，不改动样式、字号、页边距等版式。',
  '不编造数据、实验结果和引用；缺少依据时写明缺什么，交给作者处理。',
  '新增或修改的引用须有可核对的出处。',
  '逐条对照导师意见修改，没有改的写明原因。',
  '修改后核对摘要、正文和结论中的数字与表述是否一致。',
].join('\n');

interface ConstraintsFieldsProps {
  id: string;
  text: string;
  confirmed: boolean;
  onText: (text: string) => void;
  onConfirmed: (confirmed: boolean) => void;
}

/** The confirmation is about the exact text on screen, so callers clear it whenever the text changes. */
export function ConstraintsFields({ id, text, confirmed, onText, onConfirmed }: ConstraintsFieldsProps) {
  return (
    <>
      <div className="form-field">
        <label htmlFor={id}>给 Agent 的约束说明（每行一条，学生可见，并随任务发给学生的 Agent）</label>
        <textarea
          id={id}
          className="form-input"
          rows={7}
          value={text}
          onChange={(e) => onText(e.target.value)}
          maxLength={MAX_CONSTRAINTS}
          required
        />
      </div>
      <label className="checkbox-item">
        <input type="checkbox" checked={confirmed} onChange={(e) => onConfirmed(e.target.checked)} required />
        <span>我已对照规范原文核对上面的约束说明，确认由它约束学生的 Agent</span>
      </label>
      <FixedNotice />
    </>
  );
}

interface PublishTaskDialogProps {
  task: PaperTask | null;
  templates: SpecTemplate[];
  onClose: () => void;
  onPublished: (task: PaperTask) => void;
}

export function PublishTaskDialog({ task, ...props }: PublishTaskDialogProps) {
  return (
    <ModalDialog open={task !== null} title={task ? `发布任务 · ${task.title}` : '发布任务'} onClose={props.onClose}>
      {task && <PublishForm key={task.id} task={task} {...props} />}
    </ModalDialog>
  );
}

function PublishForm({ task, templates, onClose, onPublished }: PublishTaskDialogProps & { task: PaperTask }) {
  const template = templates.find((item) => item.id === task.source_rule_set_id);
  const [text, setText] = useState(template?.agent_constraints || SUGGESTED_CONSTRAINTS);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      onPublished(await apiV2.publishTask(task.id, { agent_constraints: text.trim(), constraints_confirmed: confirmed }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '发布失败');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="dialog-stack">
      <div className="info-banner">
        <span>发布后规范、提交前清单和约束说明一起冻结，要改只能发布新规范。</span>
      </div>
      {error && <div className="inline-error" role="alert">{error}</div>}
      <div className="constraints-source">
        <span>规范原文：{template ? `${template.name} v${template.version}` : '任务所选模板'}</span>
        <MaterialButton taskId={task.id} role="secretary" />
        {template && (
          <details>
            <summary>提交前清单 {template.manual_checklist.length} 项</summary>
            <ul className="diff-list">{template.manual_checklist.map((item) => <li key={item}>{item}</li>)}</ul>
          </details>
        )}
      </div>
      <form className="dialog-stack" onSubmit={submit}>
        <ConstraintsFields
          id="publish-constraints"
          text={text}
          confirmed={confirmed}
          onText={(value) => { setText(value); setConfirmed(false); }}
          onConfirmed={setConfirmed}
        />
        <div className="dialog-actions">
          <button type="button" className="btn-subtle" onClick={onClose}>取消</button>
          <button type="submit" className="cta-primary" disabled={busy || !confirmed || !text.trim()}>
            <Send size={13} strokeWidth={1.65} />
            <span>{busy ? '发布中…' : '发布并冻结快照'}</span>
          </button>
        </div>
      </form>
    </div>
  );
}
