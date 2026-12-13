"""Laying out an evidence pack as a PDF."""

import re
from collections.abc import Iterable, Sequence
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from uuid import UUID
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    KeepTogether,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from app.agents.investigator import RULE_BASELINE
from app.correlation.rules import PAKISTAN_TIME
from app.domain.enums import ApprovalDecision
from app.domain.institutions import name_of
from app.evidence.masking import mask_account, mask_text
from app.evidence.record import CaseRecord
from app.models import DraftedAction
from app.schemas import format_case_reference
from app.schemas.diagnosis import Diagnosis

_FOOTER = "Development build: unsigned"
_NOTICE = (
    "Development build. This pack is not digitally signed, the payment data is synthetic, and "
    "a reply marked as sent was recorded but not delivered to anyone."
)

_INK = colors.HexColor("#111827")
_MUTED = colors.HexColor("#6b7280")
_LINE = colors.HexColor("#d1d5db")
_SHADE = colors.HexColor("#f3f4f6")
_ALERT = colors.HexColor("#b91c1c")

_MARGIN = 18 * mm
_WIDTH = A4[0] - 2 * _MARGIN

_BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=12.5, textColor=_INK)
_SMALL = ParagraphStyle("small", _BODY, fontSize=7.5, leading=10)
_MONO = ParagraphStyle("mono", _SMALL, fontName="Courier", fontSize=6.8, splitLongWords=1)
_HEAD = ParagraphStyle("head", _SMALL, fontName="Helvetica-Bold", textColor=_MUTED)
_TITLE = ParagraphStyle("title", _BODY, fontName="Helvetica-Bold", fontSize=18, leading=23)
_SECTION = ParagraphStyle(
    "section",
    _BODY,
    fontName="Helvetica-Bold",
    fontSize=12,
    leading=16,
    spaceBefore=12,
    keepWithNext=1,
)
_QUOTE = ParagraphStyle(
    "quote", _BODY, backColor=_SHADE, borderPadding=6, spaceBefore=8, spaceAfter=10,
    leftIndent=6, rightIndent=6,
)  # fmt: skip
_WARNING = ParagraphStyle("warning", _BODY, fontName="Helvetica-Bold", textColor=_ALERT)

# The PDF's built-in fonts cover Western European text only, so Urdu cannot be printed.
_UNPRINTABLE = "[not printable]"


