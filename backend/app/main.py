"""ASGI application factory: ``uvicorn app.main:create_app --factory``.

There is deliberately no module-level ``app``: importing this module must not read
the environment or open connections.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import audit, health
from app.core.config import Settings, get_settings
from app.db.session import create_engine, create_sessionmaker


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(settings)
        app.state.sessionmaker = create_sessionmaker(engine)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(title="Crow API", version="0.1.0", lifespan=lifespan)
    app.include_router(health.router)
    app.include_router(audit.router)
    return app
