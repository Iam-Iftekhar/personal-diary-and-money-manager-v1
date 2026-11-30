"""Diary entries, tags, calendar and version history."""

from __future__ import annotations

import base64
import binascii
import datetime
import uuid
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import delete, exists, func, select, text, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ReadyAuth, SessionDep, utcnow, verify_csrf
from app.models import (
    DiaryEntry,
    DiaryEntryTag,
    DiaryEntryVersion,
    MediaAsset,
    Tag,
)
from app.schemas.diary import (
    CalendarDayOut,
    CalendarOut,
    EntryCreateIn,
    EntryListOut,
    EntryOut,
    EntryPatchIn,
    TagIn,
    TagOut,
    TagPatchIn,
    TagWithCountOut,
    VersionListOut,
    VersionOut,
    VersionSummaryOut,
)
from app.services import audit
from app.services.diary import (
    DocumentError,
    DocumentPayload,
    collect_asset_ids,
    empty_document,
    entry_summary,
    is_empty_document,
    replace_media_links,
    sanitise_document,
    tags_by_entry,
)

router = APIRouter(prefix="/api/v1/diary", tags=["diary"])

PAGE_DEFAULT = 20
PAGE_MAX = 100
VERSION_CAP = 20
SNAPSHOT_INTERVAL = datetime.timedelta(minutes=5)


def _local_today(timezone: str) -> datetime.date:
    try:
        return datetime.datetime.now(ZoneInfo(timezone)).date()
    except (KeyError, ValueError):
        return datetime.datetime.now(datetime.UTC).date()


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="entry_not_found")


async def _load_entry(db: AsyncSession, user_id: uuid.UUID, entry_id: uuid.UUID) -> DiaryEntry:
    entry = await db.scalar(
        select(DiaryEntry).where(DiaryEntry.id == entry_id, DiaryEntry.user_id == user_id)
    )
    if entry is None:
        raise _not_found()
    return entry


async def _owned_assets(
    db: AsyncSession, user_id: uuid.UUID, asset_ids: set[uuid.UUID]
) -> set[uuid.UUID]:
    if not asset_ids:
        return set()
    rows = await db.scalars(
        select(MediaAsset.id).where(
            MediaAsset.user_id == user_id,
            MediaAsset.id.in_(asset_ids),
            MediaAsset.purpose == "entry_image",
        )
    )
    return set(rows.all())


async def _sanitise(
    db: AsyncSession, user_id: uuid.UUID, raw: Any
) -> DocumentPayload:
    owned = await _owned_assets(db, user_id, collect_asset_ids(raw))
    try:
        return sanitise_document(raw, owned_assets=owned)
    except DocumentError as error:
        detail = str(error) or "invalid_document"
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail
        ) from error


async def _load_tags(
    db: AsyncSession, user_id: uuid.UUID, tag_ids: list[uuid.UUID]
) -> list[Tag]:
    wanted = set(tag_ids)
    if not wanted:
        return []
    rows = list(
        await db.scalars(select(Tag).where(Tag.user_id == user_id, Tag.id.in_(wanted)))
    )
    if len(rows) != len(wanted):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="invalid_tag"
        )
    return rows


async def _entry_out(db: AsyncSession, entry: DiaryEntry) -> EntryOut:
    tags = await tags_by_entry(db, entry.user_id, [entry.id])
    summary = entry_summary(entry, tags.get(entry.id, []))
    return EntryOut(**summary.model_dump(), document=entry.document)


async def _tag_ids_for(db: AsyncSession, entry: DiaryEntry) -> set[uuid.UUID]:
    rows = await db.scalars(
        select(DiaryEntryTag.tag_id).where(
            DiaryEntryTag.entry_id == entry.id, DiaryEntryTag.user_id == entry.user_id
        )
    )
    return set(rows.all())


async def _replace_tags(
    db: AsyncSession, entry: DiaryEntry, tags: list[Tag]
) -> None:
    await db.execute(
        delete(DiaryEntryTag).where(
            DiaryEntryTag.entry_id == entry.id, DiaryEntryTag.user_id == entry.user_id
        )
    )
    for tag in tags:
        db.add(DiaryEntryTag(entry_id=entry.id, tag_id=tag.id, user_id=entry.user_id))


