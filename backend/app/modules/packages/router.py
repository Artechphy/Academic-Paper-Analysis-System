"""Packages a person downloads for the agent on their own computer. Downloading never writes anything."""
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from typing import NamedTuple
from urllib.parse import quote
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import select

from app.config import settings
from app.db.models import (
    FinalReview, FormalSubmission, IssueEvent, Paper, PaperTask, PaperVersion, SpecSnapshot, TaskMaterial,
)
from app.modules.auth.router import Actor, Database, require_role
from app.modules.issues.router import _threads
from app.modules.packages.opinions import (
    NOTICE, RESOLUTIONS, Version, build_entries, comment_text, one_line, opinions_markdown, yes_no,
)
from app.modules.reviews.blind_router import _get_assignment_for_reviewer, _resolve_redacted_pdf
from app.modules.reviews.router import _rubric, _spec_changes, visible_reviews
from app.modules.tasks.materials import _visible
from app.modules.workspaces.annotated_export import prepare_annotated_export
from app.modules.workspaces.router import (
    _document_store, _version_for_actor, _version_query, _workspace, annotated_export_args,
)
from app.parsers.docx_comments import WordComment, add_comments

router = APIRouter(tags=["下载包"])
GUIDES = Path(__file__).parent / "guides"
REVIEW_ROLE = "导师"


class Stored(NamedTuple):
    """A stored file to copy into the package once the database is released."""
    name: str
    path: Path
    sha256: str


class Package:
    """Collects the files of one package, and why any optional file is absent."""

    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.absent: list[tuple[str, str]] = []

    def add(self, name: str, content: bytes | str):
        self.files[name] = content.encode("utf-8") if isinstance(content, str) else content

    def add_json(self, name: str, content):
        self.add(name, json.dumps(content, ensure_ascii=False, indent=2, default=str) + "\n")

    def add_optional(self, name: str, content: str | None, reason: str):
        if content:
            self.add(name, content)
        else:
            self.absent.append((name, reason))

    def add_guide(self, guide: str):
        text = (GUIDES / f"{guide}.md").read_text(encoding="utf-8")
        text = f"> {NOTICE}\n\n{text.rstrip()}\n"
        if self.absent:
            text += "\n## 这个包里没有的文件\n\n" + "".join(f"- {name}：{reason}\n" for name, reason in self.absent)
        self.add("指引.md", text)

    def response(self, file_name: str) -> Response:
        output, now = BytesIO(), datetime.now().timetuple()[:6]
        with ZipFile(output, "w", ZIP_DEFLATED) as archive:
            for name, content in self.files.items():
                info = ZipInfo(name, now)
                info.compress_type = ZIP_DEFLATED
                archive.writestr(info, content)
        return Response(output.getvalue(), media_type="application/zip", headers={
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(file_name, safe='')}",
        })


def _begin_snapshot(db):
    """Read everything from one moment. Signing in already started a transaction, so begin a new one."""
    db.rollback()
    if db.get_bind().dialect.name == "postgresql":
        db.connection(execution_options={"isolation_level": "REPEATABLE READ", "postgresql_readonly": True})


def _safe(name: str) -> str:
    """Characters that Windows does not allow in file names would stop the package from being unpacked there."""
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name)


def _read(stored: Stored) -> bytes:
    try:
        data = stored.path.read_bytes()
    except OSError as exc:
        raise HTTPException(503, f"「{stored.name}」暂时读不到，下载包没有生成，请稍后重试") from exc
    if sha256(data).hexdigest() != stored.sha256:
        raise HTTPException(503, f"「{stored.name}」校验失败，下载包没有生成，请联系教秘处理")
    return data


def _load_version(store, version: PaperVersion, paper: Paper) -> Version:
    parsed = version.analysis_status == "completed"
    rows, boxes = [], {}
    if parsed and paper.ir_doc_id:
        rows = store.load_paragraphs_preview(paper.ir_doc_id)
        boxes = (store.get_render_summary(version.render_doc_id) or {}).get("preview_paragraph_boxes") or {}
    elif parsed:
        rows = (paper.parsed_ir or {}).get("paragraphs", [])
    # Word files have no pages of their own. Theirs come from the preview, or stay empty without one.
    is_pdf = paper.file_ext == "pdf"
    paragraphs = {row["index"]: {
        "text": row.get("text") or "",
        "page": row.get("page_no") if is_pdf else (boxes.get(str(row["index"])) or {}).get("page_no"),
    } for row in rows}
    return Version(str(version.id), version.version_no, _safe(paper.file_name), paper.file_ext, paper.sha256,
                   paper.storage_path, parsed, version.ai_assisted, paragraphs)


