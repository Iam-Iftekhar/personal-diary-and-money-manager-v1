"""The diary document format, enforced on the server.

The editor's schema is the storage format, so the server mirrors it exactly:
unknown node types and marks are dropped rather than stored, links are limited to
http/https/mailto, and image nodes may only reference assets the caller owns.
A client-crafted payload therefore cannot smuggle HTML, a script URL or another
tenant's image into an entry.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DiaryEntry, DiaryEntryMedia, DiaryEntryTag, Tag
from app.schemas.diary import EntrySummaryOut, TagOut

SCHEMA_VERSION = 1
MAX_NODES = 4000
MAX_TEXT_LENGTH = 300_000
MAX_DEPTH = 12
MAX_CAPTION = 280
MAX_DESCRIPTION = 500
MAX_EXCERPT = 260

BLOCK_NODES = {
    "paragraph",
    "heading",
    "bulletList",
    "orderedList",
    "listItem",
    "blockquote",
    "codeBlock",
    "horizontalRule",
    "imageBlock",
}
INLINE_NODES = {"text", "hardBreak"}
ALLOWED_MARKS = {"bold", "italic", "underline", "strike", "link", "code", "highlight"}
LINK_SCHEMES = {"http", "https", "mailto"}
ALIGNMENTS = {"left", "center", "full"}


class DocumentError(ValueError):
    """The document cannot be stored as sent."""


@dataclass(slots=True)
class DocumentPayload:
    document: dict[str, Any]
    text: str
    word_count: int
    asset_ids: set[uuid.UUID] = field(default_factory=set)


def empty_document() -> dict[str, Any]:
    return {
        "type": "doc",
        "schemaVersion": SCHEMA_VERSION,
        "content": [{"type": "paragraph"}],
    }


def collect_asset_ids(raw: Any) -> set[uuid.UUID]:
    """Read every image node's assetId without trusting the rest of the document."""
    found: set[uuid.UUID] = set()

    def walk(value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                walk(item)
            return
        if not isinstance(value, dict):
            return
        if value.get("type") == "imageBlock":
            attrs = value.get("attrs")
            if isinstance(attrs, dict):
                identifier = attrs.get("assetId")
                if isinstance(identifier, str):
                    try:
                        found.add(uuid.UUID(identifier))
                    except ValueError:
                        pass
        content = value.get("content")
        if isinstance(content, list):
            walk(content)

    walk(raw)
    return found


def is_empty_document(document: dict[str, Any]) -> bool:
    """True for a page with no text and no images, which is not worth keeping."""
    content = document.get("content")
    if not isinstance(content, list) or not content:
        return True
    for node in content:
        if not isinstance(node, dict) or node.get("type") != "paragraph":
            return False
        if node.get("content"):
            return False
    return True


def _text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


def _int(value: Any, default: int, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return max(low, min(high, int(value)))


def _sanitise_marks(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    marks: list[dict[str, Any]] = []
    seen: set[str] = set()
    for mark in raw:
        if not isinstance(mark, dict):
            continue
        kind = mark.get("type")
        if not isinstance(kind, str) or kind not in ALLOWED_MARKS or kind in seen:
            continue
        if kind == "link":
            attrs = mark.get("attrs")
            href = _text(attrs.get("href") if isinstance(attrs, dict) else None, 2048)
            split = urlsplit(href)
            if split.scheme.lower() not in LINK_SCHEMES or not href:
                continue
            marks.append({"type": "link", "attrs": {"href": href}})
        elif kind == "highlight":
            attrs = mark.get("attrs")
            color = _text(attrs.get("color") if isinstance(attrs, dict) else None, 16)
            if color.startswith("#") and len(color) in (4, 7):
                marks.append({"type": "highlight", "attrs": {"color": color}})
            else:
                marks.append({"type": "highlight"})
        else:
            marks.append({"type": kind})
        seen.add(kind)
    return marks


def _sanitise_text(raw: dict[str, Any], state: dict[str, Any]) -> dict[str, Any] | None:
    value = raw.get("text")
    if not isinstance(value, str) or not value:
        return None
    if state["text_length"] + len(value) > MAX_TEXT_LENGTH:
        raise DocumentError("document_too_large")
    state["text_length"] += len(value)
    allowed = _sanitise_marks(raw.get("marks"))
    node: dict[str, Any] = {"type": "text", "text": value}
    if allowed:
        node["marks"] = allowed
    return node


def _sanitise_inline(raw: Any, state: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        state["nodes"] += 1
        if state["nodes"] > MAX_NODES:
            raise DocumentError("document_too_large")
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        if kind == "text":
            node = _sanitise_text(item, state)
            if node is not None:
                out.append(node)
        elif kind == "hardBreak":
            out.append({"type": "hardBreak"})
    return out


def _sanitise_image(raw: dict[str, Any], owned_assets: set[uuid.UUID]) -> dict[str, Any] | None:
    attrs = raw.get("attrs")
    if not isinstance(attrs, dict):
        return None
    identifier = attrs.get("assetId")
    if not isinstance(identifier, str):
        return None
    try:
        asset_id = uuid.UUID(identifier)
    except ValueError:
        return None
    if asset_id not in owned_assets:
        return None
    align = attrs.get("align")
    return {
        "type": "imageBlock",
        "attrs": {
            "assetId": str(asset_id),
            "widthPct": _int(attrs.get("widthPct"), 100, 25, 100),
            "align": align if align in ALIGNMENTS else "center",
            "caption": _text(attrs.get("caption"), MAX_CAPTION),
            "description": _text(attrs.get("description"), MAX_DESCRIPTION),
        },
    }


def _sanitise_block(
    raw: Any,
    *,
    state: dict[str, Any],
    owned_assets: set[uuid.UUID],
    depth: int,
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    if depth > MAX_DEPTH:
        raise DocumentError("document_too_deep")

    kind = raw.get("type")
    if not isinstance(kind, str):
        return None
    if kind not in BLOCK_NODES:
        return None

    if kind == "horizontalRule":
        return {"type": "horizontalRule"}
    if kind == "imageBlock":
        return _sanitise_image(raw, owned_assets)

    if kind == "heading":
        attrs = raw.get("attrs")
        level = attrs.get("level") if isinstance(attrs, dict) else None
        node: dict[str, Any] = {
            "type": "heading",
            "attrs": {"level": _int(level, 1, 1, 3)},
        }
        node["content"] = _sanitise_inline(raw.get("content"), state)
        return node

    if kind == "codeBlock":
        attrs = raw.get("attrs")
        language = attrs.get("language") if isinstance(attrs, dict) else None
        cleaned = _text(language, 32)
        node = {"type": "codeBlock", "attrs": {"language": cleaned} if cleaned else {}}
        # Code blocks hold text only: marks are not part of that schema.
        content: list[dict[str, Any]] = []
        raw_content = raw.get("content")
        if isinstance(raw_content, list):
            for item in raw_content:
                if isinstance(item, dict) and isinstance(item.get("text"), str):
                    value = item["text"]
                    if state["text_length"] + len(value) > MAX_TEXT_LENGTH:
                        raise DocumentError("document_too_large")
                    state["text_length"] += len(value)
                    if value:
                        content.append({"type": "text", "text": value})
        node["content"] = content
        return node

    if kind in {"paragraph", "blockquote"}:
        node = {"type": kind, "content": _sanitise_inline(raw.get("content"), state)}
        return node

    if kind in {"bulletList", "orderedList"}:
        items: list[dict[str, Any]] = []
        raw_content = raw.get("content")
        if isinstance(raw_content, list):
            for item in raw_content:
                state["nodes"] += 1
                if state["nodes"] > MAX_NODES:
                    raise DocumentError("document_too_large")
                if not isinstance(item, dict) or item.get("type") != "listItem":
                    continue
                children: list[dict[str, Any]] = []
                item_content = item.get("content")
                if isinstance(item_content, list):
                    for child in item_content:
                        nested = _sanitise_block(
                            child,
                            state=state,
                            owned_assets=owned_assets,
                            depth=depth + 1,
                        )
                        if nested is not None:
                            children.append(nested)
                items.append({"type": "listItem", "content": children})
        node = {"type": kind, "content": items}
        if kind == "orderedList":
            attrs = raw.get("attrs")
            start = attrs.get("start") if isinstance(attrs, dict) else None
            node["attrs"] = {"start": _int(start, 1, 1, 9999)}
        return node

    return None


def sanitise_document(
    raw: Any, *, owned_assets: set[uuid.UUID] | None = None
) -> DocumentPayload:
    """Return the storable document plus its search text and word count."""
    if not isinstance(raw, dict):
        raise DocumentError("invalid_document")
    if raw.get("type") != "doc":
        raise DocumentError("invalid_document")
    content = raw.get("content")
    if content is not None and not isinstance(content, list):
        raise DocumentError("invalid_document")

    state: dict[str, Any] = {"nodes": 0, "text_length": 0}
    blocks: list[dict[str, Any]] = []
    for item in content or []:
        state["nodes"] += 1
        if state["nodes"] > MAX_NODES:
            raise DocumentError("document_too_large")
        block = _sanitise_block(
            item, state=state, owned_assets=owned_assets or set(), depth=1
        )
        if block is not None:
            blocks.append(block)

    if not blocks:
        blocks = [{"type": "paragraph"}]

    document = {
        "type": "doc",
        "schemaVersion": SCHEMA_VERSION,
        "content": blocks,
    }
    text = _extract_text(blocks)
    return DocumentPayload(
        document=document,
        text=text,
        word_count=len(text.split()),
        asset_ids=collect_asset_ids(document),
    )


def _extract_text(blocks: list[dict[str, Any]]) -> str:
    lines: list[str] = []

    def walk(node: dict[str, Any]) -> None:
        kind = node.get("type")
        if kind == "text":
            value = node.get("text")
            if isinstance(value, str):
                lines.append(value)
            return
        if kind == "imageBlock":
            attrs = node.get("attrs")
            if isinstance(attrs, dict):
                for key in ("caption", "description"):
                    value = attrs.get(key)
                    if isinstance(value, str) and value:
                        lines.append(value)
            return
        content = node.get("content")
        if isinstance(content, list):
            for child in content:
                if isinstance(child, dict):
                    walk(child)
        if kind in {"paragraph", "heading", "listItem", "blockquote", "codeBlock"}:
            lines.append("\n")

    for block in blocks:
        walk(block)
        lines.append("\n")

    text = "".join(lines)
    return " ".join(text.split())[:MAX_TEXT_LENGTH]


def excerpt_for(text: str) -> str:
    if len(text) <= MAX_EXCERPT:
        return text
    cut = text[:MAX_EXCERPT]
    space = cut.rfind(" ")
    return (cut[:space] if space > 40 else cut).rstrip() + "…"


def entry_summary(entry: DiaryEntry, tags: list[Tag]) -> EntrySummaryOut:
    """The list shape of an entry, shared by the diary and the dashboard."""
    return EntrySummaryOut(
        id=entry.id,
        title=entry.title,
        entry_date=entry.entry_date,
        status=entry.status,
        is_pinned=entry.is_pinned,
        is_archived=entry.is_archived,
        word_count=entry.word_count,
        version=entry.version,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
        excerpt=excerpt_for(entry.content_text),
        tags=[TagOut(id=tag.id, name=tag.name, color=tag.color) for tag in tags],
    )


async def tags_by_entry(
    db: AsyncSession, user_id: uuid.UUID, entry_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[Tag]]:
    """Tags for a page of entries in one query, in one place."""
    result: dict[uuid.UUID, list[Tag]] = {entry_id: [] for entry_id in entry_ids}
    if not entry_ids:
        return result
    rows = await db.execute(
        select(DiaryEntryTag.entry_id, Tag)
        .join(Tag, Tag.id == DiaryEntryTag.tag_id)
        .where(
            DiaryEntryTag.user_id == user_id,
            DiaryEntryTag.entry_id.in_(entry_ids),
        )
        .order_by(Tag.name)
    )
    for entry_id, tag in rows.all():
        result[entry_id].append(tag)
    return result


async def replace_media_links(
    db: AsyncSession, *, entry_id: uuid.UUID, user_id: uuid.UUID, asset_ids: set[uuid.UUID]
) -> None:
    """Rewrite ``diary_entry_media`` from the document's image nodes."""
    await db.execute(
        delete(DiaryEntryMedia).where(
            DiaryEntryMedia.entry_id == entry_id,
            DiaryEntryMedia.user_id == user_id,
        )
    )
    for asset_id in sorted(asset_ids):
        db.add(DiaryEntryMedia(entry_id=entry_id, asset_id=asset_id, user_id=user_id))