async def _snapshot(
    db: AsyncSession, entry: DiaryEntry, *, force: bool = False
) -> None:
    """Keep the document this save replaces, at most once per interval.

    Autosave runs every couple of seconds, so one row per save would fill the
    twenty-row history with keystrokes. A draft is kept when no draft is younger
    than ``SNAPSHOT_INTERVAL``, and never when the draft it replaces is empty:
    every new entry would otherwise open its history with a blank page. ``force``
    covers restore, which is deliberate and must itself be undoable.
    """
    if not force:
        if is_empty_document(entry.document):
            return
        # The database stamped the existing rows, so it decides when they age out.
        recent = await db.scalar(
            select(
                exists().where(
                    DiaryEntryVersion.entry_id == entry.id,
                    DiaryEntryVersion.created_at > func.now() - SNAPSHOT_INTERVAL,
                )
            )
        )
        if recent:
            return

    db.add(
        DiaryEntryVersion(
            entry_id=entry.id,
            user_id=entry.user_id,
            version=entry.version,
            title=entry.title,
            document=entry.document,
            created_by_user_id=entry.user_id,
        )
    )
    await db.flush()
    stale = list(
        await db.scalars(
            select(DiaryEntryVersion.id)
            .where(DiaryEntryVersion.entry_id == entry.id)
            .order_by(DiaryEntryVersion.version.desc())
            .offset(VERSION_CAP)
        )
    )
    if stale:
        await db.execute(delete(DiaryEntryVersion).where(DiaryEntryVersion.id.in_(stale)))


def _encode_cursor(entry: DiaryEntry) -> str:
    raw = f"{1 if entry.is_pinned else 0}|{entry.entry_date.isoformat()}|{entry.id}"
    return base64.urlsafe_b64encode(raw.encode("ascii")).decode("ascii")


def _decode_cursor(cursor: str) -> tuple[bool, datetime.date, uuid.UUID]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii")).decode("ascii")
        pinned, day, identifier = raw.split("|")
        return pinned == "1", datetime.date.fromisoformat(day), uuid.UUID(identifier)
    except (ValueError, UnicodeDecodeError, binascii.Error) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="invalid_cursor"
        ) from error


@router.get("/entries", response_model=EntryListOut)
async def list_entries(
    auth: ReadyAuth,
    db: SessionDep,
    q: Annotated[str | None, Query(max_length=200)] = None,
    from_date: Annotated[datetime.date | None, Query(alias="from")] = None,
    to_date: Annotated[datetime.date | None, Query(alias="to")] = None,
    tag: uuid.UUID | None = None,
    pinned: bool | None = None,
    archived: bool = False,
    entry_status: Annotated[
        str | None, Query(alias="status", pattern="^(draft|published)$")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=PAGE_MAX)] = PAGE_DEFAULT,
    cursor: str | None = None,
) -> EntryListOut:
    conditions: list[Any] = [
        DiaryEntry.user_id == auth.user.id,
        DiaryEntry.is_archived == archived,
    ]
    if from_date is not None:
        conditions.append(DiaryEntry.entry_date >= from_date)
    if to_date is not None:
        conditions.append(DiaryEntry.entry_date <= to_date)
    if pinned is not None:
        conditions.append(DiaryEntry.is_pinned == pinned)
    if entry_status is not None:
        conditions.append(DiaryEntry.status == entry_status)
    if tag is not None:
        conditions.append(
            DiaryEntry.id.in_(
                select(DiaryEntryTag.entry_id).where(
                    DiaryEntryTag.user_id == auth.user.id, DiaryEntryTag.tag_id == tag
                )
            )
        )
    if q:
        conditions.append(
            text(
                "diary_entries.tsv @@ websearch_to_tsquery('simple', :q)"
            ).bindparams(q=q)
        )
    if cursor:
        pinned_at, day_at, id_at = _decode_cursor(cursor)
        conditions.append(DiaryEntry.is_pinned == pinned_at)
        conditions.append(
            tuple_(DiaryEntry.entry_date, DiaryEntry.id) < tuple_(day_at, id_at)
        )

    rows = list(
        await db.scalars(
            select(DiaryEntry)
            .where(*conditions)
            .order_by(
                DiaryEntry.is_pinned.desc(),
                DiaryEntry.entry_date.desc(),
                DiaryEntry.id.desc(),
            )
            .limit(limit + 1)
        )
    )
    has_more = len(rows) > limit
    page = rows[:limit]
    tags = await tags_by_entry(db, auth.user.id, [entry.id for entry in page])
    return EntryListOut(
        items=[entry_summary(entry, tags.get(entry.id, [])) for entry in page],
        next_cursor=_encode_cursor(page[-1]) if has_more and page else None,
    )


