import { MaterialButton } from './TaskMaterials';
import { RuleEditor } from './RuleEditor';
import { AccountSetup } from './AccountSetup';
import { GuidanceQueue } from './GuidanceQueue';
import { useState, type FormEvent } from 'react';
import {
  ArrowRight,
  CalendarClock,
  Copy,
  FileCheck2,
  FolderPlus,
  KeyRound,
  Lock,
  Plus,
  Send,
  SlidersHorizontal,
  Users,
} from 'lucide-react';
import type {
  Account,
  ClassGroup,
  DegreeLevel,
  PaperTask,
  RubricDimension,
  SubmissionPolicy,
  RuleItem,
  SpecSnapshot,
  SpecTemplate,
  SpecTemplateDetail,
  WorkspaceSummary,
} from '../types/v2';

const DEFAULT_RUBRIC_DIMENSIONS: RubricDimension[] = [
  { id: 'topic', label: '选题价值与综述', weight: 25 },
  { id: 'method', label: '研究方法与深度', weight: 30 },
  { id: 'experiment', label: '实验与数据分析', weight: 30 },
  { id: 'writing', label: '学术规范与写作', weight: 15 },
];

const DEGREE_LABEL: Record<string, string> = {
  bachelor: '本科毕业论文',
  master: '硕士学位论文',
  doctor: '博士学位论文',
  course: '课程论文',
  general: '通用规范',
};

const TASK_STATUS_LABEL: Record<string, string> = {
  draft: '草稿',
  published: '已发布',
  closed: '已截止',
  completed: '已完成',
  archived: '已归档',
};

function fmtDate(iso: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit' });
}

function fmtDeadline(iso: string | null): {
  text: string;
  badge: string;
  tone: 'danger' | 'warn' | 'accent';
} {
  if (!iso) return { text: '—', badge: '', tone: 'accent' };
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return { text: iso, badge: '', tone: 'accent' };
  const text = d.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
  const diffMs = d.getTime() - Date.now();
  if (diffMs <= 0) return { text, badge: '已截止', tone: 'danger' };
  const hours = Math.ceil(diffMs / 3600000);
  if (hours <= 24) return { text, badge: `剩 ${hours} 小时`, tone: 'danger' };
  const days = Math.ceil(diffMs / 86400000);
  if (days <= 7) return { text, badge: `剩 ${days} 天`, tone: 'warn' };
  return { text, badge: `剩 ${days} 天`, tone: 'accent' };
}

interface StudentTasksViewProps {
  classes: ClassGroup[];
  tasks: PaperTask[];
  workspaces: WorkspaceSummary[];
  busyTaskId: string | null;
  onClaimTask: (taskId: string) => void;
  onOpenWorkspace: (workspaceId: string) => void;
  onOpenJoinClass: () => void;
}

