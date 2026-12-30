import { useEffect, useState, type FormEvent } from 'react';
import { GitCompareArrows, Sparkles } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import { ConstraintsFields, SUGGESTED_CONSTRAINTS } from './AgentConstraints';
import { ModalDialog } from './ModalDialog';
import { MaterialButton } from './TaskMaterials';
import type { PaperTask, SpecTemplate, SpecUpgradeDiff, SpecUpgradeRecord, SpecUpgradeResponse } from '../types/v2';

function bumpVersion(current: string | null): string {
  if (!current) return '1.1.0';
  const parts = current.split('.').map((p) => Number.parseInt(p, 10));
  if (parts.length === 3 && parts.every((n) => Number.isFinite(n))) {
    return `${parts[0]}.${parts[1] + 1}.0`;
  }
  return `${current}.1`;
}

export function DiffSummaryBlock({ diff, summaries = [] }: { diff: SpecUpgradeDiff; summaries?: string[] }) {
  const unchanged = [diff.checklist_added, diff.checklist_removed, diff.constraints_added, diff.constraints_removed]
    .every((items) => items.length === 0);
  return (
    <div className="diff-block">
      <div className="diff-head mono">
        <span>
          规范 v{diff.previous_version} → v{diff.new_version}
        </span>
      </div>
      {summaries.length > 0 && (
        <ul className="diff-list">
          {summaries.map((text, idx) => <li key={idx}>变更说明：{text}</li>)}
        </ul>
      )}
      <ul className="diff-list">
        {diff.checklist_added.map((item) => <li key={`+${item}`}>清单新增：{item}</li>)}
        {diff.checklist_removed.map((item) => <li key={`-${item}`}>清单移除：{item}</li>)}
        {diff.constraints_added.map((item, idx) => <li key={`c+${idx}`}>给 Agent 的约束新增：{item}</li>)}
        {diff.constraints_removed.map((item, idx) => <li key={`c-${idx}`}>给 Agent 的约束移除：{item}</li>)}
        {unchanged && <li>提交前清单和给 Agent 的约束没有变化</li>}
      </ul>
    </div>
  );
}

interface SpecUpgradeDialogProps {
  open: boolean;
  task: PaperTask | null;
  templates: SpecTemplate[];
  onClose: () => void;
  onUpgraded: () => void;
  onNotify: (msg: string) => void;
}

