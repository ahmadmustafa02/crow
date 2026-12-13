"""Functional Test 2 of the design specification, over HTTP."""

from uuid import uuid4

import pytest

from app.domain.enums import Role
from tests.factories import user as make_user
from tests.integration.api_desk import ApiDesk, Json
from tests.integration.conftest import SignInAs

pytestmark = pytest.mark.integration


async def test_approved_case_is_resolved(api_desk: ApiDesk) -> None:
    await api_desk.open_case()
    assert await api_desk.status() == "awaiting_approval"
    draft = await api_desk.draft()
    assert draft["tier"] == 1
    assert draft["decisions"] == []

    code, approved = await api_desk.decide("approve", draft)

    assert code == 200
    assert approved["status"] == "approved"
    decisions = (await api_desk.draft())["decisions"]
    assert isinstance(decisions, list)
    assert [item["approver_name"] for item in decisions] == ["Hira Javed"]
    await api_desk.run()
    assert await api_desk.status() == "resolved"


async def test_stale_content_hash_is_a_conflict(api_desk: ApiDesk) -> None:
    await api_desk.open_case()

    code, _ = await api_desk.decide("approve", await api_desk.draft(), content_hash="0" * 64)

    assert code == 409
    assert await api_desk.status() == "awaiting_approval"


async def test_second_decision_is_a_conflict(api_desk: ApiDesk) -> None:
    await api_desk.open_case()
    draft = await api_desk.draft()
    await api_desk.decide("approve", draft)

    assert (await api_desk.decide("approve", draft))[0] == 409


@pytest.mark.parametrize(
    "fields", [{}, {"reason": ""}, {"reason": "other"}, {"reason": "other", "comment": " bad "}]
)
async def test_rejection_without_a_reason_is_refused(api_desk: ApiDesk, fields: Json) -> None:
    await api_desk.open_case()

    code, _ = await api_desk.decide("reject", await api_desk.draft(), **fields)

    assert code == 422
    assert await api_desk.status() == "awaiting_approval"


async def test_rejected_case_gets_a_new_draft(api_desk: ApiDesk) -> None:
    await api_desk.open_case()
    rejected = await api_desk.draft()

    code, _ = await api_desk.decide("reject", rejected, reason="inappropriate_tone")

    assert code == 200
    assert await api_desk.status() == "investigating"
    await api_desk.run()
    assert await api_desk.status() == "awaiting_approval"
    assert len((await api_desk.client.get(f"/cases/{api_desk.case_id}/drafts")).json()) == 2


async def test_large_payment_needs_a_different_senior_approver(
    api_desk: ApiDesk, sign_in_as: SignInAs
) -> None:
    await api_desk.open_case(amount=128_500)
    draft = await api_desk.draft()
    assert draft["tier_triggers"] == ["high_value"]

    assert (await api_desk.decide("approve", draft))[1]["status"] == "awaiting_senior_approval"
    await api_desk.run()
    assert await api_desk.status() == "awaiting_senior_approval"
    assert (await api_desk.decide("approve", draft))[0] == 403

    await sign_in_as(api_desk.client, make_user(Role.SENIOR_APPROVER, name="Imran Qureshi"))
    assert (await api_desk.decide("approve", draft))[1]["status"] == "approved"
    await api_desk.run()
    assert await api_desk.status() == "resolved"


async def test_compliance_manager_reads_but_does_not_decide(
    api_desk: ApiDesk, sign_in_as: SignInAs
) -> None:
    await api_desk.open_case()
    await sign_in_as(api_desk.client, make_user(Role.COMPLIANCE_MANAGER))

    assert (await api_desk.decide("approve", await api_desk.draft()))[0] == 403


async def test_unknown_case_and_draft(api_desk: ApiDesk) -> None:
    assert (await api_desk.client.get(f"/cases/{uuid4()}/drafts")).status_code == 404
    unknown = {"id": str(uuid4()), "content_hash": "0" * 64}
    assert (await api_desk.decide("approve", unknown))[0] == 404
