"""Identity, class membership, and the shared v2 authorization dependencies."""

import csv
from datetime import datetime, timedelta, timezone
from io import StringIO
import secrets
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from app.db.models import ClassGroup, ClassMembership, PaperWorkspace, User
from app.db.session import get_db
from app.modules.auth.guidance import (
    active_student_classes, applicable, assign_group, detach_group, lock_user, pending_guidance, reconcile_guidance,
)
from app.modules.auth.security import hash_password, issue_token, token_identity, verify_password

router = APIRouter(tags=["身份与班级"])
Database = Annotated[Session, Depends(get_db)]
_bearer = HTTPBearer(auto_error=False)
Name64 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(RequestModel):
    username: Name64
    password: str = Field(min_length=1, max_length=256)


class Account(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    username: str
    display_name: str
    role: Literal["student", "mentor", "secretary"]
    student_no: str | None
    department: str | None


class ClassCreate(RequestModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
    invite_expires_at: AwareDatetime | None = None


class JoinClass(RequestModel):
    invite_code: str = Field(min_length=1, max_length=32)


class RosterEntry(RequestModel):
    username: Name64
    display_name: Name64
    student_no: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]


class Roster(RequestModel):
    students: list[RosterEntry] = Field(min_length=1, max_length=1000)


def _unauthorized():
    return HTTPException(401, "身份凭证无效或已过期", headers={"WWW-Authenticate": "Bearer"})


def current_user(db: Database, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> User:
    if not credentials:
        raise _unauthorized()
    try:
        user_id, revision = token_identity(credentials.credentials)
    except ValueError as exc:
        raise _unauthorized() from exc
    user = db.get(User, user_id)
    if not user or not user.is_active or user.auth_revision != revision:
        raise _unauthorized()
    return user


Actor = Annotated[User, Depends(current_user)]


def require_role(actor: User, *roles: str):
    if actor.role not in roles:
        raise HTTPException(403, "当前角色无权执行此操作")


class GuidanceChoice(RequestModel):
    class_id: UUID


@router.get("/guidance")
def pending_assignments(actor: Actor, db: Database):
    require_role(actor, "secretary")
    rows = db.execute(pending_guidance().add_columns(User).join(User, User.id == PaperWorkspace.student_id)
                      .order_by(PaperWorkspace.claimed_at, PaperWorkspace.id)).all()
    if not rows:
        return []
    groups = {}
    for student_id, group, mentor in db.execute(
        select(ClassMembership.student_id, ClassGroup, User.display_name)
        .join(ClassGroup, ClassMembership.class_id == ClassGroup.id).join(User, User.id == ClassGroup.mentor_id)
        .where(ClassMembership.student_id.in_({ws.student_id for ws, _, _ in rows}),
               ClassMembership.status == "active", ClassGroup.status == "active")
        .order_by(ClassGroup.name, ClassGroup.id)
    ):
        groups.setdefault(student_id, []).append((group, mentor))
    result = []
    for ws, task, student in rows:
        pairs = groups.get(student.id, [])
        names = {g.id: name for g, name in pairs}
        choices = applicable([g for g, _ in pairs], task)
        result.append({"workspace_id": ws.id, "student_name": student.display_name,
                       "student_no": student.student_no, "task_title": task.title,
                       "candidates": [{"id": g.id, "name": g.name, "mentor_name": names[g.id]} for g in choices]})
    return result


@router.put("/guidance/{workspace_id}")
def assign_guidance(workspace_id: UUID, request: GuidanceChoice, actor: Actor, db: Database):
    require_role(actor, "secretary")
    student_id = db.scalar(select(PaperWorkspace.student_id).where(PaperWorkspace.id == workspace_id))
    if student_id is None:
        raise HTTPException(404, "待分配记录不存在")
    lock_user(db, student_id)
    row = db.execute(pending_guidance().where(PaperWorkspace.id == workspace_id)
                     .with_for_update(of=PaperWorkspace)).one_or_none()
    if row is None:
        raise HTTPException(409, "指导关系或任务状态已变化，请刷新")
    workspace, task = row
    groups = db.scalars(active_student_classes(student_id).where(ClassGroup.id == request.class_id)).all()
    if not applicable(groups, task):
        raise HTTPException(422, "请选择学生已加入且任务适用的活跃班级")
    assign_group(workspace, groups[0])
    db.commit()
    return {"workspace_id": workspace_id, "class_id": request.class_id}


def _get_class(db, class_id, *, lock=False):
    group = db.get(ClassGroup, class_id, with_for_update=lock)
    if group is None:
        raise HTTPException(404, "班级不存在")
    return group


def _class_payload(group, mentor_name, count):
    return {key: getattr(group, key) for key in (
        "id", "name", "mentor_id", "invite_code", "invite_expires_at", "status",
    )} | {"mentor_name": mentor_name, "member_count": count}


def _member_count(db, class_id):
    return db.scalar(select(func.count(ClassMembership.id)).where(
        ClassMembership.class_id == class_id, ClassMembership.status == "active",
    ))


@router.post("/auth/login")
def login(request: Login, db: Database):
    user = db.scalar(select(User).where(User.username == request.username))
    if not verify_password(request.password, user.password_hash if user else None) or not user.is_active:
        raise _unauthorized()
    return {"access_token": issue_token(user.id, user.auth_revision), "token_type": "bearer", "user": Account.model_validate(user)}


@router.get("/auth/me")
def me(actor: Actor) -> Account:
    return Account.model_validate(actor)


@router.post("/classes", status_code=201)
def create_class(request: ClassCreate, actor: Actor, db: Database):
    require_role(actor, "mentor")
    lock_user(db, actor.id)  # Two requests at the same moment must not both find no class.
    current = db.scalar(select(ClassGroup.name).where(
        ClassGroup.mentor_id == actor.id, ClassGroup.status == "active").order_by(ClassGroup.created_at).limit(1))
    if current is not None:
        raise HTTPException(409, f"你已经有班级“{current}”，每位导师只管理一个班级")
    group = ClassGroup(name=request.name, mentor_id=actor.id, invite_code=secrets.token_urlsafe(12),
                       invite_expires_at=request.invite_expires_at)
    db.add(group)
    db.flush()
    payload = _class_payload(group, actor.display_name, 0)
    db.commit()
    return payload


@router.get("/classes")
def list_classes(actor: Actor, db: Database):
    member_count = select(func.count(ClassMembership.id)).where(
        ClassMembership.class_id == ClassGroup.id, ClassMembership.status == "active",
    ).correlate(ClassGroup).scalar_subquery()
    query = select(ClassGroup, User.display_name, member_count).join(User, User.id == ClassGroup.mentor_id)
    if actor.role == "mentor":
        query = query.where(ClassGroup.mentor_id == actor.id)
    elif actor.role == "student":
        query = query.where(ClassGroup.id.in_(active_student_classes(actor.id).with_only_columns(ClassGroup.id)))
    return [_class_payload(group, name, count) for group, name, count in db.execute(
        query.order_by(ClassGroup.created_at, ClassGroup.id)
    )]


def _managed_class(db, class_id, actor):
    require_role(actor, "mentor")
    group = _get_class(db, class_id, lock=True)
    if group.mentor_id != actor.id:
        raise HTTPException(403, "无权管理其他班级")
    if group.status != "active":
        raise HTTPException(422, "班级已归档")
    return group


@router.post("/classes/{class_id}/reset-invite")
def reset_invite(class_id: UUID, actor: Actor, db: Database):
    group = _managed_class(db, class_id, actor)
    group.invite_code = secrets.token_urlsafe(12)
    group.invite_expires_at = datetime.now(timezone.utc) + timedelta(days=7)
    payload = _class_payload(group, actor.display_name, _member_count(db, class_id))
    db.commit()
    return payload


@router.delete("/classes/{class_id}/members/{student_id}")
def remove_member(class_id: UUID, student_id: UUID, actor: Actor, db: Database):
    _managed_class(db, class_id, actor)
    lock_user(db, student_id)
    membership = db.scalar(select(ClassMembership).where(
        ClassMembership.class_id == class_id, ClassMembership.student_id == student_id,
        ClassMembership.status == "active",
    ))
    if membership is None:
        raise HTTPException(404, "学生不在该班级")
    membership.status = "removed"
    detach_group(db, student_id, class_id, actor.id)
    db.commit()
    return {"removed": True}


def _add_member(db, class_id, student_id):
    lock_user(db, student_id)
    membership = db.scalar(select(ClassMembership).where(
        ClassMembership.class_id == class_id, ClassMembership.student_id == student_id,
    ))
    if membership is None:
        db.add(ClassMembership(class_id=class_id, student_id=student_id))
    elif membership.status == "removed":
        membership.status = "active"
        membership.joined_at = datetime.now(timezone.utc)
    else:
        return False
    reconcile_guidance(db, student_id)
    return True


@router.post("/classes/join")
def join_class(request: JoinClass, actor: Actor, db: Database):
    require_role(actor, "student")
    group = db.scalar(select(ClassGroup).where(ClassGroup.invite_code == request.invite_code.strip()).with_for_update())
    if group is None:
        raise HTTPException(404, "邀请码不存在")
    expires = group.invite_expires_at
    if expires is not None and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if group.status != "active" or (expires is not None and expires <= datetime.now(timezone.utc)):
        raise HTTPException(422, "班级已归档或邀请码已过期")
    if not _add_member(db, group.id, actor.id):
        raise HTTPException(409, "学生已加入该班级")
    mentor = db.get(User, group.mentor_id)
    payload = _class_payload(group, mentor.display_name, _member_count(db, group.id))
    db.commit()
    return payload


async def read_roster(request: Request) -> Roster:
    try:
        kind = request.headers.get("content-type", "").split(";")[0]
        if kind == "multipart/form-data":
            async with request.form(max_files=1) as form:
                file = form.get("file")
                if not isinstance(file, UploadFile):
                    raise ValueError("需要 CSV 文件")
                data = await file.read(256001)
        elif kind == "text/csv":
            data = await request.body()
        else:
            return Roster.model_validate(await request.json())
        if len(data) > 256000:
            raise ValueError("CSV 过大")
        rows = csv.DictReader(StringIO(data.decode("utf-8-sig")), strict=True)
        if len(rows.fieldnames or ()) != 3 or set(rows.fieldnames) != {"student_no", "username", "display_name"}:
            raise ValueError("CSV 表头非法")
        return Roster.model_validate({"students": list(rows)})
    except (ValidationError, ValueError, csv.Error) as exc:
        raise HTTPException(422, "名单格式非法，需要学号、账号和姓名") from exc


@router.post("/classes/{class_id}/members/import")
def import_members(class_id: UUID, actor: Actor, db: Database, roster: Annotated[Roster, Depends(read_roster)]):
    group = _managed_class(db, class_id, actor)
    added = 0
    errors = []
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else postgresql_insert
    for row in sorted(roster.students, key=lambda entry: entry.username):
        identity = or_(User.username == row.username, User.student_no == row.student_no)
        matches = db.scalars(select(User).where(identity)).all()
        if not matches:
            # Roster imports establish membership. They do not issue demo credentials.
            db.execute(insert(User).values(**row.model_dump(), role="student",
                                           password_hash=hash_password(secrets.token_urlsafe(32))).on_conflict_do_nothing())
            matches = db.scalars(select(User).where(identity)).all()
        student = matches[0] if len(matches) == 1 else None
        if (not student or student.role != "student" or not student.is_active
                or student.username != row.username or student.student_no != row.student_no):
            errors.append(f"{row.student_no} 的账号或学号与现有用户冲突")
        elif _add_member(db, group.id, student.id):
            added += 1
    db.commit()
    return {"added_count": added, "skipped_count": len(roster.students) - added, "errors": errors}


@router.get("/classes/{class_id}/members")
def list_members(class_id: UUID, actor: Actor, db: Database) -> list[Account]:
    group = _get_class(db, class_id)
    if actor.role != "secretary" and not (actor.role == "mentor" and group.mentor_id == actor.id):
        raise HTTPException(403, "无权查看该班级成员")
    return [Account.model_validate(user) for user in db.scalars(select(User).join(
        ClassMembership, ClassMembership.student_id == User.id,
    ).where(ClassMembership.class_id == group.id, ClassMembership.status == "active").order_by(User.student_no))]
