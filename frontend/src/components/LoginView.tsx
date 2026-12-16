import { useState, type FormEvent } from 'react';
import { BookOpen, LogIn } from 'lucide-react';
import { ApiError, apiV2, setStoredToken } from '../api/v2';
import type { Account } from '../types/v2';

interface LoginViewProps {
  onAuthenticated: (user: Account) => void;
}

export function LoginView({ onAuthenticated }: LoginViewProps) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [setting, setSetting] = useState(false);
  const [message, setMessage] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!username.trim() || !password) return;
    setSubmitting(true);
    setError(null);
    try {
      if (setting) {
        const form = new FormData(event.currentTarget);
        if (password !== form.get('confirm')) {
          setError('两次输入的密码不一致');
          return;
        }
        await apiV2.setPassword(username.trim(), String(form.get('code')).trim(), password);
        setSetting(false);
        setPassword('');
        setMessage('密码已设置，请使用新密码登录');
        return;
      }
      const res = await apiV2.login(username.trim(), password);
      setStoredToken(res.access_token);
      onAuthenticated(res.user);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '登录失败，请检查服务连接');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="login-stage">
      <section className="login-card" aria-labelledby="login-heading">
        <div className="login-head">
          <div className="ws-brand">
            <span className="ws-brand-mark" aria-hidden="true">
              <BookOpen size={13} strokeWidth={1.8} />
            </span>
            <span>校园论文分析与协作平台</span>
          </div>
          <h1 id="login-heading" className="login-title">
            {setting ? '首次设置或重置密码' : '登录工作台'}
          </h1>
          <p className="login-sub">
            {setting ? '学生和导师请向教秘领取设置码，教秘请联系本机管理员。' : '按学生、导师或教秘身份进入专属论文协作空间。'}
          </p>
        </div>

        <form onSubmit={handleSubmit} className="ws-dialog-body" style={{ padding: 0 }}>
          <div className="form-field">
            <label htmlFor="login-username">账号</label>
            <input
              id="login-username"
              name="username"
              type="text"
              autoComplete="username"
              className="form-input"
              placeholder="输入平台账号（如 stu_zhang）"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
            />
          </div>

          {setting && <label className="form-field">一次性设置码
            <input className="form-input" type="password" name="code" required autoComplete="one-time-code" />
          </label>}
          <div className="form-field">
            <label htmlFor="login-password">{setting ? '新密码（至少 12 个字符）' : '密码'}</label>
            <input
              id="login-password"
              name="password"
              type="password"
              autoComplete={setting ? 'new-password' : 'current-password'}
              minLength={setting ? 12 : 1}
              maxLength={256}
              className="form-input"
              placeholder={setting ? '输入新密码' : '输入登录密码'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>

          {setting && <label className="form-field">确认新密码
            <input className="form-input" type="password" name="confirm" required autoComplete="new-password" />
          </label>}
          {message && <p role="status">{message}</p>}
          {error && (
            <div className="inline-error" role="alert">
              {error}
            </div>
          )}

          <button type="submit" className="cta-primary cta-lg cta-full" disabled={submitting}>
            <LogIn size={15} strokeWidth={1.65} />
            <span>{submitting ? '处理中…' : setting ? '确认设置密码' : '登录工作台'}</span>
          </button>
          <button type="button" className="btn-subtle" disabled={submitting} onClick={() => {
            setPassword('');
            setMessage('');
            setError(null);
            setSetting(!setting);
          }}>{setting ? '返回登录' : '首次设置或重置密码'}</button>
        </form>

        <div className="login-hint">
          本地演示环境（需开启演示初始化）支持学生 <span className="mono">stu_zhang</span>、导师{' '}
          <span className="mono">mentor_chen</span>、教秘 <span className="mono">sec_lin</span>。
        </div>
      </section>
    </main>
  );
}
