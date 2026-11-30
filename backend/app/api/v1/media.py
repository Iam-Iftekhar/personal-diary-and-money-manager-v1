"""Image uploads and the bytes endpoint.

Ownership is checked on both sides: the upload stamps the caller's id on the
asset, and reading or deleting one filters on it, so a guessed UUID leaks
nothing.
"""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.api.deps import ReadyAuth, SessionDep, verify_csrf
from app.core.config import get_settings
from app.models import DiaryEntryMedia, MediaAsset
from app.schemas.diary import MediaAssetOut, MediaUploadOut
from app.services import audit
from app.services.images import MAX_UPLOAD_BYTES, ImageError, ImageInfo, inspect_image

router = APIRouter(prefix="/api/v1/media", tags=["media"])

MAX_FILES = 8


def _asset_out(asset: MediaAsset) -> MediaAssetOut:
    return MediaAssetOut(
        id=asset.id,
        mime=asset.mime,
        width=asset.width,
        height=asset.height,
        byte_size=asset.byte_size,
        original_name=asset.original_name,
    )


def _path_for(storage_key: str) -> Path:
    root = get_settings().media_root.resolve()
    path = (root / storage_key).resolve()
    if not path.is_relative_to(root):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="asset_missing")
    return path


@router.post(
    "/images",
    status_code=status.HTTP_201_CREATED,
    response_model=MediaUploadOut,
    dependencies=[Depends(verify_csrf)],
)
async def upload_images(
    request: Request,
    auth: ReadyAuth,
    db: SessionDep,
    files: Annotated[list[UploadFile], File()],
) -> MediaUploadOut:
    if not files:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="no_files")
    if len(files) > MAX_FILES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="too_many_files")

    # Validate the whole batch before writing anything: one rejected file must not
    # leave the earlier ones on disk with no row pointing at them.
    checked: list[tuple[UploadFile, bytes, ImageInfo]] = []
    for upload in files:
        data = await upload.read()
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="file_too_large"
            )
        try:
            checked.append((upload, data, inspect_image(data)))
        except ImageError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(error),
            ) from error

    root = get_settings().media_root.resolve()
    await asyncio.to_thread(root.mkdir, parents=True, exist_ok=True)

    assets: list[MediaAsset] = []
    for upload, data, info in checked:
        key = f"{auth.user.id}/{uuid.uuid4().hex}.{info.extension}"
        path = _path_for(key)
        await asyncio.to_thread(path.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(path.write_bytes, data)

        asset = MediaAsset(
            user_id=auth.user.id,
            purpose="entry_image",
            storage_key=key,
            mime=info.mime,
            byte_size=len(data),
            width=info.width,
            height=info.height,
            sha256=hashlib.sha256(data).hexdigest(),
            original_name=(upload.filename or "")[:255] or None,
        )
        db.add(asset)
        assets.append(asset)

    await db.flush()
    await audit.record(
        db,
        "media.uploaded",
        actor=auth.user,
        request=request,
        metadata={"count": len(assets)},
    )
    await db.commit()
    return MediaUploadOut(assets=[_asset_out(asset) for asset in assets])


@router.get("/{asset_id}")
async def read_image(asset_id: uuid.UUID, auth: ReadyAuth, db: SessionDep) -> FileResponse:
    asset = await db.scalar(
        select(MediaAsset).where(
            MediaAsset.id == asset_id, MediaAsset.user_id == auth.user.id
        )
    )
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="asset_not_found")

    path = _path_for(asset.storage_key)
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="asset_missing")

    return FileResponse(
        path,
        media_type=asset.mime,
        headers={
            "ETag": f'"{asset.sha256}"',
            "Cache-Control": "private, max-age=31536000, immutable",
        },
    )


@router.delete(
    "/{asset_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def delete_image(
    asset_id: uuid.UUID,
    request: Request,
    auth: ReadyAuth,
    db: SessionDep,
) -> None:
    asset = await db.scalar(
        select(MediaAsset).where(
            MediaAsset.id == asset_id, MediaAsset.user_id == auth.user.id
        )
    )
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="asset_not_found")

    referenced = await db.scalar(
        select(DiaryEntryMedia.entry_id).where(
            DiaryEntryMedia.asset_id == asset.id,
            DiaryEntryMedia.user_id == auth.user.id,
        )
    )
    if referenced is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="asset_in_use")

    path = _path_for(asset.storage_key)
    await audit.record(
        db,
        "media.deleted",
        actor=auth.user,
        target_type="media_asset",
        target_id=asset.id,
        request=request,
    )
    await db.delete(asset)
    await db.commit()
    if path.is_file():
        await asyncio.to_thread(path.unlink)