export function SpecUpgradeDialog({
  open,
  task,
  templates,
  onClose,
  onUpgraded,
  onNotify,
}: SpecUpgradeDialogProps) {
  // Empty string keeps the current specification. Otherwise the id of the template to switch to.
  const [templateId, setTemplateId] = useState('');
  const [version, setVersion] = useState('');
  const [summary, setSummary] = useState('');
  const [currentChecklist, setCurrentChecklist] = useState<string[] | null>(null);
  const [checklistText, setChecklistText] = useState('');
  const [currentConstraints, setCurrentConstraints] = useState('');
  const [constraints, setConstraints] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SpecUpgradeResponse | null>(null);

  const taskId = task?.id;
  const snapshotId = task?.active_spec_snapshot_id;
  useEffect(() => {
    if (!open || !snapshotId) return;
    let active = true;
    setError(null);
    setResult(null);
    setSummary('');
    setTemplateId('');
    setCurrentChecklist(null);
    setConfirmed(false);
    apiV2
      .getSpecSnapshot(snapshotId)
      .then((snap) => {
        if (!active) return;
        setVersion(bumpVersion(snap.version));
        setCurrentChecklist(snap.manual_checklist);
        setChecklistText(snap.manual_checklist.join('\n'));
        setCurrentConstraints(snap.agent_constraints);
        setConstraints(snap.agent_constraints || SUGGESTED_CONSTRAINTS);
      })
      .catch((err) => {
        if (active) setError(err instanceof ApiError ? err.message : '加载当前规范快照失败');
      });
    return () => {
      active = false;
    };
    // The task's snapshot changes once the upgrade succeeds. Only opening the dialog may reset the form.
  }, [open, taskId]);

  function handleSource(id: string) {
    setTemplateId(id);
    const template = templates.find((t) => t.id === id);
    const checklist = id ? template?.manual_checklist : currentChecklist;
    setChecklistText((checklist ?? []).join('\n'));
    setConstraints((id && template?.agent_constraints) || currentConstraints || SUGGESTED_CONSTRAINTS);
    setConfirmed(false);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!task) return;
    setError(null);
    setSubmitting(true);
    try {
      const res = await apiV2.upgradeTaskSpec(task.id, {
        version: version.trim(),
        summary: summary.trim(),
        base: templateId ? 'template' : 'current_snapshot',
        source_rule_set_id: templateId || null,
        manual_checklist: checklistText.split('\n').map((line) => line.trim()).filter(Boolean),
        agent_constraints: constraints.trim(),
        constraints_confirmed: confirmed,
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

  return (
    <ModalDialog open={open} title={task ? `发布规范新快照 · ${task.title}` : '规范升版'} onClose={onClose}>
      <div className="dialog-stack">
        <div className="info-banner">
          <span>
            已正式提交的论文保留原来的规范。还没提交的学生会看到变更说明，以及清单和约束说明的差异，之后的提交以新规范为准。
          </span>
        </div>

        {error && (
          <div className="inline-error" role="alert">
            {error}
          </div>
        )}

        {!result && task && (
          <div className="constraints-source">
            <span>修改约束说明前，请先核对规范原文</span>
            <MaterialButton taskId={task.id} role="secretary" />
          </div>
        )}

        {!result ? (
          <form onSubmit={handleSubmit} className="dialog-stack">
            <div className="form-field">
              <label htmlFor="spec-upgrade-base">规范来源</label>
              <select
                id="spec-upgrade-base"
                className="form-input"
                value={templateId}
                onChange={(e) => handleSource(e.target.value)}
              >
                <option value="">沿用当前规范</option>
                {templates.filter((t) => t.publishable).map((t) => (
                  <option key={t.id} value={t.id}>换用：{t.name} (v{t.version})</option>
                ))}
              </select>
            </div>

            <div className="form-field">
              <label htmlFor="spec-upgrade-version">新规范版本号（当前 v{task?.active_spec_version || '1.0.0'}）</label>
              <input
                id="spec-upgrade-version"
                className="form-input mono"
                value={version}
                onChange={(e) => setVersion(e.target.value)}
                maxLength={32}
                required
              />
            </div>

            <div className="form-field">
              <label htmlFor="spec-upgrade-summary">变更说明（展示给还没提交的学生）</label>
              <textarea
                id="spec-upgrade-summary"
                className="form-input"
                rows={2}
                placeholder="例如：封面改用 2027 版样式，新增数据来源说明"
                value={summary}
                onChange={(e) => setSummary(e.target.value)}
                maxLength={2000}
                required
              />
            </div>

            <div className="form-field">
              <label htmlFor="spec-upgrade-checklist">提交前清单（每行一项）</label>
              <textarea
                id="spec-upgrade-checklist"
                className="form-input"
                rows={6}
                value={checklistText}
                onChange={(e) => setChecklistText(e.target.value)}
              />
            </div>

            <ConstraintsFields
              id="spec-upgrade-constraints"
              text={constraints}
              confirmed={confirmed}
              onText={(value) => { setConstraints(value); setConfirmed(false); }}
              onConfirmed={setConfirmed}
            />

            <div className="dialog-actions">
              <button type="button" className="btn-subtle" onClick={onClose}>
                取消
              </button>
              <button
                type="submit"
                className="cta-primary"
                disabled={submitting || currentChecklist === null || !summary.trim() || !constraints.trim() || !confirmed}
              >
                <Sparkles size={13} strokeWidth={1.65} />
                <span>{submitting ? '发布中…' : '确认发布新规范快照'}</span>
              </button>
            </div>
          </form>
        ) : (
          <div className="dialog-stack">
            <DiffSummaryBlock diff={result.diff} summaries={[result.upgrade.summary]} />
            <div className="dialog-actions">
              <button type="button" className="btn-subtle" onClick={onClose}>
                关闭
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
}

export function SpecDiffDialog({
  open,
  taskId,
  onClose,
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
        </div>
      </div>
    </ModalDialog>
  );
}