@router.post(
    "/entries",
    status_code=status.HTTP_201_CREATED,
    response_model=EntryOut,
    dependencies=[Depends(verify_csrf)],
)
async def create_entry(
    payload: EntryCreateIn,
    request: Request,
    auth: ReadyAuth,
    db: SessionDep,
) -> EntryOut:
    document = await _sanitise(db, auth.user.id, payload.document or empty_document())
    tags = await _load_tags(db, auth.user.id, payload.tag_ids)

    entry = DiaryEntry(
        user_id=auth.user.id,
        title=payload.title,
        entry_date=payload.entry_date or _local_today(auth.user.timezone),
        document=document.document,
        content_text=document.text,
        word_count=document.word_count,
        status=payload.status,
        is_pinned=payload.is_pinned,
        is_archived=payload.is_archived,
        version=1,
    )
    db.add(entry)
    await db.flush()
    await _replace_tags(db, entry, tags)
    await replace_media_links(
        db, entry_id=entry.id, user_id=entry.user_id, asset_ids=document.asset_ids
    )
    await audit.record(
        db,
        "diary.entry.created",
        actor=auth.user,
        target_type="diary_entry",
        target_id=entry.id,
        request=request,
    )
    await db.commit()
    return await _entry_out(db, entry)


@router.get("/entries/{entry_id}", response_model=EntryOut)
async def read_entry(entry_id: uuid.UUID, auth: ReadyAuth, db: SessionDep) -> EntryOut:
    entry = await _load_entry(db, auth.user.id, entry_id)
    return await _entry_out(db, entry)


@router.patch(
    "/entries/{entry_id}",
    response_model=EntryOut,
    dependencies=[Depends(verify_csrf)],
)
async def update_entry(
    entry_id: uuid.UUID,
    payload: EntryPatchIn,
    request: Request,
    auth: ReadyAuth,
    db: SessionDep,
) -> EntryOut:
    entry = await _load_entry(db, auth.user.id, entry_id)
    fields = payload.model_fields_set

    if payload.version is not None and payload.version != entry.version:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="version_conflict")
    if "document" in fields and payload.document is not None and payload.version is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="version_required")

    metadata_changed = False
    document_changed = False

    for name in ("title", "entry_date", "status", "is_pinned", "is_archived"):
        value = getattr(payload, name)
        if name in fields and value is not None and value != getattr(entry, name):
            setattr(entry, name, value)
            metadata_changed = True

    if "tag_ids" in fields and payload.tag_ids is not None:
        # The editor sends its tags with every autosave, so compare first: an
        # unchanged set must not delete and reinsert links or write an audit row.
        if set(payload.tag_ids) != await _tag_ids_for(db, entry):
            tags = await _load_tags(db, auth.user.id, payload.tag_ids)
            await _replace_tags(db, entry, tags)
            metadata_changed = True

    if "document" in fields and payload.document is not None:
        document = await _sanitise(db, auth.user.id, payload.document)
        if document.document != entry.document:
            await _snapshot(db, entry)
            entry.document = document.document
            entry.content_text = document.text
            entry.word_count = document.word_count
            entry.version += 1
            document_changed = True
            await replace_media_links(
                db,
                entry_id=entry.id,
                user_id=entry.user_id,
                asset_ids=document.asset_ids,
            )

    if metadata_changed or document_changed:
        await audit.record(
            db,
            "diary.entry.updated",
            actor=auth.user,
            target_type="diary_entry",
            target_id=entry.id,
            request=request,
            metadata={
                "metadata": metadata_changed,
                "document": document_changed,
                "version": entry.version,
            },
        )
    await db.commit()
    return await _entry_out(db, entry)


@router.delete(
    "/entries/{entry_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def delete_entry(
    entry_id: uuid.UUID,
    request: Request,
    auth: ReadyAuth,
    db: SessionDep,
) -> None:
    entry = await _load_entry(db, auth.user.id, entry_id)
    await audit.record(
        db,
        "diary.entry.deleted",
        actor=auth.user,
        target_type="diary_entry",
        target_id=entry.id,
        request=request,
    )
    await db.delete(entry)
    await db.commit()


@router.get("/entries/{entry_id}/versions", response_model=VersionListOut)
async def list_versions(
    entry_id: uuid.UUID, auth: ReadyAuth, db: SessionDep
) -> VersionListOut:
    await _load_entry(db, auth.user.id, entry_id)
    rows = await db.scalars(
        select(DiaryEntryVersion)
        .where(
            DiaryEntryVersion.entry_id == entry_id,
            DiaryEntryVersion.user_id == auth.user.id,
        )
        .order_by(DiaryEntryVersion.version.desc())
        .limit(VERSION_CAP)
    )
    return VersionListOut(
        versions=[
            VersionSummaryOut(version=row.version, title=row.title, created_at=row.created_at)
            for row in rows
        ]
    )


