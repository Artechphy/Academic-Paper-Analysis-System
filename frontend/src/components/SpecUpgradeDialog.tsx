import { useEffect, useState, type FormEvent } from 'react';
import { GitCompareArrows, RefreshCw, Sparkles } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import { ModalDialog } from './ModalDialog';
import type {
  BatchRejudgeResponse,
  PaperTask,
  RuleItem,
  SpecSnapshot,
  SpecUpgradeDiff,
  SpecUpgradeRecord,
  SpecUpgradeResponse,
} from '../types/v2';

function bumpVersion(current: string | null): string {
  if (!current) return '1.1.0';
  const parts = current.split('.').map((p) => Number.parseInt(p, 10));
  if (parts.length === 3 && parts.every((n) => Number.isFinite(n))) {
    return `${parts[0]}.${parts[1] + 1}.0`;
  }
  return `${current}.1`;
}

export function DiffSummaryBlock({ diff }: { diff: SpecUpgradeDiff }) {
  return (
    <div className="diff-block">
      <div className="diff-head mono">
        <span>
          v{diff.previous_version} → v{diff.new_version}
        </span>
        <span>共 {diff.total_changes} 项变更</span>
      </div>
      {diff.changed.length > 0 && (
        <ul className="diff-list">
          {diff.changed.map((c) => (
            <li key={c.rule_code}>
              <strong className="mono">{c.rule_code}</strong>（{c.rule_name}）：
              {Object.entries(c.changes)
                .map(([field, pair]) => `${field}: ${JSON.stringify(pair.before)} → ${JSON.stringify(pair.after)}`)
                .join('；')}
            </li>
          ))}
        </ul>
      )}
      {diff.added.length > 0 && (
        <ul className="diff-list">
          {diff.added.map((a) => (
            <li key={a.rule_code}>
              新增规则 <strong className="mono">{a.rule_code}</strong>（{a.rule_name}）
            </li>
          ))}
        </ul>
      )}
      {diff.removed.length > 0 && (
        <ul className="diff-list">
          {diff.removed.map((r) => (
            <li key={r.rule_code}>
              移除规则 <strong className="mono">{r.rule_code}</strong>（{r.rule_name}）
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

interface SpecUpgradeDialogProps {
  open: boolean;
  task: PaperTask | null;
  onClose: () => void;
  onUpgraded: () => void;
  onNotify: (msg: string) => void;
}

export function SpecUpgradeDialog({
  open,
  task,
  onClose,
  onUpgraded,
  onNotify,
}: SpecUpgradeDialogProps) {
  const [base, setBase] = useState<'current_snapshot' | 'template'>('current_snapshot');
  const [version, setVersion] = useState('');
  const [summary, setSummary] = useState('');
  const [snapshot, setSnapshot] = useState<SpecSnapshot | null>(null);
  const [selectedRuleCode, setSelectedRuleCode] = useState('');
  const [overrideEnabled, setOverrideEnabled] = useState<boolean>(true);
  const [overrideSeverity, setOverrideSeverity] = useState<'error' | 'warning'>('error');
  const [overrideParamsJson, setOverrideParamsJson] = useState('{}');
  const [submitting, setSubmitting] = useState(false);
  const [rejudging, setRejudging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SpecUpgradeResponse | null>(null);
  const [batchResult, setBatchResult] = useState<BatchRejudgeResponse | null>(null);

  useEffect(() => {
    if (!open || !task?.active_spec_snapshot_id) return;
    let active = true;
    setError(null);
    setResult(null);
    setBatchResult(null);
    setVersion(bumpVersion(task.active_spec_version));
    setSummary('');
    setBase('current_snapshot');
    apiV2
      .getSpecSnapshot(task.active_spec_snapshot_id)
      .then((snap) => {
        if (!active) return;
        setSnapshot(snap);
        const first = snap.rules_payload[0];
        if (first) {
          setSelectedRuleCode(first.rule_code);
          setOverrideEnabled(first.enabled);
          setOverrideSeverity(first.severity);
          setOverrideParamsJson(JSON.stringify(first.params, null, 2));
        }
      })
      .catch((err) => {
        if (active) setError(err instanceof ApiError ? err.message : '加载当前规范快照失败');
      });
    return () => {
      active = false;
    };
  }, [open, task]);

  function handleSelectRule(code: string) {
    setSelectedRuleCode(code);
    const rule: RuleItem | undefined = snapshot?.rules_payload.find((r) => r.rule_code === code);
    if (rule) {
      setOverrideEnabled(rule.enabled);
      setOverrideSeverity(rule.severity);
      setOverrideParamsJson(JSON.stringify(rule.params, null, 2));
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!task) return;
    setError(null);
    let overrides: { rule_code: string; enabled?: boolean; severity?: 'error' | 'warning'; params?: Record<string, unknown> }[] = [];
    if (base === 'current_snapshot' && selectedRuleCode) {
      let parsedParams: Record<string, unknown>;
      try {
        parsedParams = JSON.parse(overrideParamsJson);
      } catch {
        setError('规则参数 JSON 格式无效');
        return;
      }
      overrides = [
        {
          rule_code: selectedRuleCode,
          enabled: overrideEnabled,
          severity: overrideSeverity,
          params: parsedParams,
        },
      ];
    }
    setSubmitting(true);
    try {
      const res = await apiV2.upgradeTaskSpec(task.id, {
        version: version.trim(),
        summary: summary.trim(),
        base,
        rule_overrides: overrides,
      });
      setResult(res);
      onUpgraded();
      onNotify(`已发布新规范快照 v${res.new_snapshot.version}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '规范升版失败');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleBatchRejudge() {
    if (!task) return;
    setRejudging(true);
    setError(null);
    try {
      const res = await apiV2.batchRejudgeTask(task.id);
      setBatchResult(res);
      onUpgraded();
      onNotify(`批量免重传重判完成：成功 ${res.rejudged_count} 篇，跳过 ${res.skipped_count} 篇`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '批量重判失败');
    } finally {
      setRejudging(false);
    }
  }

  return (
    <ModalDialog open={open} title={task ? `发布规范新快照 · ${task.title}` : '规范升版'} onClose={onClose}>
      <div className="dialog-stack">
        <div className="info-banner">
          <span>
            发布新规范快照不会修改历史正式交付与已终评记录的旧规范依据；未提交工作空间可复用已有解析快照免重传重判。
          </span>
        </div>

        {error && (
          <div className="inline-error" role="alert">
            {error}
          </div>
        )}

        {!result ? (
          <form onSubmit={handleSubmit} className="dialog-stack">
            <div className="form-field">
              <label htmlFor="spec-upgrade-base">升版来源</label>
              <select
                id="spec-upgrade-base"
                className="form-input"
                value={base}
                onChange={(e) => setBase(e.target.value as 'current_snapshot' | 'template')}
              >
                <option value="current_snapshot">基于当前冻结快照微调单条规则</option>
                <option value="template">同步最新基础规范模板（需先在规范配置库调整）</option>
              </select>
            </div>

            <div className="form-field">
              <label htmlFor="spec-upgrade-version">新规范版本号（当前 v{task?.active_spec_version || '1.0.0'}）</label>
              <input
                id="spec-upgrade-version"
                className="form-input mono"
                value={version}
                onChange={(e) => setVersion(e.target.value)}
                required
              />
            </div>

            <div className="form-field">
              <label htmlFor="spec-upgrade-summary">变更说明（将展示给未提交学生）</label>
              <textarea
                id="spec-upgrade-summary"
                className="form-input"
                rows={2}
                placeholder="例如：放宽文件名命名规则正则，兼容学号下划线格式"
                value={summary}
                onChange={(e) => setSummary(e.target.value)}
                required
              />
            </div>

            {base === 'current_snapshot' && snapshot && (
              <>
                <div className="form-field">
                  <label htmlFor="spec-upgrade-rule">选择待调整规则</label>
                  <select
                    id="spec-upgrade-rule"
                    className="form-input"
                    value={selectedRuleCode}
                    onChange={(e) => handleSelectRule(e.target.value)}
                  >
                    {snapshot.rules_payload.map((r) => (
                      <option key={r.rule_code} value={r.rule_code}>
                        {r.rule_code} · {r.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="form-inline-pair">
                  <label className="checkbox-inline">
                    <input
                      type="checkbox"
                      checked={overrideEnabled}
                      onChange={(e) => setOverrideEnabled(e.target.checked)}
                    />
                    <span>启用该规则</span>
                  </label>
                  <select
                    aria-label="规则级别"
                    className="form-input"
                    value={overrideSeverity}
                    onChange={(e) => setOverrideSeverity(e.target.value as 'error' | 'warning')}
                  >
                    <option value="error">错误（Error）</option>
                    <option value="warning">警告（Warning）</option>
                  </select>
                </div>

                <div className="form-field">
                  <label htmlFor="spec-upgrade-params">规则参数（JSON）</label>
                  <textarea
                    id="spec-upgrade-params"
                    className="form-input mono"
                    rows={4}
                    value={overrideParamsJson}
                    onChange={(e) => setOverrideParamsJson(e.target.value)}
                  />
                </div>
              </>
            )}

            <div className="dialog-actions">
              <button type="button" className="btn-subtle" onClick={onClose}>
                取消
              </button>
              <button type="submit" className="cta-primary" disabled={submitting}>
                <Sparkles size={13} strokeWidth={1.65} />
                <span>{submitting ? '发布中…' : '确认发布新规范快照'}</span>
              </button>
            </div>
          </form>
        ) : (
          <div className="dialog-stack">
            <DiffSummaryBlock diff={result.diff} />
            <div className="prop-sheet">
              <div className="prop-row">
                <span className="prop-key">新快照版本</span>
                <span className="prop-val mono">
                  v{result.new_snapshot.version} ({result.new_snapshot.sha256.slice(0, 10)})
                </span>
              </div>
              <div className="prop-row">
                <span className="prop-key">待重判未交稿</span>
                <span className="prop-val mono">{result.pending_rejudge_count} 篇</span>
              </div>
            </div>

            {batchResult && (
              <div className="info-banner" role="status">
                <span>
                  批量免重传重判结果：已重判 <strong className="mono">{batchResult.rejudged_count}</strong> 篇，
                  无需重判 <strong className="mono">{batchResult.skipped_count}</strong> 篇，
                  失败 <strong className="mono">{batchResult.failed_count}</strong> 篇。
                </span>
              </div>
            )}

            <div className="dialog-actions">
              <button type="button" className="btn-subtle" onClick={onClose}>
                关闭
              </button>
              <button
                type="button"
                className="cta-primary"
                disabled={rejudging}
                onClick={handleBatchRejudge}
              >
                <RefreshCw size={13} strokeWidth={1.65} />
                <span>{rejudging ? '批量重判中…' : '批量免重传重判未交稿'}</span>
              </button>
            </div>
          </div>
        )}
      </div>
    </ModalDialog>
  );
}

interface SpecDiffDialogProps {
  open: boolean;
  taskId: string | null;
  onClose: () => void;
  onRejudgeNow?: () => void;
  canRejudge?: boolean;
  rejudging?: boolean;
}

export function SpecDiffDialog({
  open,
  taskId,
  onClose,
  onRejudgeNow,
  canRejudge = false,
  rejudging = false,
}: SpecDiffDialogProps) {
  const [records, setRecords] = useState<SpecUpgradeRecord[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open || !taskId) return;
    let active = true;
    setLoading(true);
    apiV2
      .listTaskSpecUpgrades(taskId)
      .then((rows) => {
        if (active) setRecords(rows);
      })
      .catch(() => {
        if (active) setRecords([]);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, taskId]);

  return (
    <ModalDialog open={open} title="任务规范变更记录与差异" onClose={onClose}>
      <div className="dialog-stack">
        {loading ? (
          <div className="empty-state">正在加载规范变更差异…</div>
        ) : records.length === 0 ? (
          <div className="empty-state">当前任务暂无规范升版记录。</div>
        ) : (
          records.map((rec) => (
            <div key={rec.id} className="upgrade-record-card">
              <div className="upgrade-record-head">
                <span className="status-inline">
                  <GitCompareArrows size={13} strokeWidth={1.65} />
                  <strong>{rec.summary}</strong>
                </span>
                <span className="cell-sub mono">
                  {rec.upgraded_by_name || '教秘'} · {new Date(rec.created_at).toLocaleString('zh-CN')}
                </span>
              </div>
              <DiffSummaryBlock diff={rec.diff} />
            </div>
          ))
        )}

        <div className="dialog-actions">
          <button type="button" className="btn-subtle" onClick={onClose}>
            关闭
          </button>
          {canRejudge && onRejudgeNow && (
            <button type="button" className="cta-primary" disabled={rejudging} onClick={onRejudgeNow}>
              <RefreshCw size={13} strokeWidth={1.65} />
              <span>{rejudging ? '重判中…' : '立即按新规范免重传重判'}</span>
            </button>
          )}
        </div>
      </div>
    </ModalDialog>
  );
}
