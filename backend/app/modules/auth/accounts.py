"""Issue one-time setup codes only after an operator has verified the identity."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import SecretStr, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import User
from app.modules.auth.router import Actor, Database, Name64, RequestModel, require_role
from app.modules.auth.security import hash_password

router = APIRouter(prefix="/auth", tags=["本地账号"])


class AccountRequest(RequestModel):
    action: Literal["create", "reset"]
    username: Name64
    display_name: Name64
    role: Literal["student", "mentor", "secretary"]
    student_no: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)] | None = None

    @model_validator(mode="after")
    def check_number(self):
        if (self.role == "student") != (self.student_no is not None):
            raise ValueError("学生必须提供学号，教职工不得填写学号")
        return self


class SetPassword(RequestModel):
    username: Name64
    code: SecretStr
    password: SecretStr


def issue_setup(db: Session, request: AccountRequest):
    user = db.scalar(select(User).where(User.username == request.username).with_for_update())
    if request.action == "create":
        if user:
            raise HTTPException(409, "账号已存在，请核验身份后办理密码设置")
        user = User(**request.model_dump(exclude={"action"}), password_hash=hash_password(secrets.token_urlsafe(32)))
        db.add(user)
    elif (not user or not user.is_active or user.role != request.role or user.display_name != request.display_name
          or user.student_no != request.student_no):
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