export function StudentTasksView({
  classes,
  tasks,
  workspaces,
  busyTaskId,
  onClaimTask,
  onOpenWorkspace,
  onOpenJoinClass,
}: StudentTasksViewProps) {
  const wsByTask = new Map(workspaces.map((w) => [w.task_id, w]));

  return (
    <div className="board-page">
      <header className="doc-header">
        <div className="doc-eyebrow">
          <span>学生工作台</span>
          <span>·</span>
          <span className="mono">{classes.length} 个已加入班级</span>
        </div>
        <h1 className="doc-title">论文任务与班级</h1>
        <p className="page-subtitle">
          查看适用论文任务并一键认领生成个人工作空间，无需重复填写学号与导师信息。
        </p>
      </header>

      <div className="section-head">
        <h2 className="section-title">适用论文任务 ({tasks.length})</h2>
        <button type="button" className="btn-subtle" onClick={onOpenJoinClass}>
          <KeyRound size={13} strokeWidth={1.65} />
          <span>凭邀请码加入班级</span>
        </button>
      </div>

      {tasks.length === 0 ? (
        <div className="empty-state">
          暂无适用的已发布论文任务。若尚未入班，可先凭导师邀请码加入班级。
        </div>
      ) : (
        <div className="action-list">
          {tasks.map((task) => {
            const ws = wsByTask.get(task.id);
            const claimedId = ws?.id ?? task.claimed_workspace_id;
            const deadline = fmtDeadline(task.submit_deadline);
            const formats = (task.submission_policy?.formats ?? ['docx', 'pdf'])
              .map((f) => f.toUpperCase())
              .join(' / ');
            return (
              <div key={task.id} className="action-row">
                <div className="action-row-main">
                  <div className="action-row-title">{task.title}</div>
                  <div className="task-card-deadline-row">
                    <span className="deadline-pill" data-tone={deadline.tone}>
                      <CalendarClock size={12} strokeWidth={1.85} aria-hidden="true" />
                      <span className="mono">提交截止 {deadline.text}</span>
                      {deadline.badge && <strong>· {deadline.badge}</strong>}
                    </span>
                    <span className="task-req-chip mono">格式要求：{formats}</span>
                  </div>
                  {task.description?.trim() && (
                    <div className="task-card-desc">提交要求：{task.description.trim()}</div>
                  )}
                  <div className="action-row-meta">
                    <span>{DEGREE_LABEL[task.degree_level] || task.degree_level}</span>
                    {task.academic_term && <span>{task.academic_term}</span>}
                    {task.active_spec_version && (
                      <span className="mono">规范 v{task.active_spec_version}</span>
                    )}
                  </div>
                </div>
                <div className="action-row-ops">
                  <MaterialButton taskId={task.id} role="student" />
                  {claimedId ? (
                    <button
                      type="button"
                      className="btn-subtle"
                      onClick={() => onOpenWorkspace(claimedId)}
                    >
                      <span>进入工作空间</span>
                      <ArrowRight size={13} strokeWidth={1.65} />
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="cta-primary"
                      disabled={busyTaskId === task.id}
                      onClick={() => onClaimTask(task.id)}
                    >
                      <FolderPlus size={13} strokeWidth={1.65} />
                      <span>{busyTaskId === task.id ? '认领中…' : '一键认领'}</span>
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      <div className="section-head">
        <h2 className="section-title">已加入班级 ({classes.length})</h2>
      </div>

      {classes.length === 0 ? (
        <div className="empty-state">尚未加入任何指导班级。</div>
      ) : (
        <div className="action-list">
          {classes.map((cls) => (
            <div key={cls.id} className="action-row">
              <div className="action-row-main">
                <div className="action-row-title">{cls.name}</div>
                <div className="action-row-meta">
                  <span>指导教师：{cls.mentor_name}</span>
                  <span className="mono">邀请码 {cls.invite_code}</span>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

interface MentorClassesViewProps {
  tasks: PaperTask[];
  classes: ClassGroup[];
  selectedClassId: string | null;
  members: Account[];
  workspaces: WorkspaceSummary[];
  onSelectClass: (classId: string) => void;
  onResetInvite: (group: ClassGroup) => void;
  onRemoveMember: (group: ClassGroup, student: Account) => void;
  onCopyInvite: (code: string) => void;
  onOpenImport: (classId: string) => void;
  onOpenWorkspace: (workspaceId: string) => void;
}

export function MentorClassesView({
  tasks,
  classes,
  selectedClassId,
  members,
  workspaces,
  onSelectClass,
  onResetInvite,
  onRemoveMember,
  onCopyInvite,
  onOpenImport,
  onOpenWorkspace,
}: MentorClassesViewProps) {
  const activeClass = classes.find((c) => c.id === selectedClassId) ?? classes[0] ?? null;

  return (
    <div className="board-page">
      <header className="doc-header">
        <div className="doc-eyebrow">
          <span>导师指导台</span>
          <span>·</span>
          <span className="mono">{classes.length} 个班级</span>
        </div>
        <h1 className="doc-title">指导班级与学生论文进度</h1>
        <p className="page-subtitle">
          独立创建指导班级、管理邀请码与成员名单，并查看所带学生的版本上传与自动格式检测概况。
        </p>
      </header>

      {tasks.length > 0 && <section>
        <div className="section-head"><h2 className="section-title">任务与选题建议</h2></div>
        {tasks.map((task) => <div className="material-actions" key={task.id}>
          <span>{task.title}</span><MaterialButton taskId={task.id} role="mentor" groups={classes} />
        </div>)}
      </section>}
      <div className="section-head">
        <h2 className="section-title">我的班级 ({classes.length})</h2>
      </div>

      {classes.length === 0 ? (
        <div className="empty-state">尚未创建班级，点击右上角「新建班级」即可独立建班并生成邀请码。</div>
      ) : (
        <div className="action-list">
          {classes.map((cls) => (
            <div key={cls.id} className="action-row">
              <div className="action-row-main">
                <div className="action-row-title">{cls.name}</div>
                <div className="action-row-meta">
                  <span className="mono">成员 {cls.member_count} 人</span>
                  <span className="mono">邀请码：{cls.invite_code}</span>
                </div>
              </div>
              <div className="action-row-ops">
                <button
                  type="button"
                  className="btn-subtle"
                  onClick={() => onCopyInvite(cls.invite_code)}
                >
                  <Copy size={13} strokeWidth={1.65} />
                  <span>复制邀请码</span>
                </button>
                <button type="button" className="btn-subtle" onClick={() => onResetInvite(cls)}>
                  重置邀请码
                </button>
                <button
                  type="button"
                  className="btn-subtle"
                  onClick={() => onOpenImport(cls.id)}
                >
                  <Users size={13} strokeWidth={1.65} />
                  <span>导入名单</span>
                </button>
                <button
                  type="button"
                  className="btn-subtle"
                  onClick={() => onSelectClass(cls.id)}
                >
                  <span>查看成员</span>
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {activeClass && (
        <>
          <div className="section-head">
            <h2 className="section-title">
              {activeClass.name} · 成员名单 ({members.length})
            </h2>
          </div>
          {members.length === 0 ? (
            <div className="empty-state">该班级暂无成员，可分享邀请码或批量导入学生名单。</div>
          ) : (
            <div className="notion-table-wrap">
              <table className="notion-table">
                <thead>
                  <tr>
                    <th>姓名</th>
                    <th>学号</th>
                    <th>账号</th>
                    <th>院系</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {members.map((m) => (
                    <tr key={m.id}>
                      <td data-label="姓名" className="cell-primary">
                        {m.display_name}
                      </td>
                      <td data-label="学号" className="mono">
                        {m.student_no || '—'}
                      </td>
                      <td data-label="账号" className="mono">
                        {m.username}
                      </td>
                      <td data-label="院系">{m.department || '—'}</td>
                      <td data-label="操作">
                        <button className="btn-subtle" type="button" onClick={() => onRemoveMember(activeClass, m)}>
                          移出成员
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      <div className="section-head">
        <h2 className="section-title">所带学生论文空间 ({workspaces.length})</h2>
      </div>
      {workspaces.length === 0 ? (
        <div className="empty-state">所带学生尚未认领论文任务。</div>
      ) : (
        <div className="notion-table-wrap">
          <table className="notion-table">
            <thead>
              <tr>
                <th>学生</th>
                <th>论文任务</th>
                <th>最新版本</th>
                <th>自动检测（辅助）</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {workspaces.map((ws) => {
                const latest = ws.versions[ws.versions.length - 1];
                return (
                  <tr key={ws.id}>
                    <td data-label="学生" className="cell-primary">
                      {ws.student_name}
                    </td>
                    <td data-label="论文任务">{ws.task_title}</td>
                    <td data-label="最新版本" className="mono">
                      {latest ? `v${latest.version_no} · ${latest.file_name}` : '未上传'}
                    </td>
                    <td data-label="自动检测（辅助）">
                      {!latest ? (
                        <span className="status-inline">未检测</span>
                      ) : latest.verdict === 'pass' ? (
                        <span className="status-inline" data-tone="ok">
                          <span className="status-dot" data-tone="ok" />
                          通过
                        </span>
                      ) : latest.verdict === 'error' || latest.analysis_status === 'failed' ? (
                        <span className="status-inline" data-tone="danger">
                          <span className="status-dot" data-tone="danger" />
                          解析失败
                        </span>
                      ) : (
                        <span className="status-inline" data-tone="warn">
                          <span className="status-dot" data-tone="warn" />
                          {latest.error_count} 错误 / {latest.warning_count} 警告
                        </span>
                      )}
                    </td>
                    <td data-label="操作">
                      <button
                        type="button"
                        className="btn-subtle"
                        onClick={() => onOpenWorkspace(ws.id)}
                      >
                        查阅原文与检测
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

interface SecretaryTasksViewProps {
  tasks: PaperTask[];
  busyTaskId: string | null;
  onPublishTask: (taskId: string) => void;
  onInspectSnapshot: (snapshotId: string) => void;
  onOpenDashboard: (taskId: string) => void;
  onOpenSpecUpgrade: (task: PaperTask) => void;
  onOpenTaskManage: (task: PaperTask) => void;
  onOpenBlindRounds: (task: PaperTask) => void;
}

export function SecretaryTasksView({
  tasks,
  busyTaskId,
  onPublishTask,
  onInspectSnapshot,
  onOpenDashboard,
  onOpenSpecUpgrade,
  onOpenTaskManage,
  onOpenBlindRounds,
}: SecretaryTasksViewProps) {
  return (
    <div className="board-page">
      <header className="doc-header">
        <div className="doc-eyebrow">
          <span>教秘管理台</span>
          <span>·</span>
          <span className="mono">{tasks.length} 项论文任务</span>
        </div>
        <h1 className="doc-title">论文任务与规范快照</h1>
        <p className="page-subtitle">
          创建并发布论文任务，发布时自动固化不可变规范快照；后续编辑基础模板不会影响已发布任务。
        </p>
      </header>

      <AccountSetup />
      <GuidanceQueue />

      {tasks.length === 0 ? (
        <div className="empty-state">尚未创建论文任务，点击右上角「新建论文任务」开始配置。</div>
      ) : (
        <div className="notion-table-wrap">
          <table className="notion-table">
            <thead>
              <tr>
                <th>任务名称</th>
                <th>学位类型</th>
                <th>状态</th>
                <th>提交截止</th>
                <th>规范快照</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {tasks.map((task) => (
                <tr key={task.id}>
                  <td data-label="任务名称" className="cell-primary">
                    {task.title}
                  </td>
                  <td data-label="学位类型">{DEGREE_LABEL[task.degree_level] || task.degree_level}</td>
                  <td data-label="状态">
                    <span
                      className="status-inline"
                      data-tone={task.status === 'published' ? 'ok' : undefined}
                    >
                      <span
                        className="status-dot"
                        data-tone={task.status === 'published' ? 'ok' : 'muted'}
                      />
                      {TASK_STATUS_LABEL[task.status] || task.status}
                    </span>
                  </td>
                  <td data-label="提交截止" className="mono">
                    {fmtDate(task.submit_deadline)}
                  </td>
                  <td data-label="规范快照">
                    {task.active_spec_snapshot_id ? (
                      <button
                        type="button"
                        className="btn-subtle"
                        onClick={() => onInspectSnapshot(task.active_spec_snapshot_id!)}
                      >
                        <Lock size={12} strokeWidth={1.65} />
                        <span className="mono">v{task.active_spec_version}</span>
                      </button>
                    ) : (
                      <span className="status-inline">待发布固化</span>
                    )}
                  </td>
                  <td data-label="操作">
                    <MaterialButton taskId={task.id} role="secretary" />
                    {task.status === 'draft' ? (
                      <button
                        type="button"
                        className="cta-primary"
                        disabled={busyTaskId === task.id}
                        onClick={() => onPublishTask(task.id)}
                      >
                        <Send size={12} strokeWidth={1.65} />
                        <span>{busyTaskId === task.id ? '发布中…' : '发布并冻结快照'}</span>
                      </button>
                    ) : (
                      <>
                        <span className="status-inline" data-tone={task.status === 'published' ? 'ok' : undefined}>
                          <FileCheck2 size={13} strokeWidth={1.65} />
                          {TASK_STATUS_LABEL[task.status] || '已生效'}
                        </span>
                        <button
                          type="button"
                          className="btn-subtle"
                          onClick={() => onOpenDashboard(task.id)}
                        >
                          实时看板
                        </button>
                        {task.status === 'published' && (
                          <button
                            type="button"
                            className="btn-subtle"
                            onClick={() => onOpenSpecUpgrade(task)}
                          >
                            规范升版
                          </button>
                        )}
                        {(task.status === 'published' || task.status === 'closed') && (
                          <button
                            type="button"
                            className="btn-subtle"
                            onClick={() => onOpenBlindRounds(task)}
                          >
                            盲审抽签
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn-subtle"
                          onClick={() => onOpenTaskManage(task)}
                        >
                          延期/归档
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

interface SecretarySpecsViewProps {
  templates: SpecTemplate[];
  selectedDetail: SpecTemplateDetail | null;
  onSelectTemplate: (templateId: string) => void;
  onRuleSaved: (rule: RuleItem) => void;
  onToggleRule: (templateId: string, rule: RuleItem) => void;
}

export function SecretarySpecsView({
  templates,
  selectedDetail,
  onSelectTemplate,
  onRuleSaved,
  onToggleRule,
}: SecretarySpecsViewProps) {
  return (
    <div className="board-page">
      <header className="doc-header">
        <div className="doc-eyebrow">
          <span>教秘管理台</span>
          <span>·</span>
          <span className="mono">{templates.length} 套规范模板</span>
        </div>
        <h1 className="doc-title">论文规范配置库</h1>
        <p className="page-subtitle">
          支持本科、硕士、博士及课程论文通用规范克隆与参数微调；修改模板仅影响新建任务，不污染已冻结快照。
        </p>
      </header>

      <div className="action-list">
        {templates.map((tpl) => (
          <div key={tpl.id} className="action-row">
            <div className="action-row-main">
              <div className="action-row-title">{tpl.name}</div>
              <div className="action-row-meta">
                <span className="mono">{tpl.code}</span>
                <span className="mono">v{tpl.version}</span>
                <span>{DEGREE_LABEL[tpl.degree_level] || tpl.degree_level}</span>
                <span className="mono">{tpl.rule_count} 条规则</span>
              </div>
            </div>
            <div className="action-row-ops">
              <button
                type="button"
                className="btn-subtle"
                onClick={() => onSelectTemplate(tpl.id)}
              >
                <SlidersHorizontal size={13} strokeWidth={1.65} />
                <span>查看与调参</span>
              </button>
            </div>
          </div>
        ))}
      </div>

      {selectedDetail && (
        <>
          <div className="section-head">
            <h2 className="section-title">
              {selectedDetail.name}（<span className="mono">v{selectedDetail.version}</span>）规则清单
            </h2>
          </div>
          <div className="notion-table-wrap">
            <table className="notion-table">
              <thead>
                <tr>
                  <th>规则代码</th>
                  <th>规则名称</th>
                  <th>适用格式</th>
                  <th>级别</th>
                  <th>启用</th>
                </tr>
              </thead>
              <tbody>
                {selectedDetail.rule_items.map((rule) => (
                  <tr key={rule.id}>
                    <td data-label="规则代码" className="mono">
                      {rule.rule_code}
                    </td>
                    <td data-label="规则名称" className="cell-primary">
                      {rule.name}
                    </td>
                    <td data-label="适用格式" className="mono">
                      {rule.applies_to}
                    </td>
                    <td data-label="级别">
                      <span
                        className="status-inline"
                        data-tone={rule.severity === 'error' ? 'danger' : 'warn'}
                      >
                        {rule.severity === 'error' ? '错误' : '警告'}
                      </span>
                    </td>
                    <td data-label="启用">
                      <RuleEditor rule={rule} onSave={onRuleSaved} />
                      <button
                        type="button"
                        className="btn-subtle"
                        onClick={() => onToggleRule(selectedDetail.id, rule)}
                      >
                        {rule.enabled ? '已启用（点此停用）' : '已停用（点此启用）'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}

interface SnapshotInspectBodyProps {
  snapshot: SpecSnapshot | null;
}

export function SnapshotInspectBody({ snapshot }: SnapshotInspectBodyProps) {
  if (!snapshot) return <div>正在加载不可变规范快照…</div>;
  return (
    <>
      <div className="prop-row">
        <span className="prop-key">快照名称</span>
        <span className="prop-val">{snapshot.name}</span>
      </div>
      <div className="prop-row">
        <span className="prop-key">版本与学位</span>
        <span className="prop-val mono">
          v{snapshot.version} · {DEGREE_LABEL[snapshot.degree_level] || snapshot.degree_level}
        </span>
      </div>
      <div className="prop-row">
        <span className="prop-key">不可变校验</span>
        <span className="prop-val mono">{snapshot.sha256.slice(0, 16)}…</span>
      </div>
      <div className="prop-row">
        <span className="prop-key">固化规则数</span>
        <span className="prop-val mono">{snapshot.rule_count} 条只读规则</span>
      </div>
    </>
  );
}

interface CreateTaskFormProps {
  templates: SpecTemplate[];
  classes: ClassGroup[];
  onSubmit: (payload: {
    title: string;
    academic_term: string;
    degree_level: DegreeLevel;
    source_rule_set_id: string;
    target_class_ids: string[];
    submit_deadline: string;
    review_deadline: string;
    description: string;
    submission_policy: SubmissionPolicy;
    rubric_config: RubricDimension[];
  }) => Promise<void>;
  onCancel: () => void;
}

export function CreateTaskForm({ templates, classes, onSubmit, onCancel }: CreateTaskFormProps) {
  const [title, setTitle] = useState('');
  const [term, setTerm] = useState('2026-2027学年春季');
  const [degreeLevel, setDegreeLevel] = useState<DegreeLevel>('bachelor');
  const [templateId, setTemplateId] = useState(templates[0]?.id ?? '');
  const [selectedClasses, setSelectedClasses] = useState<string[]>([]);
  const [deadline, setDeadline] = useState('2027-05-20');
  const [review, setReview] = useState('');
  const [description, setDescription] = useState('');
  const [format, setFormat] = useState('both');
  const [resubmit, setResubmit] = useState(true);
  const [rubric, setRubric] = useState<RubricDimension[]>(() => DEFAULT_RUBRIC_DIMENSIONS.map((d) => ({ ...d })));
  const [rubricError, setRubricError] = useState<string | null>(null);
  const reviewDate = review || (deadline ? new Date(Date.parse(deadline) + 7 * 86400000).toISOString().slice(0, 10) : '');
  const [submitting, setSubmitting] = useState(false);

  const effectiveTemplateId = templateId || templates[0]?.id || '';
  const rubricTotal = Math.round(rubric.reduce((acc, dim) => acc + (Number(dim.weight) || 0), 0) * 100) / 100;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!title.trim() || !effectiveTemplateId) return;
    if (reviewDate <= deadline) return;
    const hasInvalidDim = rubric.some(
      (dim) => !dim.label.trim() || !Number.isFinite(dim.weight) || dim.weight <= 0 || dim.weight > 100,
    );
    if (hasInvalidDim || Math.abs(rubricTotal - 100) > 1e-4) {
      setRubricError(`评分维度权重须均为正数且总和等于 100%（当前为 ${rubricTotal}%）`);
      return;
    }
    setRubricError(null);
    setSubmitting(true);
    try {
      await onSubmit({
        title: title.trim(),
        academic_term: term.trim(),
        degree_level: degreeLevel,
        source_rule_set_id: effectiveTemplateId,
        target_class_ids: selectedClasses,
        description: description.trim(),
        submit_deadline: new Date(`${deadline}T23:59:59`).toISOString(),
        review_deadline: new Date(`${reviewDate}T23:59:59`).toISOString(),
        submission_policy: { mode: 'soft', formats: format === 'both' ? ['docx', 'pdf'] : [format === 'pdf' ? 'pdf' : 'docx'], allow_resubmit: resubmit },
        rubric_config: rubric.map((dim) => ({
          id: dim.id,
          label: dim.label.trim(),
          weight: Number(dim.weight),
        })),
      });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div className="form-field">
        <label htmlFor="task-title">任务名称</label>
        <input
          id="task-title"
          className="form-input"
          placeholder="例如：2027 届本科毕业论文格式自检任务"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          required
        />
      </div>
      <div className="form-field">
        <label htmlFor="task-degree">论文类型</label>
        <select
          id="task-degree"
          className="form-input"
          value={degreeLevel}
          onChange={(e) => setDegreeLevel(e.target.value as DegreeLevel)}
        >
          <option value="bachelor">本科毕业论文</option>
          <option value="master">硕士学位论文</option>
          <option value="doctor">博士学位论文</option>
          <option value="course">课程论文</option>
          <option value="general">通用规范</option>
        </select>
      </div>
      <div className="form-field">
        <label htmlFor="task-tpl">基础规范模板（发布时将冻结为不可变快照）</label>
        <select
          id="task-tpl"
          className="form-input"
          value={effectiveTemplateId}
          onChange={(e) => setTemplateId(e.target.value)}
          required
        >
          {templates.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name} (v{t.version})
            </option>
          ))}
        </select>
      </div>
      <div className="form-field">
        <label htmlFor="task-term">学期</label>
        <input
          id="task-term"
          className="form-input"
          value={term}
          onChange={(e) => setTerm(e.target.value)}
        />
      </div>
      <div className="form-field">
        <label htmlFor="task-deadline">提交截止日期</label>
        <input
          id="task-deadline"
          type="date"
          className="form-input"
          value={deadline}
          onChange={(e) => setDeadline(e.target.value)}
          required
        />
      </div>
      <label className="form-field">评审截止日期（本地时间）
        <input id="review-deadline" type="date" className="form-input" required value={reviewDate} onChange={(e) => setReview(e.target.value)} />
      </label>
      {reviewDate <= deadline && <p role="alert" className="inline-error">评审截止须晚于提交截止</p>}
      <label className="form-field">任务说明与交付要求
        <textarea id="task-description" className="form-input" rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
      </label>
      <label className="form-field">交付格式
        <select className="form-input" value={format} onChange={(e) => setFormat(e.target.value)}>
          <option value="both">DOCX 或 PDF</option><option value="docx">仅 DOCX</option><option value="pdf">仅 PDF</option>
        </select>
      </label>
      <label><input type="checkbox" aria-label="允许自主重交" checked={resubmit} onChange={(e) => setResubmit(e.target.checked)} /> 允许学生在截止前自主重交</label>
      <div className="form-field" role="group" aria-label="自定义终评评分维度与权重" data-rubric-editor="true">
        <div className="rubric-editor-head">
          <span className="form-label">终评评分维度权重（总和须为 100%）</span>
          <div className="rubric-editor-meta">
            <span
              className="status-inline mono"
              data-tone={Math.abs(rubricTotal - 100) <= 1e-4 ? 'ok' : 'danger'}
              aria-live="polite"
            >
              合计 {rubricTotal}%
            </span>
            <button
              type="button"
              className="btn-subtle"
              onClick={() => {
                setRubric(DEFAULT_RUBRIC_DIMENSIONS.map((d) => ({ ...d })));
                setRubricError(null);
              }}
            >
              恢复默认
            </button>
          </div>
        </div>
        <div className="rubric-editor-list">
          {rubric.map((dim, idx) => (
            <div key={dim.id} className="rubric-editor-row">
              <input
                type="text"
                aria-label={`评分维度 ${idx + 1} 名称`}
                className="form-input"
                value={dim.label}
                maxLength={40}
                onChange={(e) => {
                  const val = e.target.value;
                  setRubric((prev) => prev.map((item, i) => (i === idx ? { ...item, label: val } : item)));
                  if (rubricError) setRubricError(null);
                }}
              />
              <input
                type="number"
                aria-label={`${dim.label || `评分维度 ${idx + 1}`} 权重`}
                className="form-input mono rubric-weight-input"
                min={1}
                max={100}
                step="1"
                value={dim.weight}
                aria-invalid={rubricError ? 'true' : undefined}
                onChange={(e) => {
                  const num = Number(e.target.value);
                  setRubric((prev) =>
                    prev.map((item, i) => (i === idx ? { ...item, weight: Number.isFinite(num) ? num : 0 } : item)),
                  );
                  if (rubricError) setRubricError(null);
                }}
              />
            </div>
          ))}
        </div>
        {rubricError && (
          <p role="alert" className="inline-error">
            {rubricError}
          </p>
        )}
      </div>
      <p className="cell-sub">提交时确认未解决问题，自动检测不阻止交付。保存后可在任务资料中上传模板。</p>
      {classes.length > 0 && (
        <div className="form-field">
          <label>适用班级（不勾选表示面向全部学生公开）</label>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {classes.map((cls) => (
              <label key={cls.id} style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 400 }}>
                <input
                  type="checkbox"
                  checked={selectedClasses.includes(cls.id)}
                  onChange={(e) =>
                    setSelectedClasses((prev) =>
                      e.target.checked ? [...prev, cls.id] : prev.filter((id) => id !== cls.id)
                    )
                  }
                />
                <span>
                  {cls.name}（{cls.mentor_name}）
                </span>
              </label>
            ))}
          </div>
        </div>
      )}
      <div className="dialog-actions">
        <button type="button" className="btn-subtle" onClick={onCancel}>
          取消
        </button>
        <button type="submit" className="cta-primary" disabled={submitting || reviewDate <= deadline}>
          <Plus size={13} strokeWidth={1.65} />
          <span>{submitting ? '创建中…' : '创建任务草稿'}</span>
        </button>
      </div>
    </form>
  );
}