def _load_entries(db, request, workspace, target_id, rubric):
    """Every opinion, plus the reviews of a delivery that was returned, placed in the version being downloaded."""
    threads = _threads(db, workspace.id)[::-1]
    raised_by = dict(db.execute(select(IssueEvent.issue_id, IssueEvent.actor_id).distinct(IssueEvent.issue_id).where(
        IssueEvent.issue_id.in_([thread["id"] for thread in threads])).order_by(IssueEvent.issue_id, IssueEvent.id)).all())
    returned = db.scalar(select(FormalSubmission).where(FormalSubmission.workspace_id == workspace.id)
                         .order_by(FormalSubmission.sequence.desc()).limit(1)
                         ) if workspace.status == "revision_requested" else None
    reviews = []
    if returned is not None:
        reviewers = dict(db.execute(select(FinalReview.id, FinalReview.reviewer_id)
                                    .where(FinalReview.submission_id == returned.id)).all())
        for review in visible_reviews(db, workspace.id, as_student=True):
            if review["submission_id"] == returned.id:
                role = review["reviewer_name"] if review["reviewer_id"] is None else REVIEW_ROLE
                reviews.append((review | {"reviewer_role": role}, str(returned.version_id), reviewers[review["id"]]))
    wanted = {str(target_id)} | {version_id for _, version_id, _ in reviews} | {
        str(thread["anchor"].get("version_id") or thread["events"][0]["version_id"]) for thread in threads}
    rows = db.execute(_version_query().where(
        PaperVersion.workspace_id == workspace.id, PaperVersion.id.in_([UUID(item) for item in wanted]))).all()
    if any(paper.ir_doc_id for _, paper in rows):
        with _document_store(request) as store:
            versions = {str(version.id): _load_version(store, version, paper) for version, paper in rows}
    else:
        versions = {str(version.id): _load_version(None, version, paper) for version, paper in rows}
    target = versions[str(target_id)]
    return build_entries(threads, raised_by, reviews, versions, target, rubric), threads, target


def _require_parsed(version: PaperVersion):
    if version.analysis_status not in {"completed", "failed"}:
        raise HTTPException(409, "这一版还在解析，请稍后再下载")


def _add_opinions(package: Package, entries, version: Version):
    items = [entry.item for entry in entries]
    package.add("意见.md", opinions_markdown(items, version.version_no))
    package.add_json("意见.json", items)


def _spec_markdown(spec: SpecSnapshot, changes) -> str | None:
    summaries = (changes or {}).get("summaries") or []
    checklist = spec.manual_checklist or []
    if not summaries and not checklist:
        return None
    out = ["# 规范", "", f"- 名称：{spec.name}", f"- 版本：{spec.version}"]
    if summaries:
        out += ["", "## 上传这一版之后的变更", ""] + [f"- {one_line(item)}" for item in summaries]
    if checklist:
        out += ["", "## 提交前清单", ""] + [f"- [ ] {one_line(item)}" for item in checklist]
    return "\n".join(out) + "\n"


def _constraints_markdown(spec: SpecSnapshot) -> str | None:
    if not spec.agent_constraints.strip():
        return None
    return f"# 约束说明\n\n教秘填写，写给改稿的 Agent。\n\n{spec.agent_constraints.strip()}\n"


NO_CONSTRAINTS = "当前规范没有写给 Agent 的约束说明"


def _rubric_markdown(rubric) -> str:
    rows = "".join(f"| {one_line(item['label'])} | {item['weight']}% |\n" for item in rubric)
    return f"# 评审标准\n\n每个维度按百分制打分，再按权重合计。\n\n| 维度 | 权重 |\n|---|---|\n{rows}"


def _version_info(version: Version) -> dict:
    return {"版本号": version.version_no, "文件名": version.file_name, "sha256": version.sha256,
            "AI 辅助": yes_no(version.ai_assisted)}


