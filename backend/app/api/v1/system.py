"""System endpoints: liveness and readiness."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app import __version__
from app.db.session import get_session

router = APIRouter(tags=["system"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.get("/healthz", summary="Liveness")
async def healthz() -> dict[str, str]:
    """Process is up. Deliberately does not touch the database."""
    return {"status": "ok", "version": __version__}


@router.get("/readyz", summary="Readiness")
async def readyz(
    response: Response,
    session: SessionDep,
) -> dict[str, str]:
    """Process is up *and* the database answers."""
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "database": "down"}
    return {"status": "ok", "database": "up"}
