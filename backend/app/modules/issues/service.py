"""Issue writes are serialized by the owning workspace lock. Only people create or change opinions."""
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from app.db.models import Issue, IssueEvent, User
from app.modules.workspaces.events import emit_workspace_event


def _issue_id(code: str) -> UUID:
    if not code.startswith("M-"):
        raise ValueError("意见编号须以 M- 开头")
    try:
        return UUID(code[2:])
    except ValueError as exc:
        raise ValueError("意见编号不完整") from exc


def _text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("内容含非法空字符")
    return value


def returned_title(sequence: int) -> str:
    """Title of the opinion raised by returning a delivery. Packages use it to pair the two."""
    return f"终评退回修改（第 {sequence} 次交付）"


IssueCode = Annotated[str, AfterValidator(_issue_id)]


class VersionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    issue_id: IssueCode
    resolution: Literal["changed", "not_changed"]
    message: Annotated[str, Field(min_length=1, max_length=2000), AfterValidator(_text)]


def parse_responses(responses: str | None, expected_issue_ids: str | None):
    """Read what a student says about each opinion, and which opinions their page was showing at the time."""
    try:
        answers = TypeAdapter(list[VersionResponse]).validate_json(responses or "[]")
    except ValidationError as exc:
        error = exc.errors()[0]
        where = f"第 {error['loc'][0] + 1} 条" if error["loc"] and isinstance(error["loc"][0], int) else ""
        raise HTTPException(422, f"处理说明{where}格式不正确，每条须写明意见编号、已改或未改，以及 1 到 2000 字的说明") from exc
    if expected_issue_ids is None:
        return answers, None
    try:
        return answers, set(TypeAdapter(list[IssueCode]).validate_json(expected_issue_ids))
    except ValidationError as exc:
        raise HTTPException(422, "应回应的意见编号格式不正确") from exc


def opinions_to_answer(db, workspace_id) -> list[Issue]:
    """Unclosed opinions raised by a mentor. Students' own questions never need an answer."""
    event = aliased(IssueEvent)
    first_event = select(func.min(event.id)).where(event.issue_id == Issue.id).scalar_subquery()
    return list(db.scalars(
        select(Issue).join(IssueEvent, IssueEvent.id == first_event).join(User, User.id == IssueEvent.actor_id)
        .where(Issue.workspace_id == workspace_id, Issue.source == "manual", Issue.status != "closed",
               User.role == "mentor")
        .order_by(Issue.created_at, Issue.id)))


def match_responses(db, workspace_id, answers, expected) -> list[tuple[Issue, VersionResponse]]:
    """Pair every opinion with its answer. The caller holds the workspace lock, so the set cannot change afterwards."""
    opinions = {issue.id: issue for issue in opinions_to_answer(db, workspace_id)}
    if expected is None and opinions:
        raise HTTPException(422, f"还有 {len(opinions)} 条导师意见未关闭，请逐条写明已改或未改")
    if expected is not None and expected != set(opinions):
        raise HTTPException(409, "填写期间导师的意见有变化，请刷新后按最新意见填写")
    if len(answers) != len(opinions) or {item.issue_id for item in answers} != set(opinions):
        raise HTTPException(422, "处理说明须与未关闭的导师意见一一对应，不能多、不能少、不能重复")
    return [(opinions[item.issue_id], item) for item in answers]


def record_event(db, issue, version, action, message="", *, actor, ai_assisted=False, resolution=None) -> IssueEvent:
    if issue.id is None:
        issue.id = uuid4()
    event = IssueEvent(issue_id=issue.id, version_id=version.id, actor_id=actor.id, action=action,
                       status=issue.status, message=message, anchor=issue.anchor, ai_assisted=ai_assisted,
                       resolution=resolution)
    db.add(event)
    return event


def open_issue(db, workspace_id, version, *, actor, title, body, category, anchor, ai_assisted) -> Issue:
    """Raise an opinion or a question in the caller's transaction, and tell open pages about it once committed."""
    issue = Issue(workspace_id=workspace_id, source="manual", status="open", title=title, category=category,
                  body=body, anchor=anchor, ai_assisted=ai_assisted)
    db.add(issue)
    record_event(db, issue, version, "create", actor=actor, ai_assisted=ai_assisted)
    db.flush()
    emit_workspace_event(db, workspace_id=workspace_id, kind="issue_created", entity_id=issue.id,
                         version_id=version.id, actor_id=actor.id)
    return issue


def record_action(db, issue, version, action, message="", *, actor, ai_assisted=False) -> IssueEvent:
    """Add to an opinion's discussion in the caller's transaction, and tell open pages about it once committed."""
    event = record_event(db, issue, version, action, message, actor=actor, ai_assisted=ai_assisted)
    emit_workspace_event(db, workspace_id=issue.workspace_id, kind="issue_event", entity_id=issue.id,
                         version_id=version.id, action=action, actor_id=actor.id)
    return event


def record_responses(db, version, matched, *, actor):
    """Write the answers in the transaction that creates the version, so neither exists without the other."""
    for issue, answer in matched:
        if answer.resolution == "changed":
            issue.status = "awaiting_review"
        record_event(db, issue, version, "respond", answer.message, actor=actor,
                     ai_assisted=version.ai_assisted, resolution=answer.resolution)
        emit_workspace_event(db, workspace_id=issue.workspace_id, kind="issue_event", entity_id=issue.id,
                             version_id=version.id, action="respond", actor_id=actor.id)


def public_anchor(anchor):
    """Opinions written while detection existed carry a run_id in their anchor. It no longer means anything."""
    return {key: value for key, value in (anchor or {}).items() if key != "run_id"}
