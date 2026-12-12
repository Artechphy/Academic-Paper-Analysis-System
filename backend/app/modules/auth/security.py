"""Password storage and signed Bearer credentials for platform accounts."""

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from uuid import UUID

from app.config import settings


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _decode(data: str) -> bytes:
    return base64.b64decode(data + "=" * (-len(data) % 4), altchars=b"-_", validate=True)


def _password_key(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${_encode(salt)}${_encode(_password_key(password, salt))}"


def verify_password(password: str, stored: str | None) -> bool:
    if stored is None:
        _password_key(password, bytes(16))
        return False
    try:
        algorithm, salt, expected = stored.split("$")
        if algorithm != "scrypt":
            return False
        return hmac.compare_digest(_password_key(password, _decode(salt)), _decode(expected))
    except (ValueError, binascii.Error):
        return False


def _signature(part: str) -> bytes:
    return hmac.digest(settings.auth_jwt_secret.encode(), part.encode(), hashlib.sha256)


def issue_token(user_id: UUID, revision: int = 0) -> str:
    header = _encode(b'{"alg":"HS256","typ":"JWT"}')
    payload = _encode(json.dumps({"sub": str(user_id), "rev": revision, "exp": int(time.time()) + settings.jwt_ttl_seconds}).encode())
    unsigned = f"{header}.{payload}"
    return f"{unsigned}.{_encode(_signature(unsigned))}"


def token_subject(token: str) -> UUID:
    return token_identity(token)[0]


def token_identity(token: str) -> tuple[UUID, int]:
    if len(token) > 2048:
        raise ValueError("令牌无效")
    try:
        header, payload, signature = token.split(".")
        if not hmac.compare_digest(_decode(signature), _signature(f"{header}.{payload}")):
            raise ValueError("签名无效")
        if json.loads(_decode(header)) != {"alg": "HS256", "typ": "JWT"}:
            raise ValueError("令牌类型无效")
        claims = json.loads(_decode(payload))
        if type(claims["exp"]) is not int or claims["exp"] <= time.time():
            raise ValueError("令牌已过期")
        revision = claims.get("rev", 0)
        if type(revision) is not int or revision < 0:
            raise ValueError("令牌无效")
        return UUID(claims["sub"]), revision
    except (KeyError, TypeError, AttributeError, UnicodeError, binascii.Error) as exc:
        raise ValueError("令牌无效") from exc
