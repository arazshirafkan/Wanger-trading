"""Operator commands: ``python -m backend.cli <command>``."""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend import models  # noqa: F401 - registers every table
from backend.core.db import session_factory
from backend.modules.entitlements.models import Entitlement
from backend.modules.entitlements.service import PLANS
from backend.modules.identity.models import User, UserSession
from backend.modules.identity.service import check_password_policy, create_user, normalise_email
from backend.modules.identity.twofactor import clear as clear_second_factor
from backend.modules.instruments.seed import seed
from backend.modules.instruments.service import sync_specs


def _user(db: Session, email: str) -> User:
    user = db.scalar(select(User).where(User.email == normalise_email(email)))
    if user is None:
        sys.exit("no such user")
    return user


def main() -> None:
    parser = argparse.ArgumentParser(prog="wanger")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed", help="insert missing reference data")
    commands.add_parser("sync-specs", help="refresh trading specs from providers")
    openapi = commands.add_parser("openapi", help="write the API contract")
    openapi.add_argument("path", type=Path)
    create = commands.add_parser("create-user", help="make an account, also while registration is closed")
    create.add_argument("email")
    create.add_argument("name")
    reset = commands.add_parser("reset-password", help="set a password and end all sessions")
    reset.add_argument("email")
    disable = commands.add_parser("disable-2fa", help="turn off two-step sign-in for a locked-out user")
    disable.add_argument("email")
    plan = commands.add_parser("set-plan", help="assign a plan")
    plan.add_argument("email")
    plan.add_argument("plan", choices=sorted(PLANS))
    check = commands.add_parser("check-services", help="try the configured outside services for real")
    check.add_argument("--email-to", help="also send one test message to this address")
    args = parser.parse_args()

    if args.command == "openapi":
        from backend.api.main import app

        args.path.write_text(json.dumps(app.openapi(), indent=1, sort_keys=True) + "\n", encoding="utf-8")
        return
    if args.command == "check-services":
        from backend.check_services import run

        sys.exit(run(args.email_to))
    with session_factory().begin() as db:
        if args.command == "seed":
            print(f"seeded {seed(db)} new instruments")
        elif args.command == "sync-specs":
            done, failed = sync_specs(db)
            print(f"updated {done} instruments", *failed, sep="\n")
        elif args.command == "create-user":
            from email_validator import EmailNotValidError, validate_email

            from backend.core.errors import AppError

            try:
                address = validate_email(args.email, check_deliverability=False).normalized
                create_user(db, address, getpass.getpass("Password: "), args.name)
            except (EmailNotValidError, AppError) as exc:
                sys.exit(str(exc))
            print("account created")
        elif args.command == "reset-password":
            from sqlalchemy import delete

            from backend.core.security import hash_password

            user = _user(db, args.email)
            password = getpass.getpass("New password: ")
            check_password_policy(password, user.email)
            user.password_hash = hash_password(password)
            db.execute(delete(UserSession).where(UserSession.user_id == user.id))
            print("password changed")
        elif args.command == "disable-2fa":
            clear_second_factor(db, _user(db, args.email))
            print("two-step sign-in is off")
        elif args.command == "set-plan":
            db.merge(Entitlement(user_id=_user(db, args.email).id, plan=args.plan, overrides={}))
            print("plan set")


if __name__ == "__main__":
    main()
