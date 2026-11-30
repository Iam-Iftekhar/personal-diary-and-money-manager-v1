"""The backup scripts, end to end, on scratch databases.

Three things the refactor must keep true: a backup writes a complete, checksummed
restore point; the drill restores it and compares row counts, totals and media;
and a missing dump fails the drill instead of passing an empty restore. The
scripts run exactly as an operator would; only APP_DB, DRILL_DB, BACKUP_DIR and
MEDIA_ROOT point at throwaway databases and a temporary directory.

Skipped when neither the host PostgreSQL tools nor the container are available,
so the rest of the suite still runs on a machine without a database server.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import psycopg
import pytest
from alembic import command
from sqlalchemy.engine import make_url

from support import TEST_DATABASE_URL, alembic_config, dsn, ensure_database

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"


def _scripts_can_run() -> bool:
    if shutil.which("pg_dump") and shutil.which("psql"):
        return True
    if not shutil.which("podman"):
        return False
    try:
        result = subprocess.run(
            [
                "podman",
                "exec",
                os.environ.get("PG_CONTAINER", "ifty-pg"),
                "pg_isready",
                "-U",
                os.environ.get("APP_DB_USER", "ifty"),
            ],
            capture_output=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


pytestmark = pytest.mark.skipif(
    not _scripts_can_run(),
    reason="backup scripts need pg_dump on PATH or a reachable PostgreSQL container",
)


def _drop(database: str) -> None:
    with psycopg.connect(dsn(make_url(TEST_DATABASE_URL), "postgres"), autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)')


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_script(script: str, *args: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPTS / script), *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
    )


@dataclass
class BackupRun:
    backup_dir: Path
    env: dict[str, str]
    manifest: Path
    dump: Path


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> Iterator[BackupRun]:
    tmp = tmp_path_factory.mktemp("backup-scripts")
    source = f"ifty_backup_test_{uuid.uuid4().hex[:8]}"
    drill = f"{source}_drill"
    ensure_database(source)
    source_url = make_url(TEST_DATABASE_URL).set(database=source)
    command.upgrade(
        alembic_config(source_url.render_as_string(hide_password=False)), "head"
    )

    media = tmp / "media"
    payload = b"backup-script-test-image"
    (media / "a").mkdir(parents=True)
    (media / "a" / "one.webp").write_bytes(payload)
    with psycopg.connect(dsn(source_url, source), autocommit=True) as conn:
        user_id = conn.execute(
            "INSERT INTO users (email, password_hash, display_name) "
            "VALUES ('backup@example.test', '$argon2id$test', 'Backup') RETURNING id"
        ).fetchone()[0]
        account_id = conn.execute(
            "INSERT INTO accounts (user_id, name, kind) "
            "VALUES (%s, 'Cash', 'cash') RETURNING id",
            (user_id,),
        ).fetchone()[0]
        category_id = conn.execute(
            "INSERT INTO categories (user_id, name, kind) "
            "VALUES (%s, 'Food', 'expense') RETURNING id",
            (user_id,),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO transactions "
            "(user_id, account_id, category_id, kind, amount, occurred_on, description) "
            "VALUES (%s, %s, %s, 'expense', 12.50, '2026-11-30', 'Lunch')",
            (user_id, account_id, category_id),
        )
        conn.execute(
            "INSERT INTO media_assets "
            "(user_id, storage_key, mime, byte_size, width, height, sha256) "
            "VALUES (%s, 'a/one.webp', 'image/webp', %s, 1, 1, %s)",
            (user_id, len(payload), hashlib.sha256(payload).hexdigest()),
        )

    backup_dir = tmp / "backups"
    env = {**os.environ}
    env.pop("BACKUP_AGE_RECIPIENT", None)
    env.update(
        APP_DB=source,
        APP_DB_USER=source_url.username or "ifty",
        PGPASSWORD=source_url.password or "",
        PG_CONTAINER=os.environ.get("PG_CONTAINER", "ifty-pg"),
        PG_HOST=source_url.host or "127.0.0.1",
        PG_PORT=str(source_url.port or 5432),
        DRILL_DB=drill,
        BACKUP_DIR=str(backup_dir),
        MEDIA_ROOT=str(media),
        MIN_FREE_MB="0",
        KEEP="0",
    )

    backed_up = _run_script("backup.sh", env=env)
    assert backed_up.returncode == 0, backed_up.stderr
    manifest = backup_dir / "restore-point.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    try:
        yield BackupRun(
            backup_dir=backup_dir,
            env=env,
            manifest=manifest,
            dump=backup_dir / data["dump"],
        )
    finally:
        _drop(drill)
        _drop(source)


def test_a_backup_writes_a_complete_restore_point(run: BackupRun) -> None:
    manifest = json.loads(run.manifest.read_text(encoding="utf-8"))

    assert run.dump.is_file()
    assert _sha256(run.dump) == manifest["dump_sha256"]
    media = run.backup_dir / manifest["media"]
    assert media.is_file()
    assert _sha256(media) == manifest["media_sha256"]

    # The canonical manifest is a copy of this backup's own manifest, so an
    # archived restore point can still be verified after the daily is pruned.
    per_backup = next(run.backup_dir.glob("restore-point-*.json"))
    assert per_backup.read_text(encoding="utf-8") == run.manifest.read_text(encoding="utf-8")

    assert manifest["row_counts"]["users"] == 1
    assert manifest["row_counts"]["transactions"] == 1
    assert manifest["media_manifest_sha256"] != "empty"
    # Exact scale, not a JSON float: this is what the ::text totals protect.
    assert manifest["finance_totals"] == {
        "income": "0",
        "expense": "12.50",
        "transfers": "0",
    }
    assert run.dump.stat().st_mode & 0o777 == 0o600


def test_the_drill_restores_and_verifies(run: BackupRun) -> None:
    drilled = _run_script("restore-drill.sh", env=run.env)

    assert drilled.returncode == 0, drilled.stderr
    report = json.loads((run.backup_dir / "restore-drill.json").read_text(encoding="utf-8"))
    assert report["status"] == "passed"
    assert report["backup"] == run.dump.name
    assert report["tables_checked"] == 20
    assert "media files verified: 1" in drilled.stdout
    assert "DRILL PASSED" in drilled.stderr


def test_a_second_run_is_refused_while_the_lock_is_held(run: BackupRun) -> None:
    # The timer and a manual run share one lock, so neither can race the other.
    lock_path = run.backup_dir / ".ifty-backup.lock"
    with lock_path.open("a") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        backup = _run_script("backup.sh", env=run.env)
        drill = _run_script("restore-drill.sh", env=run.env)

    assert backup.returncode != 0, backup.stderr
    assert "another backup or restore drill is already running" in backup.stderr
    assert drill.returncode != 0, drill.stderr
    assert "another backup or restore drill is already running" in drill.stderr


def test_a_missing_dump_fails_the_drill(run: BackupRun, tmp_path: Path) -> None:
    # A copy in its own directory names the dump without it being there. The
    # filename is not evidence of a backup.
    manifest_dir = tmp_path / "missing"
    manifest_dir.mkdir()
    copied = manifest_dir / "restore-point.json"
    copied.write_text(run.manifest.read_text(encoding="utf-8"), encoding="utf-8")

    drilled = _run_script("restore-drill.sh", str(copied), env=run.env)

    assert drilled.returncode == 2, drilled.stderr
    report = json.loads((manifest_dir / "restore-drill.json").read_text(encoding="utf-8"))
    assert report["status"] == "failed"
    assert "missing dump file" in report["reason"]
    assert "DRILL FAILED" in drilled.stderr
