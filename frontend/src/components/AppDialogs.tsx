import { useState, type FormEvent } from 'react';
import { Upload } from 'lucide-react';
import { ApiError, apiV2 } from '../api/v2';
import { BlindRoundsDialog } from './BlindRoundsDialog';
import { DocxAssistantDialog } from './DocxAssistantDialog';
import { ModalDialog } from './ModalDialog';
import { CreateTaskForm, SnapshotInspectBody } from './RoleViews';
import { SpecDiffDialog, SpecUpgradeDialog } from './SpecUpgradeDialog';
import { FormalSubmitDialog } from './SubmissionPanel';
import { TaskManageDialog } from './TaskLifecycleDialogs';
import type {
  Account,
  ClassGroup,
  DegreeLevel,
  PaperTask,
  SpecSnapshot,
  SpecTemplate,
  SpecTemplateDetail,
  VersionDetail,
  WorkspaceSummary,
} from '../types/v2';

interface AppDialogsProps {
  user: Account;
  classes: ClassGroup[];
  templates: SpecTemplate[];
  activeWorkspace: WorkspaceSummary | null;
  selectedVersionId: string | null;
  versionDetail: VersionDetail | null;
  uploading: boolean;

  joinOpen: boolean;
  onCloseJoin: () => void;
  createClassOpen: boolean;
  onCloseCreateClass: () => void;
  importClassId: string | null;
  onCloseImport: () => void;
  createTaskOpen: boolean;
  onCloseCreateTask: () => void;
  cloneSpecOpen: boolean;
  onCloseCloneSpec: () => void;
  inspectSnapshot: SpecSnapshot | null;
  snapshotOpen: boolean;
  onCloseSnapshot: () => void;
  uploadOpen: boolean;
  onCloseUpload: () => void;
  submitOpen: boolean;
  onCloseSubmit: () => void;
  specDiffOpen: boolean;
  onCloseSpecDiff: () => void;
  docxAssistantOpen: boolean;
  onCloseDocxAssistant: () => void;
  upgradeTask: PaperTask | null;
  onCloseUpgradeTask: () => void;
  manageTask: PaperTask | null;
  onCloseManageTask: () => void;
  onTaskUpdated: (updated: PaperTask) => void;
  blindRoundsTask: PaperTask | null;
  blindRoundsMode: 'double_blind' | 'single_blind' | 'arbitration' | 'mentor_default';
  blindRoundsTargets: string[];
  onCloseBlindRounds: () => void;
  onDashboardRefresh: () => void;

  onLoadRoleData: (account: Account) => Promise<void>;
  onRefreshTodos: () => void;
  onNotify: (msg: string) => void;
  onClassCreated: (classId: string) => void;
  onMembersImported: (classId: string) => Promise<void>;
  onTaskCreated: (created: PaperTask) => void;
  onTemplateCloned: (created: SpecTemplateDetail) => void;
  onUploadFileSubmit: (file: File, note: string) => Promise<void>;
  onWorkspaceRefreshed: (updated: WorkspaceSummary) => void;
  onLoadWorkspaceDelivery: (workspaceId: string) => void;
  onRejudgeNow: () => Promise<void>;
  onImportedVersion: (versionId: string, versionNo: number) => Promise<void>;
}

