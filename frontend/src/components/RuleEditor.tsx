import { useState } from 'react';
import type { RuleItem } from '../types/v2';
import { apiV2, ApiError } from '../api/v2';
import { ModalDialog } from './ModalDialog';

export function RuleEditor({ rule, onSave }: { rule: RuleItem; onSave: (rule: RuleItem) => void }) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  return <>
    <button className="btn-subtle" onClick={() => { setOpen(true); setError(''); }}>调整参数</button>
    {open && <ModalDialog open title={rule.name} onClose={() => setOpen(false)}>
      <p>{rule.description}。修改仅影响此后发布的规范快照。</p>
      <form className="rule-editor" onSubmit={async (event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        setBusy(true);
        try {
          const params = Object.fromEntries(Object.entries(rule.params).map(([key, value]) => {
            const raw = String(data.get('param-' + key));
            return [key, typeof value === 'string' ? raw : JSON.parse(raw)];
          }));
          const updated = await apiV2.patchTemplateRule(rule.rule_set_id, rule.id, {
            severity: data.get('severity') === 'warning' ? 'warning' : 'error', params,
          });
          onSave(updated);
          setOpen(false);
        } catch (err) {
          setError(err instanceof ApiError ? err.message : '请检查数值、数组或对象的格式');
        } finally {
          setBusy(false);
        }
      }}>
        <label>级别<select className="form-input" name="severity" defaultValue={rule.severity}>
          <option value="error">错误</option><option value="warning">警告</option>
        </select></label>
        {Object.entries(rule.params).map(([key, value]) => (
          <label key={key}>{key}
            {typeof value === 'object' ?
              <textarea className="form-input mono" name={'param-' + key} defaultValue={JSON.stringify(value, null, 2)} rows={6} /> :
              <input className="form-input mono" name={'param-' + key} type={typeof value === 'number' ? 'number' : 'text'}
                step="any" defaultValue={String(value)} required />}
          </label>
        ))}
        {error && <p role="alert" className="inline-error">{error}</p>}
        <button disabled={busy} className="cta-primary">保存规则</button>
      </form>
    </ModalDialog>}
  </>;
}
