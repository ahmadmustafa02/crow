from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any
from uuid import uuid4

from pypdf import PdfReader

from app.audit import ChainBreak, ChainVerification
from app.correlation.state_machine import replay
from app.domain.enums import CaseStatus, ComplaintChannel, EventType, Rail, SlaCategory
from app.evidence.document import render
from app.evidence.record import CaseRecord
from app.models import Case, Complaint
from tests.factories import event, payment, user

NOW = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
INTACT = ChainVerification(entries_checked=12, head_hash="a" * 64)


def _record(text: str = "It has not arrived.", **changes: Any) -> CaseRecord:
    case = Case(
        id=uuid4(),
        number=1,
        status=CaseStatus.INVESTIGATING,
        sla_category=SlaCategory.CATEGORY_B,
        received_at=NOW,
    )
    complaint = Complaint(
        customer_reference="KP-CUS-10492",
        channel=ComplaintChannel.WHATSAPP,
        received_at=NOW,
        text=text,
    )
    events = [event(EventType.DEBITED, 0), event(EventType.FORWARDED, 1)]
    for item in events:
        item.id = uuid4()
    fields: dict[str, Any] = {
        "case": case,
        "complaints": [complaint],
        "payment": payment(),
        "steps": replay(Rail.ONELINK_IBFT, events),
        "drafts": [],
        "approvals": [],
        "audit_entries": [],
        "chain": INTACT,
        "staff": {},
        "requested_by": user(),
        "collected_at": NOW,
    }
    return CaseRecord(**(fields | changes))


def _text(record: CaseRecord) -> str:
    pages = PdfReader(BytesIO(render(record))).pages
    return " ".join(" ".join(page.extract_text() for page in pages).split())


def test_undecided_case_can_be_exported() -> None:
    text = _text(_record())

    assert "Evidence pack CRW-000001" in text
    assert "Category B" in text
    assert "PKR 45,000.00" in text
    assert "No reply has been drafted." in text
    assert "12 entries, none changed" in text
    assert "Development build: unsigned" in text


def test_unlinked_case_can_be_exported() -> None:
    assert "No payment is linked" in _text(_record(payment=None, steps=[]))


def test_accounts_are_masked() -> None:
    record = _record("From 03001234417 to PK36HABB0000123456787712, CNIC 35202-1234567-9")
    paid = record.payment
    assert paid is not None

    text = _text(record)

    assert paid.sender_account not in text
    assert paid.sender_account[-4:] in text
    for secret in ("03001234417", "PK36HABB", "35202"):
        assert secret not in text


def test_markup_in_a_complaint_is_printed_not_followed() -> None:
    text = _text(_record('<img src="file:///etc/passwd"/> <b>5 < 6 & 7</b>'))

    assert '<img src="file:///etc/passwd"/> <b>5 < 6 & 7</b>' in text


def test_unprintable_text_is_marked() -> None:
    urdu = "پیسے نہیں ملے"

    assert "Sir [not printable] please" in _text(_record(f"Sir {urdu} please"))


def test_long_complaint_spans_pages() -> None:
    assert len(PdfReader(BytesIO(render(_record("Please help me. " * 1500)))).pages) > 3


def test_broken_audit_log_is_shown() -> None:
    chain = ChainVerification(7, "a" * 64, broken_seq=7, reason=ChainBreak.CONTENT_CHANGED)

    text = _text(_record(chain=chain))

    assert "THE LOG IS NOT INTACT. Entry 7" in text
    assert "none changed" not in text


def test_amounts_keep_their_paisa() -> None:
    assert "PKR 1,234.50" in _text(_record(payment=payment(amount=Decimal("1234.50"))))
