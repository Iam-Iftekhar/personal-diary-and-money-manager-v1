"""Build, sign, serve and purge a person's own data export.

The archive is deliberately *not* a database backup: every query below filters
``user_id``, so it can only ever contain the caller's rows. It is written under
``EXPORT_ROOT`` (outside ``MEDIA_ROOT``), the download link is an HMAC-signed
URL with an expiry, and the first successful download expires the job and
deletes the file. The database row stays as history with status ``expired``.
"""

from __future__ import annotations

import csv
import datetime
import hashlib
import hmac
import io
import json
import uuid
import zipfile
from pathlib import Path
from typing import Any, Literal, cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import (
    Account,
    Bill,
    Budget,
    Category,
    DiaryEntry,
    DiaryEntryTag,
    ExportJob,
    MediaAsset,
    RecurringRule,
    Tag,
    Task,
    TaskCategory,
    Transaction,
    Transfer,
    User,
)
from app.schemas.export import ExportOut

SCHEMA_VERSION = 1
README_NAME = "README.txt"
TOKEN_VERSION = "v1"


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


# --------------------------------------------------------------------- paths


def export_root() -> Path:
    return get_settings().export_root.resolve()


def archive_path(job: ExportJob) -> Path:
    """Resolve a job's file, refusing anything that escapes ``EXPORT_ROOT``."""
    if not job.storage_key:
        raise FileNotFoundError("this export has no archive")
    root = export_root()
    path = (root / job.storage_key).resolve()
    if root not in path.parents:
        raise FileNotFoundError("archive path outside the export root")
    return path


