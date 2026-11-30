"""The in-process recurring scheduler.

One tick every ``RECURRING_TICK_SECONDS`` (five minutes by default), guarded by
an advisory lock inside :func:`app.services.recurrence.tick`. Correctness does
not depend on this loop running on time — the occurrence unique key does that —
so replacing it with an external worker later changes nothing about the data.
"""

from __future__ import annotations

import asyncio
import logging

from app.db.session import SessionLocal
from app.services.recurrence import tick

logger = logging.getLogger("ifty.recurring")


async def run(interval_seconds: int) -> None:
    while True:
        try:
            async with SessionLocal() as db:
                result = await tick(db)
                if result.generated:
                    logger.info(
                        "recurring: generated %s transaction(s), %s late",
                        result.generated,
                        result.late,
                    )
                for error in result.errors:
                    logger.warning("recurring rule %s: %s", error["rule_id"], error["reason"])
        except asyncio.CancelledError:
            raise
        except Exception:  # keep the loop alive; the next tick retries
            logger.exception("recurring tick failed")
        await asyncio.sleep(interval_seconds)


__all__ = ["run"]