def _task_files(db, actor, task) -> tuple[list[Stored], str | None, list[str]]:
    """Templates and topic advice the student can see on the task page. A newer template replaces its namesake."""
    query, _ = _visible(db, actor, task)
    files, advice, replaced, folder = [], [], [], settings.storage_dir / "task-materials"
    names = set()
    for item, _, _ in db.execute(query.order_by(TaskMaterial.created_at.desc(), TaskMaterial.id)):
        if item.kind == "template":
            name = f"模板/{_safe(item.file_name)}"
            if name in names:
                replaced.append(name)
                continue
            names.add(name)
            files.append(Stored(name, folder / item.sha256, item.sha256))
        else:
            advice.append(item.body)
            if item.sha256:
                name = f"模板/选题建议-{len(advice)}{Path(item.file_name).suffix}"
                files.append(Stored(name, folder / item.sha256, item.sha256))
                advice[-1] += f"\n\n附图：{Path(name).name}"
    text = "# 导师选题建议\n\n" + "\n\n".join(f"## 建议 {i}\n\n{body}" for i, body in enumerate(advice, 1)) + "\n"
    return files, text if advice else None, replaced


def _word_copy(raw: bytes, entries) -> bytes | None:
    comments = [WordComment(entry.place.paragraph_index, f"{entry.item['提出者角色']} {entry.item['编号']}",
                            entry.item["提出者角色"][0], comment_text(entry.item), entry.excerpt)
                for entry in entries if entry.place.paragraph_index is not None]
    return add_comments(raw, comments) if comments else None


def _annotated_pdf(args) -> bytes:
    wanted = {key: args[key] for key in ("version_id", "version_no", "file_name", "file_ext", "paper_sha256",
                                         "storage_path", "workspace_issues", "page_mode")}
    try:
        *_, cached = prepare_annotated_export(**wanted)
    except (ValueError, OSError) as exc:
        raise HTTPException(503, "论文原件读不到或校验失败，下载包没有生成") from exc
    if cached is None:
        raise HTTPException(409, "这一版的批注版还没有生成。请先导出「完整全文」的批注版 PDF，完成后再下载")
    return cached


@router.get("/workspaces/{workspace_id}/package")
def student_package(workspace_id: UUID, request: Request, actor: Actor, db: Database,
                    version_id: UUID | None = None):
    require_role(actor, "student")
    _begin_snapshot(db)
    workspace = _workspace(db, workspace_id, actor)
    version_id = version_id or workspace.latest_valid_version_id or db.scalar(
        select(PaperVersion.id).where(PaperVersion.workspace_id == workspace.id, PaperVersion.is_void.is_(False))
        .order_by(PaperVersion.version_no.desc()).limit(1))
    if version_id is None:
        raise HTTPException(404, "还没有上传论文")
    row, paper = _version_for_actor(workspace_id, version_id, actor, db)
    _require_parsed(row)
    task = db.get(PaperTask, workspace.task_id)
    spec = db.get(SpecSnapshot, task.active_spec_snapshot_id)
    entries, threads, version = _load_entries(db, request, workspace, version_id, _rubric(task))
    changes = _spec_changes(db, task, db.get(SpecSnapshot, row.spec_snapshot_id), spec)
    files, advice, replaced = _task_files(db, actor, task)
    pdf_args = annotated_export_args(db, row, paper, page_mode="full", store=None) if (
        version.file_ext == "pdf" and version.parsed and threads) else None
    db.close()

    package = Package()
    original = _read(Stored(version.file_name, Path(version.storage_path), version.sha256))
    package.add(f"原件/{version.file_name}", original)
    if not version.parsed:
        annotated, reason = None, "这一版没有解析成功，意见只列在清单里"
    elif version.file_ext == "docx":
        annotated, reason = _word_copy(original, entries), "没有能对应到段落的意见，全部意见见清单"
    else:
        annotated, reason = _annotated_pdf(pdf_args) if pdf_args else None, "还没有意见"
    package.add_optional(f"批注版/{version.file_name}", annotated, reason)
    _add_opinions(package, entries, version)
    package.add_optional("规范.md", _spec_markdown(spec, changes), "规范没有提交前清单，上传这一版之后也没有变更")
    package.add_optional("约束.md", _constraints_markdown(spec), NO_CONSTRAINTS)
    for stored in files:
        package.add(stored.name, _read(stored))
    if advice:
        package.add("模板/选题建议.md", advice)
    if not files and not advice:
        package.absent.append(("模板/", "任务没有提供模板或选题建议"))
    package.absent += [(name, "有同名的旧文件，只放了最新的一份") for name in dict.fromkeys(replaced)]
    package.add_json("版本.json", _version_info(version) | {
        "规范名称": spec.name, "规范版本": spec.version,
        "意见针对的版本": {entry.item["编号"]: entry.item["论文版本"] for entry in entries}})
    package.add_guide("student")
    return package.response(f"{Path(version.file_name).stem}_v{version.version_no}_改稿包.zip")


