"""Mock source systems: ``uvicorn app.mocks.server:create_app --factory --port 8001``."""

from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from pydantic import AwareDatetime

from app.mocks.scenario import Record, Records, stuck_transfer

# Long enough ago that the transfer is already past its 30 minute limit (BR-14).
_DEMO_AGE = timedelta(minutes=45)


def create_app(records: Records | None = None) -> FastAPI:
    held = records or stuck_transfer(datetime.now(UTC).replace(microsecond=0) - _DEMO_AGE)
    app = FastAPI(title="Crow mock sources")

    @app.get("/mock/wallet/ledger")
    async def wallet_ledger(since: AwareDatetime | None = None) -> list[Record]:
        return _published(held.wallet, "postedAt", since)

    @app.get("/mock/1link/ibft/status")
    async def onelink_status(since: AwareDatetime | None = None) -> list[Record]:
        return _published(held.onelink, "statusTime", since)

    @app.get("/mock/raast/messages")
    async def raast_messages(since: AwareDatetime | None = None) -> list[Record]:
        return _published(held.raast, "statusTime", since)

    return app


def _published(records: list[Record], time_key: str, since: datetime | None) -> list[Record]:
    return [
        record
        for record in records
        if since is None or datetime.fromisoformat(record[time_key]) >= since
    ]