def discard_file(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        return
    # Best effort: prune the now-empty per-user directory as well.
    try:
        path.parent.rmdir()
    except OSError:
        return


# --------------------------------------------------------------------- tokens


def link_expiry(job: ExportJob) -> datetime.datetime | None:
    """When the signed link stops working — an hour after the archive was built."""
    if job.completed_at is None:
        return None
    return job.completed_at + datetime.timedelta(
        seconds=get_settings().export_link_ttl_seconds
    )


def download_token(job_id: uuid.UUID, expires_at: datetime.datetime) -> str:
    secret = get_settings().secret_key.get_secret_value().encode("utf-8")
    body = f"{TOKEN_VERSION}:{job_id}:{int(expires_at.timestamp())}"
    digest = hmac.new(secret, body.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{int(expires_at.timestamp())}.{digest}"


def token_is_valid(job: ExportJob, token: str) -> bool:
    """Constant-time check of the signature, plus the link's own one-hour expiry."""
    expires_at = link_expiry(job)
    if expires_at is None or token.count(".") != 1:
        return False
    stamp, signature = token.split(".", 1)
    try:
        expires = int(stamp)
    except ValueError:
        return False
    if expires != int(expires_at.timestamp()):
        return False
    if expires <= int(_utcnow().timestamp()):
        return False
    expected = download_token(job.id, expires_at).split(".", 1)[1]
    return hmac.compare_digest(expected, signature)


# ------------------------------------------------------------------ responses


def to_out(job: ExportJob) -> ExportOut:
    url: str | None = None
    expires_at = link_expiry(job)
    if job.status == "ready" and expires_at is not None and expires_at > _utcnow():
        url = f"/api/v1/me/export/{job.id}/download?token={download_token(job.id, expires_at)}"
    return ExportOut(
        id=job.id,
        status=cast(Literal["queued", "running", "ready", "failed", "expired"], job.status),
        byte_size=job.byte_size,
        sha256=job.sha256,
        created_at=job.created_at,
        completed_at=job.completed_at,
        expires_at=job.expires_at,
        error_code=job.error_code,
        download_url=url,
    )


# ----------------------------------------------------------------- lifecycle


async def latest_recent(db: AsyncSession, user_id: uuid.UUID) -> ExportJob | None:
    now = _utcnow()
    return await db.scalar(
        select(ExportJob)
        .where(
            ExportJob.user_id == user_id,
            ExportJob.created_at > now - datetime.timedelta(hours=24),
            ExportJob.status.in_(("queued", "running", "ready", "expired")),
        )
        .order_by(ExportJob.created_at.desc())
        .limit(1)
    )


async def purge_expired(db: AsyncSession) -> None:
    now = _utcnow()
    rows = (
        await db.scalars(
            select(ExportJob).where(
                ExportJob.status == "ready",
                ExportJob.expires_at.is_not(None),
                ExportJob.expires_at <= now,
            )
        )
    ).all()
    if not rows:
        return
    for job in rows:
        try:
            discard_file(archive_path(job))
        except FileNotFoundError:
            pass
        job.status = "expired"
    await db.commit()


def purge_user(user_id: uuid.UUID) -> None:
    """Remove every archive a person had, for account deletion."""
    directory = export_root() / str(user_id)
    if not directory.is_dir():
        return
    for child in directory.iterdir():
        try:
            child.unlink()
        except OSError:
            continue
    try:
        directory.rmdir()
    except OSError:
        return


async def expire_job(job_id: uuid.UUID) -> None:
    """The background half of a single-use download."""
    from app.db.session import SessionLocal

    async with SessionLocal() as db:
        job = await db.get(ExportJob, job_id)
        if job is None:
            return
        try:
            discard_file(archive_path(job))
        except FileNotFoundError:
            pass
        job.status = "expired"
        job.completed_at = _utcnow()
        await db.commit()


# -------------------------------------------------------------------- builder


def _write_json(archive: zipfile.ZipFile, name: str, payload: Any) -> None:
    archive.writestr(name, json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def _csv(rows: list[dict[str, Any]], columns: list[str]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


async def _entries(db: AsyncSession, user_id: uuid.UUID) -> list[tuple[DiaryEntry, list[str]]]:
    entries = (
        await db.scalars(
            select(DiaryEntry)
            .where(DiaryEntry.user_id == user_id)
            .order_by(DiaryEntry.entry_date, DiaryEntry.id)
        )
    ).all()
    links = (
        await db.execute(
            select(DiaryEntryTag.entry_id, Tag.name)
            .join(Tag, (Tag.id == DiaryEntryTag.tag_id) & (Tag.user_id == DiaryEntryTag.user_id))
            .where(DiaryEntryTag.user_id == user_id)
            .order_by(Tag.name)
        )
    ).all()
    by_entry: dict[uuid.UUID, list[str]] = {}
    for entry_id, name in links:
        by_entry.setdefault(entry_id, []).append(name)
    return [(entry, by_entry.get(entry.id, [])) for entry in entries]


async def create_export(db: AsyncSession, user: User) -> ExportJob:
    settings = get_settings()
    await purge_expired(db)

    now = _utcnow()
    job = ExportJob(user_id=user.id, status="running")
    db.add(job)
    await db.flush()

    root = export_root() / str(user.id)
    root.mkdir(parents=True, exist_ok=True)
    final_path = root / f"{job.id}.zip"
    part_path = final_path.with_suffix(".zip.part")

    try:
        await _build(db, user, part_path)
        digest = hashlib.sha256()
        with part_path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        byte_size = part_path.stat().st_size
        part_path.replace(final_path)
    except Exception as error:  # noqa: BLE001 - the job records the failure
        part_path.unlink(missing_ok=True)
        final_path.unlink(missing_ok=True)
        job.status = "failed"
        job.error_code = type(error).__name__[:64]
        job.completed_at = _utcnow()
        await db.commit()
        raise

    job.status = "ready"
    job.storage_key = f"{user.id}/{job.id}.zip"
    job.byte_size = byte_size
    job.sha256 = digest.hexdigest()
    job.completed_at = _utcnow()
    job.expires_at = now + datetime.timedelta(hours=settings.export_retention_hours)
    await db.commit()
    return job


async def _build(db: AsyncSession, user: User, path: Path) -> None:
    """Write the archive. Every statement below is scoped to ``user.id``."""
    settings = get_settings()
    media_root = settings.media_root.resolve()
    stored = 0

    accounts = (
        await db.scalars(select(Account).where(Account.user_id == user.id).order_by(Account.name))
    ).all()
    categories = (
        await db.scalars(
            select(Category)
            .where(Category.user_id == user.id)
            .order_by(Category.kind, Category.name)
        )
    ).all()
    transactions = (
        await db.scalars(
            select(Transaction)
            .where(Transaction.user_id == user.id)
            .order_by(Transaction.occurred_on, Transaction.id)
        )
    ).all()
    transfers = (
        await db.scalars(
            select(Transfer)
            .where(Transfer.user_id == user.id)
            .order_by(Transfer.occurred_on, Transfer.id)
        )
    ).all()
    budgets = (
        await db.scalars(
            select(Budget).where(Budget.user_id == user.id).order_by(Budget.period_month)
        )
    ).all()
    bills = (
        await db.scalars(
            select(Bill).where(Bill.user_id == user.id).order_by(Bill.due_on)
        )
    ).all()
    rules = (
        await db.scalars(
            select(RecurringRule)
            .where(RecurringRule.user_id == user.id)
            .order_by(RecurringRule.starts_on)
        )
    ).all()
    tasks = (
        await db.scalars(
            select(Task).where(Task.user_id == user.id).order_by(Task.created_at, Task.id)
        )
    ).all()
    task_categories = (
        await db.scalars(select(TaskCategory).where(TaskCategory.user_id == user.id))
    ).all()
    assets = (
        await db.scalars(
            select(MediaAsset).where(MediaAsset.user_id == user.id).order_by(MediaAsset.created_at)
        )
    ).all()
    entries = await _entries(db, user.id)

    account_names = {row.id: row.name for row in accounts}
    category_names = {row.id: row.name for row in categories}
    task_category_names = {row.id: row.name for row in task_categories}

    tx_rows = [
        {
            "occurred_on": row.occurred_on.isoformat(),
            "kind": row.kind,
            "amount": str(row.amount),
            "currency": row.currency,
            "account": account_names.get(row.account_id, ""),
            "category": category_names.get(row.category_id, ""),
            "description": row.description,
            "notes": row.notes or "",
            "payment_method": row.payment_method or "",
        }
        for row in transactions
    ]
    transfer_rows = [
        {
            "occurred_on": row.occurred_on.isoformat(),
            "from_account": account_names.get(row.from_account_id, ""),
            "to_account": account_names.get(row.to_account_id, ""),
            "amount": str(row.amount),
            "currency": row.currency,
            "note": row.note or "",
        }
        for row in transfers
    ]

    files: list[str] = []

    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        _write_json(
            archive,
            "profile.json",
            {
                "id": str(user.id),
                "email": user.email,
                "display_name": user.display_name,
                "timezone": user.timezone,
                "currency": user.currency,
                "week_starts_on": user.week_starts_on,
                "mfa_state": user.mfa_state,
                "created_at": user.created_at,
                "password_changed_at": user.password_changed_at,
            },
        )
        files.append("profile.json")

        for entry, tags in entries:
            name = f"entries/{entry.entry_date.isoformat()}-{entry.id}.json"
            _write_json(
                archive,
                name,
                {
                    "id": str(entry.id),
                    "title": entry.title,
                    "entry_date": entry.entry_date.isoformat(),
                    "status": entry.status,
                    "is_pinned": entry.is_pinned,
                    "is_archived": entry.is_archived,
                    "word_count": entry.word_count,
                    "version": entry.version,
                    "tags": tags,
                    "created_at": entry.created_at,
                    "updated_at": entry.updated_at,
                    "document": entry.document,
                },
            )
            files.append(name)

        media_manifest: list[dict[str, Any]] = []
        for asset in assets:
            relative = f"media/{asset.storage_key}"
            included = False
            source = (media_root / asset.storage_key).resolve()
            if media_root in source.parents and source.is_file():
                archive.write(source, relative)
                included = True
                stored += 1
                files.append(relative)
            media_manifest.append(
                {
                    "id": str(asset.id),
                    "storage_key": asset.storage_key,
                    "mime": asset.mime,
                    "byte_size": asset.byte_size,
                    "width": asset.width,
                    "height": asset.height,
                    "sha256": asset.sha256,
                    "original_name": asset.original_name,
                    "included": included,
                }
            )
        _write_json(archive, "media/manifest.json", media_manifest)
        files.append("media/manifest.json")

        _write_json(
            archive,
            "finance/accounts.json",
            [
                {
                    "id": str(row.id),
                    "name": row.name,
                    "kind": row.kind,
                    "currency": row.currency,
                    "opening_balance": str(row.opening_balance),
                    "credit_limit": None if row.credit_limit is None else str(row.credit_limit),
                    "is_archived": row.is_archived,
                }
                for row in accounts
            ],
        )
        _write_json(
            archive,
            "finance/categories.json",
            [
                {"id": str(row.id), "name": row.name, "kind": row.kind, "color": row.color}
                for row in categories
            ],
        )
        archive.writestr(
            "finance/transactions.csv",
            _csv(
                tx_rows,
                [
                    "occurred_on",
                    "kind",
                    "amount",
                    "currency",
                    "account",
                    "category",
                    "description",
                    "notes",
                    "payment_method",
                ],
            ),
        )
        archive.writestr(
            "finance/transfers.csv",
            _csv(
                transfer_rows,
                ["occurred_on", "from_account", "to_account", "amount", "currency", "note"],
            ),
        )
        _write_json(
            archive,
            "finance/budgets.json",
            [
                {
                    "period_month": row.period_month.isoformat(),
                    "category": category_names.get(row.category_id) if row.category_id else None,
                    "amount_limit": str(row.amount_limit),
                }
                for row in budgets
            ],
        )
        _write_json(
            archive,
            "finance/bills.json",
            [
                {
                    "name": row.name,
                    "amount": str(row.amount),
                    "due_on": row.due_on.isoformat(),
                    "is_paid": row.is_paid,
                    "category": category_names.get(row.category_id) if row.category_id else None,
                    "notes": row.notes,
                }
                for row in bills
            ],
        )
        _write_json(
            archive,
            "finance/recurring.json",
            [
                {
                    "kind": row.kind,
                    "frequency": row.frequency,
                    "interval_count": row.interval_count,
                    "starts_on": row.starts_on.isoformat(),
                    "ends_on": row.ends_on.isoformat() if row.ends_on else None,
                    "amount": str(row.amount),
                    "currency": row.currency,
                    "account": account_names.get(row.account_id),
                    "category": category_names.get(row.category_id),
                    "description": row.description,
                    "is_active": row.is_active,
                }
                for row in rules
            ],
        )
        files.extend(
            [
                "finance/accounts.json",
                "finance/categories.json",
                "finance/transactions.csv",
                "finance/transfers.csv",
                "finance/budgets.json",
                "finance/bills.json",
                "finance/recurring.json",
            ]
        )

        _write_json(
            archive,
            "tasks.json",
            [
                {
                    "title": row.title,
                    "status": row.status,
                    "priority": row.priority,
                    "category": task_category_names.get(row.category_id)
                    if row.category_id
                    else None,
                    "due_at": row.due_at,
                    "remind_at": row.remind_at,
                    "completed_at": row.completed_at,
                    "notes": row.notes,
                    "created_at": row.created_at,
                }
                for row in tasks
            ],
        )
        files.append("tasks.json")

        counts = {
            "entries": len(entries),
            "entries_with_images": sum(
                1
                for entry, _ in entries
                if "imageBlock" in json.dumps(entry.document)
            ),
            "media_assets": len(assets),
            "media_files_included": stored,
            "accounts": len(accounts),
            "categories": len(categories),
            "transactions": len(transactions),
            "transfers": len(transfers),
            "budgets": len(budgets),
            "bills": len(bills),
            "recurring_rules": len(rules),
            "tasks": len(tasks),
        }
        _write_json(archive, "manifest.json", {"schema_version": SCHEMA_VERSION, "counts": counts})
        files.append("manifest.json")

        archive.writestr(
            README_NAME,
            (
                "Ifty — personal data export\n"
                "===========================\n\n"
                f"Generated: {_utcnow().isoformat()}\n"
                f"Archive schema version: {SCHEMA_VERSION}\n"
                f"Account: {user.email}\n\n"
                "What is inside:\n"
                "  profile.json             your account details (no password, no TOTP seed)\n"
                "  entries/                 one JSON per diary entry, with its block document\n"
                "  media/                   your images, plus manifest.json with checksums\n"
                "  finance/                 accounts, categories, transactions.csv,\n"
                "                           transfers.csv,\n"
                "                           budgets, bills and recurring rules\n"
                "  tasks.json               tasks and their categories\n"
                "  manifest.json            schema version and row counts\n\n"
                "This is a portable copy of your data, not a database backup. Money is\n"
                "written as decimal strings in BDT. Importing an archive is not supported\n"
                "in this version.\n\n"
                "Files in this archive:\n  " + "\n  ".join(files) + "\n"
            ),
        )


__all__ = [
    "SCHEMA_VERSION",
    "archive_path",
    "create_export",
    "download_token",
    "discard_file",
    "expire_job",
    "latest_recent",
    "link_expiry",
    "purge_expired",
    "purge_user",
    "to_out",
    "token_is_valid",
]
