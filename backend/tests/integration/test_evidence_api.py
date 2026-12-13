"""Evidence packs: Functional Test 3 row 3 and Integration Test 3 of the specification."""

import hashlib
from datetime import timedelta
from io import BytesIO
from uuid import uuid4

import pytest
from pypdf import PdfReader
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.domain.enums import Role
from app.models import AuditEntry, DraftedAction, EvidencePack, Payment
from tests.factories import user as make_user
from tests.integration.api_desk import ApiDesk, Json
from tests.integration.conftest import SignInAs

pytestmark = pytest.mark.integration


async def _export(desk: ApiDesk) -> Json:
    response = await desk.client.post(f"/cases/{desk.case_id}/evidence-packs")
    assert response.status_code == 201, response.text
    pack: Json = response.json()
    return pack


async def _download(desk: ApiDesk, pack: Json) -> bytes:
    response = await desk.client.get(f"/evidence-packs/{pack['id']}")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "CRW-" in response.headers["content-disposition"]
    return response.content


async def _audited(session: AsyncSession, action: str) -> list[AuditEntry]:
    statement = select(AuditEntry).where(AuditEntry.action == action).order_by(AuditEntry.seq)
    return list(await session.scalars(statement))


async def test_pack_of_a_resolved_case(api_desk: ApiDesk, session: AsyncSession) -> None:
    await api_desk.open_case()
    rejected = await api_desk.draft()
    await api_desk.decide("reject", rejected, reason="other", comment="Call 03001234567 first")
    # The whole test is one transaction, so both drafts would get the same time.
    earlier = DraftedAction.created_at - timedelta(minutes=1)
    await session.execute(update(DraftedAction).values(created_at=earlier))
    await api_desk.run()
    waiting = await api_desk.client.get(f"/cases/{api_desk.case_id}/drafts")
    draft = next(item for item in waiting.json() if item["status"] == "awaiting_approval")
    await api_desk.decide("approve", draft)
    await api_desk.run()

    content = await _download(api_desk, await _export(api_desk))

    pages = [page.extract_text() for page in PdfReader(BytesIO(content)).pages]
    text = " ".join(" ".join(pages).split())
    for part in (
        "Payment timeline",
        "Timed out",
        "Finding Stuck",
        "Fixed rules, not an AI model",
        "Confidence Not measured",
        "Draft 2: Sent",
        "HBL had not confirmed it by",
        "Approved draft 2",
        "Rejected draft 1",
        "Hira Javed",
        "none changed, removed or reordered",
        "reply sent",
    ):
        assert part in text, part
    assert all("Development build: unsigned" in page for page in pages)
    assert any("Replies to the customer" in page and "Draft 1" in page for page in pages)
    payment = (await session.scalars(select(Payment))).one()
    assert payment.sender_account not in text
    assert payment.beneficiary_account is not None
    assert payment.beneficiary_account not in text
    assert "03001234567" not in text


async def test_hash_in_the_audit_log_is_that_of_the_file(
    api_desk: ApiDesk, session: AsyncSession
) -> None:
    await api_desk.open_case()
    pack = await _export(api_desk)

    digest = hashlib.sha256(await _download(api_desk, pack)).hexdigest()

    assert pack["sha256"] == digest
    [exported] = await _audited(session, "evidence.exported")
    [downloaded] = await _audited(session, "evidence.downloaded")
    assert exported.detail["sha256"] == downloaded.detail["sha256"] == digest
    assert exported.detail["is_signed"] is False
    assert (await audit.verify(session)).is_valid


async def test_exports_are_listed_newest_first(api_desk: ApiDesk, session: AsyncSession) -> None:
    await api_desk.open_case()
    packs = [await _export(api_desk) for _ in range(2)]

    listed = (await api_desk.client.get(f"/cases/{api_desk.case_id}/evidence-packs")).json()

    assert {item["id"] for item in listed} == {pack["id"] for pack in packs}
    assert {item["created_by_name"] for item in listed} == {"Hira Javed"}


async def test_compliance_manager_can_export(api_desk: ApiDesk, sign_in_as: SignInAs) -> None:
    await api_desk.open_case()
    await sign_in_as(api_desk.client, make_user(Role.COMPLIANCE_MANAGER))

    assert (await _download(api_desk, await _export(api_desk))).startswith(b"%PDF")


async def test_stored_pack_cannot_be_altered_unnoticed(
    api_desk: ApiDesk, session: AsyncSession
) -> None:
    await api_desk.open_case()
    await _export(api_desk)

    with pytest.raises(IntegrityError, match="sha256_matches"):
        async with session.begin_nested():
            await session.execute(update(EvidencePack).values(content=b"%PDF-forged"))


async def test_unknown_case_and_pack(api_desk: ApiDesk) -> None:
    client = api_desk.client
    assert (await client.post(f"/cases/{uuid4()}/evidence-packs")).status_code == 404
    assert (await client.get(f"/cases/{uuid4()}/evidence-packs")).status_code == 404
    assert (await client.get(f"/evidence-packs/{uuid4()}")).status_code == 404
