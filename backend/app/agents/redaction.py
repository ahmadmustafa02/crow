"""Removing personal identifiers from text before a model sees it (BR-50)."""

import re

# Most specific first: an IBAN also contains what looks like an account number.
_PATTERNS = (
    ("[IBAN]", re.compile(r"\bPK[ -]?\d{2}[ -]?[A-Z]{4}(?:[ -]?\d){16}\b", re.IGNORECASE)),
    ("[CNIC]", re.compile(r"(?<!\d)\d{5}[ -]?\d{7}[ -]?\d(?!\d)")),
    ("[PHONE]", re.compile(r"(?<!\d)(?:\+?92|0092|0)[ -]?3\d{2}[ -]?\d{3}[ -]?\d{4}(?!\d)")),
    ("[ACCOUNT]", re.compile(r"(?<!\d)\d(?:[ -]?\d){8,}(?!\d)")),
)


def redact(text: str) -> str:
    """Replace IBANs, CNICs, phone numbers and any other run of nine or more digits."""
    for label, pattern in _PATTERNS:
        text = pattern.sub(label, text)
    return text