@router.get("/entries/{entry_id}/versions/{version}", response_model=VersionOut)
async def read_version(
    entry_id: uuid.UUID, version: int, auth: ReadyAuth, db: SessionDep
) -> VersionOut:
    await _load_entry(db, auth.user.id, entry_id)
    row = await db.scalar(
        select(DiaryEntryVersion).where(
            DiaryEntryVersion.entry_id == entry_id,
            DiaryEntryVersion.user_id == auth.user.id,
            DiaryEntryVersion.version == version,
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="version_not_found")
    return VersionOut(
        version=row.version,
        title=row.title,
        document=row.document,
        created_at=row.created_at,
    )


@router.post(
    "/entries/{entry_id}/versions/{version}/restore",
    response_model=EntryOut,
    dependencies=[Depends(verify_csrf)],
)
async def restore_version(
    entry_id: uuid.UUID,
    version: int,
    request: Request,
    auth: ReadyAuth,
    db: SessionDep,
) -> EntryOut:
    entry = await _load_entry(db, auth.user.id, entry_id)
    row = await db.scalar(
        select(DiaryEntryVersion).where(
            DiaryEntryVersion.entry_id == entry_id,
            DiaryEntryVersion.user_id == auth.user.id,
            DiaryEntryVersion.version == version,
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="version_not_found")

    document = await _sanitise(db, auth.user.id, row.document)
    await _snapshot(db, entry, force=True)
    entry.document = document.document
    entry.content_text = document.text
    entry.word_count = document.word_count
    entry.version += 1
    await replace_media_links(
        db, entry_id=entry.id, user_id=entry.user_id, asset_ids=document.asset_ids
    )
    await audit.record(
        db,
        "diary.entry.restored",
        actor=auth.user,
        target_type="diary_entry",
        target_id=entry.id,
        request=request,
        metadata={"restored_version": version, "version": entry.version},
    )
    await db.commit()
    return await _entry_out(db, entry)


@router.get("/calendar", response_model=CalendarOut)
async def calendar(
    auth: ReadyAuth,
    db: SessionDep,
    month: str | None = None,
) -> CalendarOut:
    month = month or utcnow().strftime("%Y-%m")
    try:
        start = datetime.datetime.strptime(month, "%Y-%m").date()
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="invalid_month"
        ) from error
    end = datetime.date(start.year + (1 if start.month == 12 else 0), start.month % 12 + 1, 1)

    rows = await db.execute(
        select(DiaryEntry.entry_date, func.count())
        .where(
            DiaryEntry.user_id == auth.user.id,
            DiaryEntry.is_archived.is_(False),
            DiaryEntry.entry_date >= start,
            DiaryEntry.entry_date < end,
        )
        .group_by(DiaryEntry.entry_date)
        .order_by(DiaryEntry.entry_date)
    )
    return CalendarOut(
        month=month,
        days=[CalendarDayOut(date=day, count=count) for day, count in rows.all()],
    )


@router.get("/tags", response_model=list[TagWithCountOut])
async def list_tags(auth: ReadyAuth, db: SessionDep) -> list[TagWithCountOut]:
    rows = await db.execute(
        select(Tag, func.count(DiaryEntryTag.entry_id))
        .outerjoin(
            DiaryEntryTag,
            (DiaryEntryTag.tag_id == Tag.id) & (DiaryEntryTag.user_id == auth.user.id),
        )
        .where(Tag.user_id == auth.user.id)
        .group_by(Tag.id)
        .order_by(Tag.name)
    )
    return [
        TagWithCountOut(id=tag.id, name=tag.name, color=tag.color, entry_count=count)
        for tag, count in rows.all()
    ]


@router.post(
    "/tags",
    status_code=status.HTTP_201_CREATED,
    response_model=TagOut,
    dependencies=[Depends(verify_csrf)],
)
async def create_tag(payload: TagIn, auth: ReadyAuth, db: SessionDep) -> Tag:
    tag = Tag(user_id=auth.user.id, name=payload.name, color=payload.color)
    db.add(tag)
    try:
        await db.commit()
    except IntegrityError as error:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="tag_exists") from error
    return tag


@router.patch(
    "/tags/{tag_id}",
    response_model=TagOut,
    dependencies=[Depends(verify_csrf)],
)
async def update_tag(
    tag_id: uuid.UUID, payload: TagPatchIn, auth: ReadyAuth, db: SessionDep
) -> Tag:
    tag = await db.scalar(select(Tag).where(Tag.id == tag_id, Tag.user_id == auth.user.id))
    if tag is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="tag_not_found")

    if payload.name is not None:
        tag.name = payload.name
    if "color" in payload.model_fields_set:
        tag.color = payload.color
    try:
        await db.commit()
    except IntegrityError as error:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="tag_exists") from error
    return tag


@router.delete(
    "/tags/{tag_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def delete_tag(tag_id: uuid.UUID, auth: ReadyAuth, db: SessionDep) -> None:
    tag = await db.scalar(select(Tag).where(Tag.id == tag_id, Tag.user_id == auth.user.id))
    if tag is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="tag_not_found")
    await db.delete(tag)
    await db.commit()
