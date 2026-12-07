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
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!username.trim() || !password) return;
    setSubmitting(true);
    setError(null);
    try {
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
            登录工作台
          </h1>
          <p className="login-sub">
            按学生、导师或教秘身份进入专属论文协作空间。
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

          <div className="form-field">
            <label htmlFor="login-password">密码</label>
            <input
              id="login-password"
              name="password"
              type="password"
              autoComplete="current-password"
              className="form-input"
              placeholder="输入登录密码"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>

          {error && (
            <div className="inline-error" role="alert">
              {error}
            </div>
          )}

          <button type="submit" className="cta-primary cta-lg cta-full" disabled={submitting}>
            <LogIn size={15} strokeWidth={1.65} />
            <span>{submitting ? '正在验证身份…' : '登录工作台'}</span>
          </button>
        </form>

        <div className="login-hint">
          本地演示环境（需开启演示初始化）支持学生 <span className="mono">stu_zhang</span>、导师{' '}
          <span className="mono">mentor_chen</span>、教秘 <span className="mono">sec_lin</span>。
        </div>
      </section>
    </main>
  );
}
