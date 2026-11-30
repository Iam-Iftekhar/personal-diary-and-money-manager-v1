"""The front page in one request.

The architecture asks for a single aggregate rather than six calls from the
browser: each block here is read from the service that owns it, under the
caller's own ``user_id``, so the response can only ever describe the signed-in
person's notebook.
"""

from __future__ import annotations

import datetime

from fastapi import APIRouter

from app.api.deps import ReadyAuth, SessionDep
from app.schemas.dashboard import DashboardOut
from app.services import dashboard

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardOut)
async def read_dashboard(auth: ReadyAuth, db: SessionDep) -> DashboardOut:
    return await dashboard.build(
        db, auth.user, now=datetime.datetime.now(datetime.UTC)
    )


__all__ = ["router"]
