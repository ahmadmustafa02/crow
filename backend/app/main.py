"""ASGI application factory: ``uvicorn app.main:create_app --factory``.

There is deliberately no module-level ``app``: importing this module must not read
the environment or open connections.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial

from fastapi import FastAPI

from app.api import audit, events, health, payments
from app.core.background import run_every
from app.core.config import Settings, get_settings
from app.correlation.sweep import sweep_stuck
from app.db.session import create_engine, create_sessionmaker


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(settings)
        app.state.sessionmaker = sessionmaker = create_sessionmaker(engine)
        stuck_sweep = asyncio.create_task(
            run_every(
                settings.stuck_sweep_interval_seconds,
                partial(sweep_stuck, sessionmaker),
                name="stuck-payment sweep",
            )
        )
        try:
            yield
        finally:
            stuck_sweep.cancel()
            await asyncio.gather(stuck_sweep, return_exceptions=True)
            await engine.dispose()

    app = FastAPI(title="Crow API", version="0.1.0", lifespan=lifespan)
    app.include_router(health.router)
    app.include_router(audit.router)
    app.include_router(events.router)
    app.include_router(payments.router)
    return app
