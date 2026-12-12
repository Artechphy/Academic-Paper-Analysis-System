"""Local administrator entry point. Never emit setup codes to redirected output."""

import argparse
import sys

from fastapi import HTTPException
from pydantic import ValidationError

from app.db.session import SessionLocal
from app.modules.auth.accounts import AccountRequest, issue_setup


def main():
    parser = argparse.ArgumentParser(description="本机管理员开通或重置教秘账号")
    parser.add_argument("action", choices=["create", "reset"])
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("必须使用交互终端，禁止重定向设置码")
    try:
        request = AccountRequest(action=args.action, username=input("教秘账号："),
                                 display_name=input("教秘姓名："), role="secretary")
        if input("已核验本人身份并确认办理？输入 YES 继续：") != "YES":
            return
        with SessionLocal.begin() as db:
            result = issue_setup(db, request)
    except ValidationError:
        parser.error("请填写有效的姓名和账号")
    except HTTPException as exc:
        parser.error(exc.detail)
    print("请私下交给本人，30 分钟内有效，仅显示一次：", result["code"])


if __name__ == "__main__":
    main()
