from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from app.audit.chain import (
    GENESIS_HASH,
    ChainedFields,
    canonical_json,
    compute_hash,
    normalise_detail,
)
from app.domain.enums import DiagnosisLabel

CASE_ID = UUID("6f1c2b4e-8a2d-4c1e-9f3b-2d7e5a9c1b04")


def _fields(**overrides: Any) -> ChainedFields:
    fields = ChainedFields(
        occurred_at=datetime(2026, 12, 10, 9, 5, 9, 123456, tzinfo=UTC),
        actor="agent:investigator",
        action="diagnosis.recorded",
        case_id=CASE_ID,
        detail={"labels": ["stuck"], "confidence": "0.94"},
    )
    return replace(fields, **overrides)


def test_canonical_json_is_compact_sorted_and_utc() -> None:
    assert canonical_json(_fields()) == (
        '{"action":"diagnosis.recorded","actor":"agent:investigator",'
        '"case_id":"6f1c2b4e-8a2d-4c1e-9f3b-2d7e5a9c1b04",'
        '"detail":{"confidence":"0.94","labels":["stuck"]},'
        '"occurred_at":"2026-12-10T09:05:09.123456+00:00"}'
    )


def test_canonical_json_ignores_detail_key_order_and_input_timezone() -> None:
    pkt = timezone(timedelta(hours=5))
    reordered = _fields(
        occurred_at=datetime(2026, 12, 10, 14, 5, 9, 123456, tzinfo=pkt),
        detail={"confidence": "0.94", "labels": ["stuck"]},
    )

    assert canonical_json(reordered) == canonical_json(_fields())


def test_canonical_json_keeps_non_ascii_text() -> None:
    fields = _fields(detail={"note": "رقم نہیں ملی"})

    assert "رقم نہیں ملی" in canonical_json(fields)


def test_canonical_json_rejects_naive_timestamp() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        canonical_json(_fields(occurred_at=datetime(2026, 12, 10, 9, 5)))  # noqa: DTZ001


@pytest.mark.parametrize(
    "change",
    [
        {"actor": "agent:drafter"},
        {"action": "diagnosis.revised"},
        {"case_id": None},
        {"detail": {"labels": ["reversed"], "confidence": "0.94"}},
        {"occurred_at": datetime(2026, 12, 10, 9, 5, 9, 123457, tzinfo=UTC)},
    ],
)
def test_hash_changes_when_any_field_changes(change: dict[str, Any]) -> None:
    assert compute_hash(GENESIS_HASH, _fields(**change)) != compute_hash(GENESIS_HASH, _fields())


def test_hash_depends_on_previous_hash() -> None:
    assert compute_hash("a" * 64, _fields()) != compute_hash(GENESIS_HASH, _fields())


def test_normalise_detail_converts_values_to_stable_json() -> None:
    detail = {
        "amount": Decimal("45000.00"),
        "confidence": 0.94,
        "large": 1e20,
        "payment_id": CASE_ID,
        "label": DiagnosisLabel.STUCK,
        "at": datetime(2026, 12, 10, 14, 5, tzinfo=timezone(timedelta(hours=5))),
        "events": ("e1", "e2"),
        "nested": {"retries": 2, "ok": True, "reason": None},
    }

    normalised = normalise_detail(detail)

    assert type(normalised["label"]) is str  # The enum member itself must not leak through.
    assert normalised == {
        "amount": "45000.00",
        "confidence": "0.94",
        "large": "1e+20",
        "payment_id": str(CASE_ID),
        "label": "stuck",
        "at": "2026-12-10T09:05:00.000000+00:00",
        "events": ["e1", "e2"],
        "nested": {"retries": 2, "ok": True, "reason": None},
    }


@pytest.mark.parametrize(
    ("detail", "error"),
    [
        ({"value": float("nan")}, ValueError),
        ({"value": float("inf")}, ValueError),
        ({"value": datetime(2026, 12, 10)}, ValueError),  # noqa: DTZ001
        ({"value": {1: "x"}}, TypeError),
        ({"value": {"a", "b"}}, TypeError),
        ({"value": b"bytes"}, TypeError),
    ],
)
def test_normalise_detail_rejects_unstable_values(
    detail: dict[str, Any], error: type[Exception]
) -> None:
    with pytest.raises(error):
        normalise_detail(detail)