def render(record: CaseRecord) -> bytes:
    """Return the pack as PDF bytes."""
    reference = format_case_reference(record.case.number)
    story = [
        *_summary(record, reference),
        *_complaints(record),
        *_timeline(record),
        *_diagnosis(record),
        *_replies(record),
        *_approvals(record),
        *_audit(record),
    ]
    buffer = BytesIO()
    document = BaseDocTemplate(
        buffer,
        pagesize=A4,
        title=f"{reference} evidence pack",
        author="Crow",
        leftMargin=_MARGIN,
        rightMargin=_MARGIN,
        topMargin=_MARGIN,
        bottomMargin=22 * mm,
    )
    frame = Frame(
        document.leftMargin,
        document.bottomMargin,
        document.width,
        document.height,
        leftPadding=0,
        rightPadding=0,
    )

    def footer(canvas: Canvas, _: BaseDocTemplate) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(_MUTED)
        canvas.drawString(_MARGIN, 12 * mm, f"{reference}  |  {_FOOTER}")
        canvas.drawRightString(A4[0] - _MARGIN, 12 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    document.addPageTemplates(PageTemplate(frames=[frame], onPage=footer))
    document.build(story)
    return buffer.getvalue()


def _summary(record: CaseRecord, reference: str) -> Iterable[Flowable]:
    case = record.case
    requested_by = record.requested_by
    yield Paragraph(f"Evidence pack {reference}", _TITLE)
    yield Paragraph(_NOTICE, _WARNING)
    yield Spacer(1, 6)
    yield _facts(
        ("Case status", _words(case.status)),
        ("Complaint received", _time(case.received_at)),
        ("SLA category", _words(case.sla_category)),
        ("SLA deadline", _time(case.deadline_at) if case.deadline_at else "Not calculated"),
        ("Closed", _time(case.closed_at) if case.closed_at else "Not closed"),
        ("Pack requested by", f"{requested_by.name}, {_words(requested_by.role)}"),
        ("Pack created", _time(record.collected_at)),
        (
            "Personal details",
            "Masked: accounts and IBANs show 4 characters, phone numbers 3 and CNICs 1. "
            "Names that a customer wrote in their own message are not masked.",
        ),
    )


def _complaints(record: CaseRecord) -> Iterable[Flowable]:
    yield Paragraph("Complaint", _SECTION)
    for complaint in record.complaints:
        yield Paragraph(
            _safe(
                f"{_time(complaint.received_at)} by {_words(complaint.channel)}, "
                f"customer {mask_text(complaint.customer_reference)}"
            ),
            _SMALL,
        )
        yield Paragraph(_safe(mask_text(complaint.text)), _QUOTE)


def _timeline(record: CaseRecord) -> Iterable[Flowable]:
    yield Paragraph("Payment timeline", _SECTION)
    payment = record.payment
    if payment is None:
        yield Paragraph("No payment is linked to this case.", _BODY)
        return
    receiver = name_of(payment.beneficiary_institution) if payment.beneficiary_institution else ""
    receiving_account = (
        mask_account(payment.beneficiary_account) if payment.beneficiary_account else "unknown"
    )
    flags = [
        name
        for name, is_set in (
            ("stuck", payment.is_stuck),
            ("possible duplicate", payment.is_duplicate),
            ("amounts differ between sources", payment.has_amount_mismatch),
            ("contradicting outcomes", payment.has_anomaly),
        )
        if is_set
    ]
    yield _facts(
        ("Amount", _rupees(payment.amount)),
        ("Rail", _words(payment.rail)),
        ("From", f"{name_of(payment.sender_institution)}, {mask_account(payment.sender_account)}"),
        ("To", f"{receiver or 'Unknown'}, {receiving_account}"),
        ("RRN / STAN", f"{payment.rrn or '-'} / {payment.stan or '-'}"),
        ("State", _words(payment.state)),
        ("Flags", ", ".join(flags).capitalize() or "None"),
    )
    yield Spacer(1, 6)
    yield _table(
        ("No.", "Time (PKT)", "What happened", "Source", "Amount", "State after"),
        [
            (
                str(number),
                _time(step.event.occurred_at),
                _words(step.event.event_type) + (" (contradicts)" if step.is_anomaly else ""),
                _words(step.event.source_system),
                _rupees(step.event.amount),
                _words(step.state),
            )
            for number, step in enumerate(record.steps, start=1)
        ],
        widths=(8, 36, 36, 36, 28, 30),
    )
    yield Spacer(1, 8)
    yield Paragraph("SHA-256 of each source record, exactly as it was received:", _SMALL)
    yield _table(
        ("No.", "Source record", "SHA-256"),
        [
            (str(number), step.event.source_event_id, step.event.raw_payload_sha256)
            for number, step in enumerate(record.steps, start=1)
        ],
        widths=(8, 56, 110),
        mono=(2,),
    )


def _diagnosis(record: CaseRecord) -> Iterable[Flowable]:
    yield Paragraph("Diagnosis", _SECTION)
    if not record.drafts:
        yield Paragraph("No diagnosis has led to a reply yet.", _BODY)
        return
    diagnosis = Diagnosis.model_validate(record.drafts[-1].diagnosis)
    # The rules have no confidence, so the pack must not claim one.
    is_rule = diagnosis.source == RULE_BASELINE
    yield _facts(
        ("Finding", ", ".join(_words(label) for label in diagnosis.labels)),
        ("Produced by", "Fixed rules, not an AI model" if is_rule else diagnosis.source),
        ("Confidence", "Not measured" if is_rule else f"{diagnosis.confidence:.0%}"),
        ("Based on timeline no.", _event_numbers(record, diagnosis.event_ids)),
    )


def _replies(record: CaseRecord) -> Iterable[Flowable]:
    heading = Paragraph("Replies to the customer", _SECTION)
    if not record.drafts:
        yield heading
        yield Paragraph("No reply has been drafted.", _BODY)
    for number, draft in enumerate(record.drafts, start=1):
        # ``keepWithNext`` does not hold a heading to a group, so it joins the first one.
        before = [heading] if number == 1 else []
        yield KeepTogether([*before, *_reply(record, number, draft)])


def _reply(record: CaseRecord, number: int, draft: DraftedAction) -> Iterable[Flowable]:
    yield Paragraph(
        f"<b>Draft {number}: {_words(draft.status)}</b>, by {_words(draft.channel)}, "
        f"written {_time(draft.created_at)}",
        _BODY,
    )
    yield Paragraph(_safe(mask_text(draft.content)), _QUOTE)
    proofs = [
        (
            mask_text(sentence["text"]),
            _event_numbers(record, [UUID(event_id) for event_id in sentence["event_ids"]]),
        )
        for sentence in draft.sentences
        if sentence["event_ids"]
    ]
    yield _table(("Statement", "Proved by timeline no."), proofs, widths=(134, 40))
    yield Paragraph(f"SHA-256 of case, channel and text: {draft.content_hash}", _MONO)
    yield Spacer(1, 10)


def _approvals(record: CaseRecord) -> Iterable[Flowable]:
    yield Paragraph("Approvals", _SECTION)
    if not record.approvals:
        yield Paragraph("Nobody has decided on a reply yet.", _BODY)
        return
    numbers = {draft.id: number for number, draft in enumerate(record.drafts, start=1)}
    rows = []
    for approval in record.approvals:
        person = record.staff[approval.approver_id]
        decision = "Approved" if approval.decision is ApprovalDecision.APPROVE else "Rejected"
        reason = _words(approval.reason) if approval.reason else ""
        comment = mask_text(approval.comment) if approval.comment else ""
        rows.append(
            (
                _time(approval.decided_at),
                f"{person.name}, {_words(person.role)}",
                f"{decision} draft {numbers[approval.action_id]}",
                ": ".join(part for part in (reason, comment) if part) or "-",
                approval.content_hash,
            )
        )
    yield _table(
        ("Time (PKT)", "Person", "Decision", "Reason", "SHA-256 they decided on"),
        rows,
        widths=(32, 38, 28, 32, 44),
        mono=(4,),
    )


def _audit(record: CaseRecord) -> Iterable[Flowable]:
    yield Paragraph("Audit log", _SECTION)
    chain = record.chain
    if chain.is_valid:
        yield Paragraph(
            f"The whole log was checked when this pack was made: {chain.entries_checked} entries, "
            "none changed, removed or reordered.",
            _BODY,
        )
    else:
        yield Paragraph(
            f"THE LOG IS NOT INTACT. Entry {chain.broken_seq} does not match "
            f"({_words(chain.reason or 'unknown')}). Do not rely on the entries below.",
            _WARNING,
        )
    yield Paragraph(f"Last hash checked: {chain.head_hash}", _MONO)
    yield Spacer(1, 6)
    yield _table(
        ("Entry", "Time (PKT)", "Who", "What", "Hash"),
        [
            (
                str(entry.seq),
                _time(entry.occurred_at),
                _actor(record, entry.actor),
                entry.action.replace(".", " ").replace("_", " "),
                entry.hash,
            )
            for entry in record.audit_entries
        ],
        widths=(12, 34, 38, 34, 56),
        mono=(4,),
    )


def _actor(record: CaseRecord, actor: str) -> str:
    kind, _, name = actor.partition(":")
    if kind == "user":
        person = next((user for id_, user in record.staff.items() if str(id_) == name), None)
        return person.name if person else "Unknown user"
    return f"{name.replace('_', ' ').capitalize()} ({kind})"


def _event_numbers(record: CaseRecord, event_ids: Iterable[UUID]) -> str:
    wanted = set(event_ids)
    numbers = [
        str(number) for number, step in enumerate(record.steps, 1) if step.event.id in wanted
    ]
    return ", ".join(numbers) or "-"


def _facts(*rows: tuple[str, str]) -> Table:
    table = Table(
        [(Paragraph(name, _HEAD), Paragraph(_safe(value), _BODY)) for name, value in rows],
        colWidths=(42 * mm, _WIDTH - 42 * mm),
    )
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (0, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    return table


def _table(
    head: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    widths: Sequence[float],
    mono: Sequence[int] = (),
) -> Table:
    cells = [[Paragraph(name, _HEAD) for name in head]]
    cells += [
        [
            Paragraph(_safe(value), _MONO if column in mono else _SMALL)
            for column, value in enumerate(row)
        ]
        for row in rows
    ]
    table = Table(cells, colWidths=[width * mm for width in widths], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (-1, 0), _SHADE),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, _LINE),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return table


def _safe(text: str) -> str:
    """Make text safe to print.

    ReportLab reads markup in paragraphs, including images loaded by address, so text a
    customer wrote must never reach it unescaped.
    """
    printable = "".join(
        character if _is_printable(character) else "\0" for character in text.replace("\t", " ")
    )
    printable = re.sub(r"\0(?:[\0\s]*\0)?", _UNPRINTABLE, printable)
    return escape(printable).replace("\n", "<br/>")


def _is_printable(character: str) -> bool:
    if character == "\n":
        return True
    return character >= " " and bool(character.encode("cp1252", errors="ignore"))


_NAMES = {
    "category_a": "Category A",
    "category_b": "Category B",
    "onelink": "1LINK",
    "onelink_ibft": "1LINK IBFT",
    "sms": "SMS",
    "whatsapp": "WhatsApp",
}


def _words(value: str) -> str:
    return _NAMES.get(value, value.replace("_", " ").capitalize())


def _time(value: datetime) -> str:
    local = value.astimezone(PAKISTAN_TIME)
    return f"{local.day} {local:%b %Y, %H:%M:%S}"


def _rupees(amount: Decimal) -> str:
    return f"PKR {amount:,.2f}"
