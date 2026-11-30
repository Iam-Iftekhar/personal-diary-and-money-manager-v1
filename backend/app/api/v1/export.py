"""The caller's own data export: create, poll, download once, delete.

The rules, all enforced here rather than in the interface:

* creating one needs a fresh step-up (``reauth_required`` otherwise) and is
  limited to one per 24 hours;
* a download needs both the session and the signed token, the token expires in
  an hour, and the first successful download expires the job and deletes the
  archive;
* every lookup is scoped to the caller, so another person's job id is a 404.
"""

from __future__ import annotations

import datetime
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import Select, select
from starlette.background import BackgroundTask

from app.api.deps import ReadyAuth, ReadyFreshAuth, SessionDep, verify_csrf
from app.models import ExportJob
from app.schemas.export import ExportOut
from app.services import audit
from app.services import export as export_service

router = APIRouter(prefix="/api/v1/me/export", tags=["export"])

DAY_SECONDS = 24 * 3600


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def _retry_after(job: ExportJob) -> int:
    elapsed = (_utcnow() - job.created_at).total_seconds()
    return max(1, int(DAY_SECONDS - elapsed))


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ExportOut,
    dependencies=[Depends(verify_csrf)],
)
async def create_export(
    request: Request,
    auth: ReadyFreshAuth,
    db: SessionDep,
) -> ExportOut:
    recent = await export_service.latest_recent(db, auth.user.id)
    if recent is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="export_limit_reached",
            headers={"Retry-After": str(_retry_after(recent))},
        )

    try:
        job = await export_service.create_export(db, auth.user)
    except Exception as error:  # noqa: BLE001 - the failure is recorded on the job
        await audit.record(
            db,
            "account.export.failed",
            actor=auth.user,
            request=request,
            metadata={"reason": type(error).__name__[:64]},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="export_failed"
        ) from error

    await audit.record(
        db,
        "account.export.created",
        actor=auth.user,
        target_type="export",
        target_id=job.id,
        request=request,
        metadata={"bytes": job.byte_size},
    )
    await db.commit()
    return export_service.to_out(job)


@router.get("/{job_id}", response_model=ExportOut)
async def read_export(job_id: uuid.UUID, auth: ReadyAuth, db: SessionDep) -> ExportOut:
    job = await db.scalar(own_export(job_id, auth.user.id))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="export_not_found")
    return export_service.to_out(job)


@router.get("/{job_id}/download")
async def download_export(
    job_id: uuid.UUID,
    auth: ReadyAuth,
    db: SessionDep,
    token: str = Query(min_length=1, max_length=200),
) -> FileResponse:
    job = await db.scalar(own_export(job_id, auth.user.id))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="export_not_found")
    if job.status != "ready":
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="export_expired")
    if not export_service.token_is_valid(job, token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="invalid_download_token"
        )

    try:
        path = export_service.archive_path(job)
    except FileNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_410_GONE, detail="export_expired"
        ) from error
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="export_expired")

    return FileResponse(
        path,
        media_type="application/zip",
        filename=f"ifty-export-{job.created_at.date().isoformat()}.zip",
        headers={"Cache-Control": "no-store"},
        background=BackgroundTask(export_service.expire_job, job.id),
    )


@router.delete(
    "/{job_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def delete_export(
    job_id: uuid.UUID,
    request: Request,
    auth: ReadyFreshAuth,
    db: SessionDep,
) -> None:
    job = await db.scalar(own_export(job_id, auth.user.id))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="export_not_found")

    try:
        export_service.discard_file(export_service.archive_path(job))
    except FileNotFoundError:
        pass
    job.status = "expired"
    job.completed_at = _utcnow()
    await audit.record(
        db,
        "account.export.deleted",
        actor=auth.user,
        target_type="export",
        target_id=job.id,
        request=request,
    )
    await db.commit()


def own_export(job_id: uuid.UUID, user_id: uuid.UUID) -> Select[ExportJob]:
    """One statement, both keys: a foreign job id is indistinguishable from absent."""
    return select(ExportJob).where(ExportJob.id == job_id, ExportJob.user_id == user_id)


__all__ = ["router"]
