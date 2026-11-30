"""
Reset an account's password from the server's command line, e.g. when the admin forgot theirs.

    ./.venv/bin/python -m backend.reset_password --list
    ./.venv/bin/python -m backend.reset_password <username>          # type a new password
    ./.venv/bin/python -m backend.reset_password <username> --temp   # print a one-time password
    docker compose exec backend python -m backend.reset_password <username>

All of the account's logins are ended. With --temp the user must choose a new password after
logging in. A disabled account is re-enabled.
"""
from __future__ import annotations

import argparse
import getpass
import sys

from .auth import drop_user_sessions, hash_password
from .database import Base, SessionLocal, engine
from .migrations import ensure_columns
from .models import User
from .routers.admin import temporary_password


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Reset a ClothesWear account password")
    ap.add_argument("username", nargs="?")
    ap.add_argument("--temp", action="store_true", help="generate a one-time password instead of typing one")
    ap.add_argument("--list", action="store_true", help="list accounts")
    args = ap.parse_args(argv)

    Base.metadata.create_all(bind=engine)
    ensure_columns(engine)
    db = SessionLocal()
    try:
        if args.list or not args.username:
            for u in db.query(User).order_by(User.id):
                flags = [f for f, on in (("管理员", u.is_admin), ("已停用", u.is_active is False)) if on]
                print(f"{u.id:>4}  {u.username}  {' '.join(flags)}")
            return 0
        user = db.query(User).filter(User.username == args.username.strip()).first()
        if not user:
            print(f"没有这个账号：{args.username}", file=sys.stderr)
            return 1
        if args.temp:
            password = temporary_password()
        else:
            password = getpass.getpass("新密码（至少 8 位）：")
            if len(password) < 8:
                print("密码至少 8 位", file=sys.stderr)
                return 1
            if getpass.getpass("再输一次：") != password:
                print("两次输入不一致", file=sys.stderr)
                return 1
        user.password_hash = hash_password(password)
        user.must_change_password = args.temp
        user.is_active = True
        drop_user_sessions(db, user.id)
        db.commit()
        if args.temp:
            print(f"{user.username} 的临时密码：{password}（登录后需要改成新密码）")
        else:
            print(f"已重置 {user.username} 的密码，所有设备上的登录都已退出")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