export function AppDialogs({
  user,
  classes,
  templates,
  activeWorkspace,
  selectedVersionId,
  versionDetail,
  uploading,
  joinOpen,
  onCloseJoin,
  createClassOpen,
  onCloseCreateClass,
  importClassId,
  onCloseImport,
  createTaskOpen,
  onCloseCreateTask,
  cloneSpecOpen,
  onCloseCloneSpec,
  inspectSnapshot,
  snapshotOpen,
  onCloseSnapshot,
  uploadOpen,
  onCloseUpload,
  submitOpen,
  onCloseSubmit,
  specDiffOpen,
  onCloseSpecDiff,
  docxAssistantOpen,
  onCloseDocxAssistant,
  upgradeTask,
  onCloseUpgradeTask,
  manageTask,
  onCloseManageTask,
  onTaskUpdated,
  blindRoundsTask,
  blindRoundsMode,
  blindRoundsTargets,
  onCloseBlindRounds,
  onDashboardRefresh,
  onLoadRoleData,
  onRefreshTodos,
  onNotify,
  onClassCreated,
  onMembersImported,
  onTaskCreated,
  onTemplateCloned,
  onUploadFileSubmit,
  onWorkspaceRefreshed,
  onLoadWorkspaceDelivery,
  onRejudgeNow,
  onImportedVersion,
}: AppDialogsProps) {
  const [inviteCode, setInviteCode] = useState('');
  const [newClassName, setNewClassName] = useState('');
  const [importText, setImportText] = useState('');
  const [cloneSourceId, setCloneSourceId] = useState(templates[0]?.id ?? '');
  const [cloneCode, setCloneCode] = useState('');
  const [cloneName, setCloneName] = useState('');
  const [cloneDegree, setCloneDegree] = useState<DegreeLevel>('bachelor');
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadNote, setUploadNote] = useState('');

  async function handleJoinClass(e: FormEvent) {
    e.preventDefault();
    if (!inviteCode.trim()) return;
    try {
      await apiV2.joinClass(inviteCode.trim());
      onCloseJoin();
      setInviteCode('');
      await onLoadRoleData(user);
      onNotify('已加入指导班级');
    } catch (err) {
      onNotify(err instanceof ApiError ? err.message : '加入班级失败');
    }
  }

  async function handleCreateClass(e: FormEvent) {
    e.preventDefault();
    if (!newClassName.trim()) return;
    try {
      const created = await apiV2.createClass(newClassName.trim());
      onCloseCreateClass();
      setNewClassName('');
      await onLoadRoleData(user);
      onClassCreated(created.id);
      onNotify(`已创建班级「${created.name}」`);
    } catch (err) {
      onNotify(err instanceof ApiError ? err.message : '创建班级失败');
    }
  }

  async function handleImportMembers(e: FormEvent) {
    e.preventDefault();
    if (!importClassId || !importText.trim()) return;
    const rows = importText
      .trim()
      .split(/\r?\n/)
      .map((line) => line.split(',').map((s) => s.trim()))
      .filter((parts) => parts.length >= 3 && parts[0] !== 'student_no')
      .map(([student_no, username, display_name]) => ({ student_no, username, display_name }));
    if (rows.length === 0) {
      onNotify('请按「学号,账号,姓名」格式每行输入一位学生');
      return;
    }
    try {
      const res = await apiV2.importClassMembers(importClassId, rows);
      const cid = importClassId;
      onCloseImport();
      setImportText('');
      await onLoadRoleData(user);
      await onMembersImported(cid);
      onNotify(`导入完成：新增 ${res.added_count} 人，跳过 ${res.skipped_count} 人`);
    } catch (err) {
      onNotify(err instanceof ApiError ? err.message : '名单导入失败');
    }
  }

  async function handleCloneTemplate(e: FormEvent) {
    e.preventDefault();
    const srcId = cloneSourceId || templates[0]?.id;
    if (!cloneCode.trim() || !cloneName.trim() || !srcId) return;
    try {
      const created = await apiV2.cloneSpecTemplate({
        code: cloneCode.trim(),
        version: '1.0.0',
        name: cloneName.trim(),
        degree_level: cloneDegree,
        source_rule_set_id: srcId,
      });
      onCloseCloneSpec();
      setCloneCode('');
      setCloneName('');
      await onLoadRoleData(user);
      onTemplateCloned(created);
      onNotify(`已创建规范模板「${created.name}」`);
    } catch (err) {
      onNotify(err instanceof ApiError ? err.message : '创建模板失败');
    }
  }

  async function handleUploadSubmit(e: FormEvent) {
    e.preventDefault();
    if (!uploadFile) return;
    await onUploadFileSubmit(uploadFile, uploadNote);
    setUploadFile(null);
    setUploadNote('');
  }

  return (
    <>
      <ModalDialog open={joinOpen} title="凭邀请码加入班级" onClose={onCloseJoin}>
        <form onSubmit={handleJoinClass} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="form-field">
            <label htmlFor="invite-code-input">班级邀请码</label>
            <input
              id="invite-code-input"
              className="form-input mono"
              placeholder="输入导师提供的班级邀请码"
              value={inviteCode}
              onChange={(e) => setInviteCode(e.target.value)}
              required
            />
          </div>
          <div className="dialog-actions">
            <button type="button" className="btn-subtle" onClick={onCloseJoin}>取消</button>
            <button type="submit" className="cta-primary">加入班级</button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog open={createClassOpen} title="新建指导班级" onClose={onCloseCreateClass}>
        <form onSubmit={handleCreateClass} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="form-field">
            <label htmlFor="class-name-input">班级名称</label>
            <input
              id="class-name-input"
              className="form-input"
              placeholder="例如：2027 届软件工程毕业论文指导组"
              value={newClassName}
              onChange={(e) => setNewClassName(e.target.value)}
              required
            />
          </div>
          <div className="dialog-actions">
            <button type="button" className="btn-subtle" onClick={onCloseCreateClass}>取消</button>
            <button type="submit" className="cta-primary">创建并生成邀请码</button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog open={importClassId !== null} title="批量导入学生名单" onClose={onCloseImport}>
        <form onSubmit={handleImportMembers} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="form-field">
            <label htmlFor="import-csv-input">每行一位学生（学号,账号,姓名）</label>
            <textarea
              id="import-csv-input"
              className="form-input mono"
              rows={5}
              placeholder={'20220103,stu_wang,王磊\n20220104,stu_zhao,赵敏'}
              value={importText}
              onChange={(e) => setImportText(e.target.value)}
              required
            />
          </div>
          <div className="dialog-actions">
            <button type="button" className="btn-subtle" onClick={onCloseImport}>取消</button>
            <button type="submit" className="cta-primary">确认导入</button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog open={createTaskOpen} title="新建论文任务" onClose={onCloseCreateTask}>
        <CreateTaskForm
          templates={templates}
          classes={classes}
          onCancel={onCloseCreateTask}
          onSubmit={async (payload) => {
            try {
              const created = await apiV2.createTask(payload);
              onCloseCreateTask();
              onTaskCreated(created);
              onRefreshTodos();
              onNotify(`已创建任务草稿「${created.title}」`);
            } catch (err) {
              onNotify(err instanceof ApiError ? err.message : '创建任务失败');
            }
          }}
        />
      </ModalDialog>

      <ModalDialog open={cloneSpecOpen} title="克隆创建新规范模板" onClose={onCloseCloneSpec}>
        <form onSubmit={handleCloneTemplate} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="form-field">
            <label htmlFor="clone-source">基于已有模板克隆</label>
            <select
              id="clone-source"
              className="form-input"
              value={cloneSourceId || templates[0]?.id || ''}
              onChange={(e) => setCloneSourceId(e.target.value)}
              required
            >
              {templates.map((t) => (
                <option key={t.id} value={t.id}>{t.name} (v{t.version})</option>
              ))}
            </select>
          </div>
          <div className="form-field">
            <label htmlFor="clone-code">模板编号</label>
            <input
              id="clone-code"
              className="form-input mono"
              placeholder="例如：cs-bachelor-2027"
              value={cloneCode}
              onChange={(e) => setCloneCode(e.target.value)}
              required
            />
          </div>
          <div className="form-field">
            <label htmlFor="clone-name">模板名称</label>
            <input
              id="clone-name"
              className="form-input"
              placeholder="例如：计算机学院 2027 本科论文规范"
              value={cloneName}
              onChange={(e) => setCloneName(e.target.value)}
              required
            />
          </div>
          <div className="form-field">
            <label htmlFor="clone-degree">适用论文类型</label>
            <select
              id="clone-degree"
              className="form-input"
              value={cloneDegree}
              onChange={(e) => setCloneDegree(e.target.value as DegreeLevel)}
            >
              <option value="bachelor">本科毕业论文</option>
              <option value="master">硕士学位论文</option>
              <option value="doctor">博士学位论文</option>
              <option value="course">课程论文</option>
              <option value="general">通用规范</option>
            </select>
          </div>
          <div className="dialog-actions">
            <button type="button" className="btn-subtle" onClick={onCloseCloneSpec}>取消</button>
            <button type="submit" className="cta-primary">创建模板</button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog open={snapshotOpen} title="已冻结规范快照（只读）" onClose={onCloseSnapshot}>
        <SnapshotInspectBody snapshot={inspectSnapshot} />
        <div className="dialog-actions">
          <button type="button" className="btn-subtle" onClick={onCloseSnapshot}>关闭</button>
        </div>
      </ModalDialog>

      <ModalDialog open={uploadOpen} title="上传新论文版本" onClose={onCloseUpload}>
        <form onSubmit={handleUploadSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="info-banner" role="note">
            <span>草稿迭代推荐上传 .docx（格式检测最准，系统自动生成原版排版预览），终稿/盲审按任务要求交 .pdf。</span>
          </div>
          <div className="form-field">
            <label htmlFor="paper-file-input">选择论文原件（.docx 或 .pdf）</label>
            <input
              id="paper-file-input"
              type="file"
              accept=".docx,.pdf"
              className="form-input"
              onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
              required
            />
          </div>
          <div className="form-field">
            <label htmlFor="paper-note-input">版本说明（可选）</label>
            <input
              id="paper-note-input"
              className="form-input"
              placeholder="例如：修订第三章图题与参考文献编号"
              value={uploadNote}
              onChange={(e) => setUploadNote(e.target.value)}
            />
          </div>
          <div className="dialog-actions">
            <button type="button" className="btn-subtle" onClick={onCloseUpload}>取消</button>
            <button type="submit" className="cta-primary" disabled={uploading || !uploadFile}>
              <Upload size={13} strokeWidth={1.65} />
              <span>{uploading ? '上传中…' : '上传并自动检测'}</span>
            </button>
          </div>
        </form>
      </ModalDialog>

      <BlindRoundsDialog
        task={blindRoundsTask}
        initialMode={blindRoundsMode}
        initialTargetSubmissionIds={blindRoundsTargets}
        onChanged={onDashboardRefresh}
        onClose={onCloseBlindRounds}
        onNotify={onNotify}
      />

      {activeWorkspace && (
        <FormalSubmitDialog
          open={submitOpen}
          workspaceId={activeWorkspace.id}
          versionId={selectedVersionId}
          onClose={onCloseSubmit}
          onNotify={onNotify}
          onSubmitted={async (created) => {
            onNotify(`已完成第 #${created.sequence} 次正式交付，已进入导师终评队列`);
            onLoadWorkspaceDelivery(activeWorkspace.id);
            onRefreshTodos();
            try {
              const updated = await apiV2.getWorkspace(activeWorkspace.id);
              onWorkspaceRefreshed(updated);
            } catch {
              // ignore
            }
          }}
        />
      )}

      {activeWorkspace && (
        <SpecDiffDialog
          open={specDiffOpen}
          taskId={activeWorkspace.task_id}
          onClose={onCloseSpecDiff}
          canRejudge={
            user.role === 'student' &&
            Boolean(versionDetail) &&
            versionDetail?.id === activeWorkspace.latest_valid_version_id &&
            (activeWorkspace.status === 'in_progress' || activeWorkspace.status === 'revision_requested') &&
            Boolean(activeWorkspace.active_spec_snapshot_id) &&
            activeWorkspace.active_spec_snapshot_id !== versionDetail?.spec_snapshot_id
          }
          rejudging={uploading}
          onRejudgeNow={onRejudgeNow}
        />
      )}

      {activeWorkspace && user.role === 'student' && (
        <DocxAssistantDialog
          open={docxAssistantOpen}
          workspaceId={activeWorkspace.id}
          versionId={selectedVersionId}
          versionNo={versionDetail?.version_no ?? null}
          onClose={onCloseDocxAssistant}
          onNotify={onNotify}
          onImportedVersion={(accepted) => onImportedVersion(accepted.version_id, accepted.version_no)}
        />
      )}

      {user.role === 'secretary' && (
        <>
          <SpecUpgradeDialog
            open={upgradeTask !== null}
            task={upgradeTask}
            onClose={onCloseUpgradeTask}
            onUpgraded={() => { void onLoadRoleData(user); }}
            onNotify={onNotify}
          />
          <TaskManageDialog
            open={manageTask !== null}
            task={manageTask}
            onClose={onCloseManageTask}
            onUpdated={(updated) => {
              onTaskUpdated(updated);
              onRefreshTodos();
            }}
            onNotify={onNotify}
          />
        </>
      )}
    </>
  );
}
