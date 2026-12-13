import httpx

from app.mocks.scenario import stuck_transfer
from app.mocks.server import create_app
from tests.factories import START


async def test_serves_records_published_since_a_time() -> None:
    records = stuck_transfer(START)
    forwarded, timed_out = records.onelink
    transport = httpx.ASGITransport(app=create_app(records))

    async with httpx.AsyncClient(transport=transport, base_url="http://mock.test") as client:
        everything = await client.get("/mock/1link/ibft/status")
        recent = await client.get(
            "/mock/1link/ibft/status", params={"since": timed_out["statusTime"]}
        )

    assert everything.json() == [forwarded, timed_out]
    assert recent.json() == [timed_out]
