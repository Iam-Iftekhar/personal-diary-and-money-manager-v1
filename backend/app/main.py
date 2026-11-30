"""Application factory."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request, Response

from app import __version__
from app.api.v1.account import router as account_router
from app.api.v1.admin import router as admin_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.auth import router as auth_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.diary import router as diary_router
from app.api.v1.export import router as export_router
from app.api.v1.finance import router as finance_router
from app.api.v1.media import router as media_router
from app.api.v1.system import router as system_router
from app.api.v1.tasks import router as tasks_router
from app.core.config import get_settings
from app.db.session import engine
from app.workers import recurring as recurring_worker


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    task: asyncio.Task[None] | None = None
    if settings.app_env != "test" and settings.recurring_tick_seconds > 0:
        task = asyncio.create_task(
            recurring_worker.run(settings.recurring_tick_seconds),
            name="recurring-tick",
        )
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=f"{settings.app_name} API",
        version=__version__,
        lifespan=lifespan,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/openapi.json",
    )
    @app.middleware("http")
    async def security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    app.include_router(system_router)
    app.include_router(auth_router)
    app.include_router(account_router)
    app.include_router(dashboard_router)
    app.include_router(diary_router)
    app.include_router(media_router)
    app.include_router(finance_router)
    app.include_router(analytics_router)
    app.include_router(tasks_router)
    app.include_router(admin_router)
    app.include_router(export_router)
    return app


app = create_app()
