"""Finding personal identifiers in text, and removing them before a model sees it (BR-50)."""

import re
from enum import StrEnum


class Identifier(StrEnum):
    IBAN = "IBAN"
    CNIC = "CNIC"
    PHONE = "PHONE"
    ACCOUNT = "ACCOUNT"
    """Any other run of nine or more digits."""


# Most specific first: an IBAN also contains what looks like an account number.
PATTERNS = {
    Identifier.IBAN: re.compile(r"\bPK[ -]?\d{2}[ -]?[A-Z]{4}(?:[ -]?\d){16}\b", re.IGNORECASE),
    Identifier.CNIC: re.compile(r"(?<!\d)\d{5}[ -]?\d{7}[ -]?\d(?!\d)"),
    Identifier.PHONE: re.compile(r"(?<!\d)(?:\+?92|0092|0)[ -]?3\d{2}[ -]?\d{3}[ -]?\d{4}(?!\d)"),
    Identifier.ACCOUNT: re.compile(r"(?<!\d)\d(?:[ -]?\d){8,}(?!\d)"),
}


def redact(text: str) -> str:
    """Replace every identifier with its kind, for example ``[IBAN]``."""
    for identifier, pattern in PATTERNS.items():
        text = pattern.sub(f"[{identifier}]", text)
    return text
