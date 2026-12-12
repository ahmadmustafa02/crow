import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    ("body", "location"),
    [
        (r'{"source_event_id": "\ud800"}', ["body", "source_event_id"]),
        (r'{"\ud800": 1}', ["body"]),
        ('{"amount": NaN}', ["body", "amount"]),
    ],
)
async def test_input_that_cannot_be_quoted_is_still_a_validation_error(
    client: AsyncClient, body: str, location: list[str]
) -> None:
    response = await client.post(
        "/events", content=body, headers={"content-type": "application/json"}
    )

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert location in [item["loc"] for item in detail]
    assert all(item.keys() == {"type", "loc", "msg"} for item in detail)
