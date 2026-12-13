"""Hiding personal details in an evidence pack (BR-33).

Only what is printed is masked. Stored records are never changed.
"""

import re

from app.agents.redaction import PATTERNS, Identifier

_VISIBLE_CHARACTERS = {
    Identifier.IBAN: 4,
    Identifier.ACCOUNT: 4,
    Identifier.PHONE: 3,
    Identifier.CNIC: 1,
}


def mask_account(account: str) -> str:
    """Keep the last four characters of an account number, wallet number or IBAN."""
    return _mask(account, _VISIBLE_CHARACTERS[Identifier.ACCOUNT])


def mask_text(text: str) -> str:
    """Mask the identifiers in free text. Names written in it cannot be recognised."""
    for identifier, pattern in PATTERNS.items():
        visible = _VISIBLE_CHARACTERS[identifier]

        def replace(match: re.Match[str], visible: int = visible) -> str:
            return _mask(re.sub(r"[ +-]", "", match[0]), visible)

        text = pattern.sub(replace, text)
    return text


def _mask(value: str, visible: int) -> str:
    # A short value must not be shown in full.
    visible = min(visible, len(value) // 2)
    return "*" * (len(value) - visible) + value[len(value) - visible :]
