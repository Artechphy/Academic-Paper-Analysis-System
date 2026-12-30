"""Local administrator entry point. Never emit setup codes to redirected output."""

import argparse
import sys

from fastapi import HTTPException
from pydantic import ValidationError

from app.db.session import SessionLocal
from app.modules.auth.accounts import AccountRequest, AccountState, issue_setup, set_active


def main():
    parser = argparse.ArgumentParser(description="本机管理员开通、重置、停用或恢复教秘账号")
    parser.add_argument("action", choices=["create", "reset", "stop", "restore"])
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("必须使用交互终端，禁止重定向设置码")
    try:
        identity = {"username": input("教秘账号："), "display_name": input("教秘姓名："), "role": "secretary"}
        request = (AccountState(active=args.action == "restore", **identity) if args.action in ("stop", "restore")
                   else AccountRequest(action=args.action, **identity))
        if input("已核验本人身份并确认办理？输入 YES 继续：") != "YES":
            return
        with SessionLocal.begin() as db:
            result = (set_active if isinstance(request, AccountState) else issue_setup)(db, request)
    except ValidationError:
        parser.error("请填写有效的姓名和账号")
    except HTTPException as exc:
        parser.error(exc.detail)
    if result is None:
        print("账号已恢复" if request.active else "账号已停用，已登录的设备全部失效")
        return
    print("请私下交给本人，30 分钟内有效，仅显示一次：", result["code"])


if __name__ == "__main__":
    main()
