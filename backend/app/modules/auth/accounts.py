"""Issue one-time setup codes and stop accounts, only after an operator has verified the identity."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import SecretStr, StrictBool, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import User
from app.modules.auth.router import Actor, Database, Name64, RequestModel, require_role
from app.modules.auth.security import hash_password

router = APIRouter(prefix="/auth", tags=["本地账号"])


class Identity(RequestModel):
    username: Name64
    display_name: Name64
    role: Literal["student", "mentor", "secretary"]
    student_no: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)] | None = None

    @model_validator(mode="after")
    def check_number(self):
        if (self.role == "student") != (self.student_no is not None):
            raise ValueError("学生必须提供学号，教职工不得填写学号")
        return self


class AccountRequest(Identity):
    action: Literal["create", "reset"]


class AccountState(Identity):
    active: StrictBool


class SetPassword(RequestModel):
    username: Name64
    code: SecretStr
    password: SecretStr


def _is(user: User | None, claimed: Identity) -> bool:
    return user is not None and (user.role, user.display_name, user.student_no) == (
        claimed.role, claimed.display_name, claimed.student_no)


def set_active(db: Session, request: AccountState):
    """Stop an account or allow it again. Classes, papers and submissions stay as they are."""
    user = db.scalar(select(User).where(User.username == request.username).with_for_update())
    if not _is(user, request):
        raise HTTPException(409, "账号、姓名、身份或学号不匹配")
    if user.is_active == request.active:
        raise HTTPException(409, "账号没有停用，不用恢复" if request.active else "账号已经停用")
    user.is_active = request.active
    if not request.active:
        user.auth_revision += 1  # Tokens and codes from before stay useless after the account is allowed again.
        user.setup_digest = user.setup_expires_at = None


def issue_setup(db: Session, request: AccountRequest):
    user = db.scalar(select(User).where(User.username == request.username).with_for_update())
    if request.action == "create":
        if user:
            raise HTTPException(409, "账号已存在，请核验身份后办理密码设置")
        user = User(**request.model_dump(exclude={"action"}), password_hash=hash_password(secrets.token_urlsafe(32)))
        db.add(user)
    elif not _is(user, request) or not user.is_active:
        raise HTTPException(409, "账号、姓名、身份或学号不匹配，或账号已停用")
    code = secrets.token_urlsafe(24)
    user.setup_digest = sha256(code.encode()).hexdigest()
    user.setup_expires_at = datetime.now(UTC) + timedelta(minutes=30)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "学号或账号已被占用") from exc
    return {"code": code, "expires_at": user.setup_expires_at}


@router.post("/setup-codes")
def issue_account_code(request: AccountRequest, actor: Actor, db: Database, response: Response):
    require_role(actor, "secretary")
    if request.role == "secretary":
        raise HTTPException(403, "教秘账号仅限本机管理员办理")
    result = issue_setup(db, request)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return result


@router.post("/account-state")
def change_account_state(request: AccountState, actor: Actor, db: Database):
    require_role(actor, "secretary")
    if request.role == "secretary":
        raise HTTPException(403, "教秘账号仅限本机管理员办理")
    set_active(db, request)
    db.commit()
    return {"active": request.active}


@router.post("/set-password")
def set_password(request: SetPassword, db: Database):
    password = request.password.get_secret_value()
    if not 12 <= len(password) <= 256 or not password.strip():
        raise HTTPException(422, "新密码长度应为 12 至 256 个字符，不能全为空格")
    user = db.scalar(select(User).where(User.username == request.username).with_for_update())
    digest = sha256(request.code.get_secret_value().strip().encode()).hexdigest()
    expires = user.setup_expires_at if user else None
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if (not user or not user.is_active or not user.setup_digest or not expires
            or not secrets.compare_digest(digest, user.setup_digest)
            or expires <= datetime.now(UTC)):
        raise HTTPException(400, "账号或设置码无效，或设置码已过期")
    user.password_hash = hash_password(password)
    user.setup_digest = user.setup_expires_at = None
    user.auth_revision += 1
    db.commit()
    return {"updated": True}
