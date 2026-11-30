"""Image sniffing and dimensions without a native imaging dependency.

Only four formats are accepted, identified by their magic bytes rather than by
the client's declared content type or file name. Dimensions are read from the
headers; the bytes are stored unchanged, so this is not an image re-encoder.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp", "image/gif"}

EXTENSIONS = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
}


class ImageError(ValueError):
    pass


@dataclass(slots=True)
class ImageInfo:
    mime: str
    width: int
    height: int

    @property
    def extension(self) -> str:
        return EXTENSIONS[self.mime]


def _png(data: bytes) -> tuple[int, int] | None:
    if len(data) < 24:
        return None
    width, height = struct.unpack(">II", data[16:24])
    return (width, height) if width and height else None


def _gif(data: bytes) -> tuple[int, int] | None:
    if len(data) < 10:
        return None
    width, height = struct.unpack("<HH", data[6:10])
    return (width, height) if width and height else None


def _jpeg(data: bytes) -> tuple[int, int] | None:
    index = 2
    length = len(data)
    while index + 9 < length:
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        index += 2
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            continue
        if index + 2 > length:
            return None
        segment_length = struct.unpack(">H", data[index : index + 2])[0]
        if segment_length < 2:
            return None
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            if index + 7 > length:
                return None
            height, width = struct.unpack(">HH", data[index + 3 : index + 7])
            return (width, height) if width and height else None
        index += segment_length
    return None


def _webp(data: bytes) -> tuple[int, int] | None:
    if len(data) < 30 or data[12:16] not in {b"VP8 ", b"VP8L", b"VP8X"}:
        return None
    chunk = data[12:16]
    if chunk == b"VP8X":
        width = int.from_bytes(data[24:27], "little") + 1
        height = int.from_bytes(data[27:30], "little") + 1
        return (width, height)
    if chunk == b"VP8L":
        if len(data) < 25 or data[20] != 0x2F:
            return None
        bits = int.from_bytes(data[21:25], "little")
        width = (bits & 0x3FFF) + 1
        height = ((bits >> 14) & 0x3FFF) + 1
        return (width, height)
    if data[23:26] != b"\x9d\x01\x2a" or len(data) < 30:
        return None
    width = int.from_bytes(data[26:28], "little") & 0x3FFF
    height = int.from_bytes(data[28:30], "little") & 0x3FFF
    return (width, height) if width and height else None


def inspect_image(data: bytes) -> ImageInfo:
    if not data:
        raise ImageError("empty_file")

    mime: str | None = None
    dimensions: tuple[int, int] | None = None

    if data.startswith(b"\xff\xd8\xff"):
        mime, dimensions = "image/jpeg", _jpeg(data)
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime, dimensions = "image/png", _png(data)
    elif data[:6] in (b"GIF87a", b"GIF89a"):
        mime, dimensions = "image/gif", _gif(data)
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        mime, dimensions = "image/webp", _webp(data)

    if mime is None or dimensions is None:
        raise ImageError("unsupported_image")
    width, height = dimensions
    if width > 20_000 or height > 20_000:
        raise ImageError("unsupported_image")

    return ImageInfo(mime=mime, width=width, height=height)
