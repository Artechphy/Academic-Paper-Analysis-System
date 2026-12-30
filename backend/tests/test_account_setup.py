"""Exercise local onboarding and credential replacement using ephemeral values. PYTEST_DONT_REWRITE"""
from datetime import UTC, datetime, timedelta
import secrets

import pytest
from sqlalchemy import select

from app.db.models import User
from app.modules.auth import secretary
from tests.test_s0_platform_core import API, _class, _json, login, s0_client, s0_db

ISSUE = f"{API}/auth/setup-codes"
SET = f"{API}/auth/set-password"


def test_imported_account_setup(s0_client, s0_db):
    client = s0_client
    sec, _ = login(client, "sec_lin")
    mentor, _ = login(client, "mentor_chen")
    student, _ = login(client, "stu_zhang")
    group = _class(client, mentor)
    identity = {"username": "incoming", "display_name": "测试学生", "student_no": "2099001"}
    _json(client.post(f"{API}/classes/{group['id']}/members/import", headers=mentor, json={"students": [identity]}))
    request = dict(identity, role="student", action="reset")
    for actor in (mentor, student):
        assert client.post(ISSUE, headers=actor, json=request).status_code == 403
    for patch in ({"student_no": "2099111"}, {"display_name": "重名"}, {"action": "create"}):
        assert client.post(ISSUE, headers=sec, json=request | patch).status_code == 409
    response = client.post(ISSUE, headers=sec, json=request)
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    code = response.json()["code"]
    with s0_db.begin() as db:
        user = db.scalar(select(User).where(User.username == identity["username"]))
        assert code not in (user.setup_digest, user.password_hash)
        user.setup_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    data = dict(username=identity["username"], code=code, password=secrets.token_urlsafe(20))
    assert client.post(SET, json=data).status_code == 400
    new = client.post(ISSUE, headers=sec, json=request).json()["code"]
    assert client.post(SET, json=data).status_code == 400
    data["code"] = new
    assert client.post(SET, json=data).status_code == 200
    assert client.post(SET, json=data).status_code == 400
    creds = {k: data[k] for k in ("username", "password")}
    token = client.post(f"{API}/auth/login", json=creds).json()["access_token"]
    headers = {"Authorization": "Bearer " + token}
    assert _json(client.get(f"{API}/classes", headers=headers))[0]["id"] == group["id"]
    data["code"] = client.post(ISSUE, headers=sec, json=request).json()["code"]
    data["password"] = secrets.token_urlsafe(20)
    assert client.post(SET, json=data).status_code == 200
    assert client.get(f"{API}/auth/me", headers=headers).status_code == 401
    assert client.post(f"{API}/auth/login", json=creds).status_code == 401


def test_secretary_cannot_issue_for_secretary(s0_client):
    sec, _ = login(s0_client, "sec_lin")
    request = {"action": "reset", "username": "sec_lin", "display_name": "林教秘", "role": "secretary"}
    assert s0_client.post(ISSUE, headers=sec, json=request).status_code in (403, 422)
    request["role"] = "mentor"
    assert s0_client.post(ISSUE, headers=sec, json=request).status_code == 409
    request.update(action="create", username="teacher_new", display_name="新增导师")
    res = s0_client.post(ISSUE, headers=sec, json=request)
    assert res.status_code == 200
    creds = {"username": request["username"], "password": secrets.token_urlsafe(20)}
    assert s0_client.post(SET, json=dict(creds, code=res.json()["code"])).status_code == 200
    assert s0_client.post(f"{API}/auth/login", json=creds).json()["user"]["role"] == "mentor"


def test_a_stopped_account_loses_every_session(s0_client, s0_db):
    client, stop = s0_client, f"{API}/auth/account-state"
    sec, _ = login(client, "sec_lin")
    mentor, _ = login(client, "mentor_chen")
    phone, account = login(client, "stu_zhang")
    laptop, _ = login(client, "stu_zhang")
    group = _class(client, mentor)
    _json(client.post(f"{API}/classes/join", headers=phone, json={"invite_code": group["invite_code"]}))
    who = {key: account[key] for key in ("username", "display_name", "student_no", "role")}
    code = _json(client.post(ISSUE, headers=sec, json=who | {"action": "reset"}))["code"]
    for actor in (mentor, phone):
        _json(client.post(stop, headers=actor, json=who | {"active": False}), 403)
    _json(client.post(stop, json=who | {"active": False}), 401)
    for wrong in ({"display_name": "重名"}, {"student_no": "2099111"}, {"username": "nobody"}, {"active": True}):
        _json(client.post(stop, headers=sec, json=who | {"active": False} | wrong), 409)
    _json(client.post(stop, headers=sec, json={"username": "sec_lin", "display_name": "林教秘", "role": "secretary",
                                               "active": False}), 403)

    assert _json(client.post(stop, headers=sec, json=who | {"active": False})) == {"active": False}
    creds = {"username": account["username"], "password": "Demo@2026"}
    for device in (phone, laptop):
        _json(client.get(f"{API}/auth/me", headers=device), 401)
    _json(client.post(f"{API}/auth/login", json=creds), 401)
    new = secrets.token_urlsafe(20)
    assert client.post(SET, json={"username": account["username"], "code": code, "password": new}).status_code == 400
    _json(client.post(ISSUE, headers=sec, json=who | {"action": "reset"}), 409)
    _json(client.post(stop, headers=sec, json=who | {"active": False}), 409)
    members = _json(client.get(f"{API}/classes/{group['id']}/members", headers=mentor))
    assert [member["id"] for member in members] == [account["id"]]  # Stopping an account does not take anyone out of a class.

    _json(client.post(stop, headers=sec, json=who | {"active": True}))
    _json(client.post(f"{API}/auth/login", json=creds))
    for device in (phone, laptop):
        _json(client.get(f"{API}/auth/me", headers=device), 401)  # Sessions from before stay ended.
    assert client.post(SET, json={"username": account["username"], "code": code, "password": new}).status_code == 400


def test_an_administrator_stops_and_restores_a_secretary(s0_client, s0_db, monkeypatch, capsys):
    session, account = login(s0_client, "sec_lin")
    creds = {"username": "sec_lin", "password": "Demo@2026"}
    monkeypatch.setattr(secretary, "SessionLocal", s0_db)
    for stream in (secretary.sys.stdin, secretary.sys.stdout):
        monkeypatch.setattr(stream, "isatty", lambda: True, raising=False)

    def run(action):
        answers = iter((account["username"], account["display_name"], "YES"))
        monkeypatch.setattr("builtins.input", lambda _: next(answers))
        monkeypatch.setattr(secretary.sys, "argv", ["secretary", action])
        secretary.main()
        return capsys.readouterr().out

    assert "已停用" in run("stop")
    _json(s0_client.get(f"{API}/auth/me", headers=session), 401)
    _json(s0_client.post(f"{API}/auth/login", json=creds), 401)
    with pytest.raises(SystemExit):
        run("stop")
    assert "已恢复" in run("restore")
    _json(s0_client.post(f"{API}/auth/login", json=creds))
    _json(s0_client.get(f"{API}/auth/me", headers=session), 401)