def _responses_markdown(threads, version: Version) -> str | None:
    answers = [(thread, event) for thread in threads for event in thread["events"]
               if event["action"] == "respond" and str(event["version_id"]) == version.id]
    if not answers:
        return None
    out = [f"> {NOTICE}", "", "# 处理说明", "", f"学生对 v{version.version_no} 的声明，AI 辅助：{yes_no(version.ai_assisted)}。"]
    for thread, event in answers:
        out += ["", f"## {one_line(thread['title'])}", "", f"- 编号：`M-{thread['id']}`",
                f"- 结果：{RESOLUTIONS[event['resolution']]}", "", event["message"]]
    return "\n".join(out) + "\n"


@router.get("/workspaces/{workspace_id}/review-package")
def review_package(workspace_id: UUID, request: Request, actor: Actor, db: Database, version_id: UUID = Query()):
    require_role(actor, "mentor")
    _begin_snapshot(db)
    workspace = _workspace(db, workspace_id, actor)
    row, _ = _version_for_actor(workspace_id, version_id, actor, db)
    _require_parsed(row)
    task = db.get(PaperTask, workspace.task_id)
    spec, rubric = db.get(SpecSnapshot, task.active_spec_snapshot_id), _rubric(task)
    entries, threads, version = _load_entries(db, request, workspace, version_id, rubric)
    previous = db.execute(_version_query().where(
        PaperVersion.workspace_id == workspace.id, PaperVersion.is_void.is_(False),
        PaperVersion.version_no < version.version_no).order_by(PaperVersion.version_no.desc()).limit(1)).one_or_none()
    before = Version(str(previous[0].id), previous[0].version_no, _safe(previous[1].file_name), previous[1].file_ext,
                     previous[1].sha256, previous[1].storage_path, False, previous[0].ai_assisted, {}
                     ) if previous else None
    db.close()

    package = Package()
    info = {"待审版本": _version_info(version)}
    package.add(f"待审版本/{version.file_name}",
                _read(Stored(version.file_name, Path(version.storage_path), version.sha256)))
    if before:
        info["上一版"] = _version_info(before)
        package.add(f"上一版/{before.file_name}",
                    _read(Stored(before.file_name, Path(before.storage_path), before.sha256)))
    else:
        package.absent.append(("上一版/", "这是第一版"))
    package.add_optional("处理说明.md", _responses_markdown(threads, version), "上传这一版时没有需要回应的意见")
    _add_opinions(package, entries, version)
    package.add_optional("约束.md", _constraints_markdown(spec), NO_CONSTRAINTS)
    package.add("评审标准.md", _rubric_markdown(rubric))
    package.add("导入格式.md", (GUIDES / "import_format.md").read_text(encoding="utf-8")
                .replace("{version_no}", str(version.version_no)).replace("{sha256}", version.sha256))
    package.add_json("版本.json", info)
    package.add_guide("mentor")
    return package.response(f"{Path(version.file_name).stem}_v{version.version_no}_审稿包.zip")


@router.get("/blind-reviews/{assignment_id}/package")
def blind_review_package(assignment_id: UUID, actor: Actor, db: Database):
    """Only what the reviewer may know: no names, original file name, opinions, answers or other versions."""
    _begin_snapshot(db)
    assignment, _, task, submission = _get_assignment_for_reviewer(db, assignment_id, actor)
    code = "".join(ch for ch in assignment.blind_code if ch.isalnum() or ch in "-_") or "blind"
    rubric, constraints = _rubric(task), _constraints_markdown(db.get(SpecSnapshot, submission.spec_snapshot_id))
    db.close()  # Converting a Word file can take a while.
    redacted, _ = _resolve_redacted_pdf(submission)

    package = Package()
    package.add(f"脱敏原件/{code}.pdf", redacted.read_bytes())
    package.add("评审标准.md", _rubric_markdown(rubric))
    package.add_optional("约束.md", constraints, NO_CONSTRAINTS)
    package.add_guide("reviewer")
    return package.response(f"{code}_审稿包.zip")
