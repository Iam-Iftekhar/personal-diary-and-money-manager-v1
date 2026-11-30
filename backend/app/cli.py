"""Operator commands: the two things that need shell access.

    python -m app.cli create-admin --email someone@example.com [--promote]
    python -m app.cli reset-mfa --email someone@example.com

Both are the out-of-band root of trust described in the plan — a lost
authenticator is recovered here, not through a web form. A new administrator is
created in ``mfa_state='pending'`` with a TOTP secret; the provisioning URI is
printed once for the operator to scan, and sign-in can reach nothing but
enrolment confirmation until it is. The password is read with ``getpass`` and
never echoed, logged or printed.

Every command writes an audit row with the actor left empty and
``actor_role='cli'``: the trail says an operator on the machine did it.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import getpass
import sys
from collections.abc import Callable, Sequence

from sqlalchemy import delete, select, update

from app.core.security import encrypt_secret, hash_password, new_totp_secret, totp_uri
from app.db.session import SessionLocal
from app.models import MfaRecoveryCode, User, UserSession
from app.schemas.auth import MIN_PASSWORD_LENGTH
from app.services import audit

REFUSED = 2
MISSING = 3


async def create_admin(
    email: str,
    *,
    password: str | None = None,
    display_name: str = "Operator",
    promote: bool = False,
    out: Callable[[str], None] = print,
) -> int:
    address = email.strip().lower()
    async with SessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == address))
        if user is not None and not promote:
            out(
                f"{address} already exists. Pass --promote to give that account "
                "the administrator role."
            )
            return REFUSED

        created = user is None
        if user is None:
            if not password or len(password.strip()) < MIN_PASSWORD_LENGTH:
                out(f"Choose a password of at least {MIN_PASSWORD_LENGTH} characters.")
                return REFUSED
            user = User(
                email=address,
                password_hash=hash_password(password),
                display_name=display_name,
            )
            db.add(user)
            await db.flush()

        secret: str | None = None
        if user.mfa_state != "enabled":
            secret = new_totp_secret()
            user.mfa_secret_enc = encrypt_secret(secret.encode("ascii"))
            user.mfa_state = "pending"
            user.mfa_confirmed_at = None
            user.last_totp_step = None

        user.role = "admin"
        await audit.record(
            db,
            "admin.bootstrap.created" if created else "admin.bootstrap.promoted",
            actor_role="cli",
            target_type="user",
            target_id=user.id,
            metadata={"email": address},
        )
        await db.commit()

        if created:
            out(f"Created administrator {address} ({user.display_name}).")
        else:
            out(f"{address} is now an administrator.")
        if secret is not None:
            out("Enrolment is pending. Scan this with an authenticator app:")
            out(totp_uri(secret, address))
            out("Sign-in will ask for a code before the panel opens.")
        else:
            out("The account already has an enrolled factor; it was left in place.")
    return 0


async def reset_mfa(
    email: str, *, out: Callable[[str], None] = print
) -> int:
    address = email.strip().lower()
    async with SessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == address))
        if user is None:
            out(f"No account for {address}.")
            return MISSING

        # An administrator may never be left without a factor, so their reset
        # lands in 'pending' rather than 'disabled'.
        user.mfa_state = "pending" if user.is_admin else "disabled"
        user.mfa_secret_enc = None
        user.mfa_confirmed_at = None
        user.last_totp_step = None
        await db.execute(
            delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user.id)
        )
        await db.execute(
            update(UserSession)
            .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
            .values(revoked_at=datetime.datetime.now(datetime.UTC))
        )
        await audit.record(
            db,
            "admin.mfa.reset_via_cli",
            actor_role="cli",
            target_type="user",
            target_id=user.id,
            metadata={"email": address},
        )
        await db.commit()

        out(f"Cleared the second factor for {address} and signed out its sessions.")
        if user.is_admin:
            out("The account is an administrator, so it must enrol again at next sign-in.")
        else:
            out("Two-factor authentication is off for this account.")
    return 0


def _prompt_password() -> str:
    first = getpass.getpass("Password for the new administrator: ")
    second = getpass.getpass("Repeat: ")
    if first != second:
        raise SystemExit("Passwords do not match.")
    return first


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli", description="Ifty operator commands."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser(
        "create-admin", help="Create an administrator, or promote an existing account."
    )
    create.add_argument("--email", required=True)
    create.add_argument("--display-name", default="Operator")
    create.add_argument(
        "--promote",
        action="store_true",
        help="Give an existing account the role instead of creating a new one.",
    )

    reset = commands.add_parser(
        "reset-mfa", help="Clear a lost second factor and sign the account out."
    )
    reset.add_argument("--email", required=True)

    args = parser.parse_args(argv)

    if args.command == "create-admin":
        password = None if args.promote else _prompt_password()
        return asyncio.run(
            create_admin(
                args.email,
                password=password,
                display_name=args.display_name,
                promote=args.promote,
            )
        )
    if args.command == "reset-mfa":
        return asyncio.run(reset_mfa(args.email))
    return 1


if __name__ == "__main__":
    sys.exit(main())
