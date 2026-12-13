import pytest

from app.agents.redaction import redact


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("to PK36HABB0000123456787712 today", "to [IBAN] today"),
        ("to pk36 habb 0000 1234 5678 7712 today", "to [IBAN] today"),
        ("CNIC 35202-1234567-1.", "CNIC [CNIC]."),
        ("CNIC 3520212345671", "CNIC [CNIC]"),
        ("call 0300-1234567", "call [PHONE]"),
        ("call +92 300 1234567", "call [PHONE]"),
        ("call 03001234417", "call [PHONE]"),
        ("account 0012 3456 7890", "account [ACCOUNT]"),
        ("account 123456789", "account [ACCOUNT]"),
    ],
)
def test_identifiers_are_removed(text: str, expected: str) -> None:
    assert redact(text) == expected


@pytest.mark.parametrize(
    "text",
    ["I sent Rs 45,000 at 9:14 am on 20 Oct", "2026-12-13T09:14:02+05:00", "case CRW-000123"],
)
def test_facts_the_model_needs_are_kept(text: str) -> None:
    assert redact(text) == text
