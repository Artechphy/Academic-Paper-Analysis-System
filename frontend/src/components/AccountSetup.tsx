import { useState, type FormEvent } from 'react';
import { apiV2, ApiError } from '../api/v2';
import { ModalDialog } from './ModalDialog';

function IssueForm({ close }: { close: () => void }) {
  const [action, setAction] = useState<'reset' | 'create' | 'stop' | 'restore'>('reset');
  const [role, setRole] = useState<'student' | 'mentor'>('student');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [changed, setChanged] = useState('');
  const [issued, setIssued] = useState<{code: string; username: string; expires_at: string} | null>(null);

  async function issue(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const username = String(data.get('account')).trim();
    setBusy(true);
    setError('');
    try {
      const identity = {
        role, username, display_name: String(data.get('display_name')).trim(),
        student_no: role === 'student' ? String(data.get('student_no')).trim() : null,
      };
      if (action === 'stop' || action === 'restore') {
        await apiV2.setAccountActive({ ...identity, active: action === 'restore' });
        setChanged(action === 'stop'
          ? `账号「${username}」已停用，已登录的设备全部失效。班级、论文和提交记录都保留。`
          : `账号「${username}」已恢复，可以用原来的密码登录。忘记密码时再办理重置。`);
      } else {
        setIssued({ ...await apiV2.issueSetup({ action, ...identity }), username });
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '办理失败，请稍后重试');
    } finally {
      setBusy(false);
    }
  }

  if (changed) {
    return (
      <>
        <p role="status">{changed}</p>
        <div className="dialog-actions"><button className="cta-primary" onClick={close}>完成</button></div>
      </>
    );
  }
  if (issued) {
    return (
      <>
        <p>请将设置码私下交给账号「{issued.username}」本人。关闭后无法再次查看。</p>
        <output className="mono" style={{ overflowWrap: 'anywhere', userSelect: 'all' }}>{issued.code}</output>
        <p>有效至 {new Date(issued.expires_at).toLocaleString()}。请在登录页选择「首次设置或重置密码」。</p>
        <div className="dialog-actions"><button className="cta-primary" onClick={close}>完成并清除</button></div>
      </>
    );
  }
  return (
    <form className="ws-dialog-body" style={{ padding: 0 }} onSubmit={issue}>
      <label className="form-field">办理类型
        <select name="action" className="form-input" value={action}
          onChange={(event) => setAction(event.target.value as typeof action)}>
          <option value="reset">已导入或已有账号 · 设置或重置密码</option>
          <option value="create">新开通账号</option>
          <option value="stop">停用账号</option>
          <option value="restore">恢复停用的账号</option>
        </select>
      </label>
      <label className="form-field">身份
        <select name="role" className="form-input" value={role}
          onChange={(event) => setRole(event.target.value === 'mentor' ? 'mentor' : 'student')}>
          <option value="student">学生</option>
          <option value="mentor">导师</option>
        </select>
      </label>
      <label className="form-field">平台账号
        <input name="account" className="form-input" maxLength={64} required />
      </label>
      <label className="form-field">姓名
        <input name="display_name" className="form-input" maxLength={64} required />
      </label>
      {role === 'student' && <label className="form-field">学号
        <input name="student_no" className="form-input" maxLength={32} required />
      </label>}
      <label><input type="checkbox" required /> {action === 'stop'
        ? '已核对账号，确认停用后本人立即不能登录'
        : action === 'restore' ? '已核验本人身份，确认恢复登录' : '已核验本人身份，确认签发后旧设置码立即失效'}</label>
      {error && <div className="inline-error" role="alert">{error}</div>}
      <div className="dialog-actions">
        <button className="cta-primary" disabled={busy}>
          {action === 'stop' ? '停用账号' : action === 'restore' ? '恢复账号' : '签发一次性设置码'}
        </button>
      </div>
    </form>
  );
}

export function AccountSetup() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button className="btn-subtle" onClick={() => setOpen(true)}>办理账号</button>
      {open && <ModalDialog title="办理学生或导师账号" open onClose={() => setOpen(false)}>
        <IssueForm close={() => setOpen(false)} />
      </ModalDialog>}
    </>
  );
}
