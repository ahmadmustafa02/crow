"""ASGI application factory: ``uvicorn app.main:create_app --factory``.

There is deliberately no module-level ``app``: importing this module must not read
the environment or open connections.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial

import httpx
from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from redis.asyncio import Redis

from app.adapters.polling import Poller
from app.adapters.registry import enabled_adapters
from app.agents import control
from app.agents.runner import serve_cases
from app.api import (
    agents,
    analytics,
    audit,
    auth,
    board,
    cases,
    complaints,
    demo,
    drafts,
    events,
    evidence,
    health,
    payments,
)
from app.api.access import authorise
from app.api.errors import invalid_request
from app.core.background import run_every
from app.core.config import Environment, Settings, get_settings
from app.correlation.linking import retry_links
from app.correlation.sweep import sweep_stuck
from app.db.session import create_engine, create_sessionmaker
from app.simulator.phones import Phones


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(settings)
        app.state.sessionmaker = sessionmaker = create_sessionmaker(engine)
        redis = (
            Redis.from_url(str(settings.redis_url), decode_responses=True)
            if settings.redis_url
            else None
        )
        control.use(redis)
        background = [
            asyncio.create_task(run_every(interval, partial(job, sessionmaker), name=name))
            for name, job, interval in (
                ("stuck-payment sweep", sweep_stuck, settings.stuck_sweep_interval_seconds),
                ("complaint link retry", retry_links, settings.link_retry_interval_seconds),
            )
        ]
        background.append(
            # ``serve_cases`` has its own loop. This one only starts it again if its
            # database connection could not be opened.
            asyncio.create_task(
                run_every(
                    settings.case_run_interval_seconds,
                    partial(serve_cases, settings, sessionmaker),
                    name="case run service",
                )
            )
        )
        source_client = httpx.AsyncClient(timeout=settings.source_timeout_seconds)
        background += [
            asyncio.create_task(
                run_every(
                    settings.source_poll_interval_seconds,
                    Poller(adapter, sessionmaker).poll,
                    name=f"{adapter.source_system} poll",
                )
            )
            for adapter in enabled_adapters(settings, source_client)
        ]
        try:
            yield
        finally:
            for task in background:
                task.cancel()
            await asyncio.gather(*background, return_exceptions=True)
            await source_client.aclose()
            control.use(None)
            if redis is not None:
                await redis.aclose()
            await engine.dispose()

    app = FastAPI(title="Crow API", version="0.1.0", lifespan=lifespan)
    app.exception_handler(RequestValidationError)(invalid_request)
    app.state.has_demo = settings.demo
    app.state.demo_phones = Phones()
    app.state.token_secret = settings.token_secret
    app.state.has_secure_cookies = settings.environment is Environment.PRODUCTION
    # No access check: it needs the database, and the liveness probe must work without one.
    app.include_router(health.router)
    for module in (
        auth,
        agents,
        audit,
        events,
        payments,
        complaints,
        board,
        cases,
        drafts,
        evidence,
        analytics,
        demo,
    ):
        app.include_router(module.router, dependencies=[Depends(authorise)])
    return app
