"""Model for the personal data export.

Only the caller's own job is ever described: no id of anyone else's archive is
accepted by the routes, and the download link is a signed, expiring, single-use
URL rather than a public path.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Literal

from pydantic import BaseModel


class ExportOut(BaseModel):
    id: uuid.UUID
    status: Literal["queued", "running", "ready", "failed", "expired"]
    byte_size: int | None
    sha256: str | None
    created_at: datetime.datetime
    completed_at: datetime.datetime | None
    expires_at: datetime.datetime | None
    error_code: str | None
    download_url: str | None


__all__ = ["ExportOut"]
