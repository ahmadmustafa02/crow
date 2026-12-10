from httpx import ASGITransport, AsyncClient

from app.core.config import Environment, Settings
from app.main import create_app


async def test_liveness_reports_ok_without_database(settings: Settings) -> None:
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_readiness_reports_unavailable_when_database_is_unreachable() -> None:
    settings = Settings(
        environment=Environment.TEST,
        # Nothing listens on port 1; the short timeout keeps the test fast.
        database_url="postgresql+psycopg://crow:crow@127.0.0.1:1/crow?connect_timeout=1",
    )
    app = create_app(settings)

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        response = await client.get("/readyz")

    assert response.status_code == 503
    assert response.json() == {"detail": "database unavailable"}
