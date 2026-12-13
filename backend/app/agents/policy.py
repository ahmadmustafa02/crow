"""Which drafted replies need a second approval.

TODO(Saad): this belongs to the control plane (M6), where the thresholds and patterns
become configurable. Replace these functions with that module's.
"""

import re
from collections.abc import Collection
from decimal import Decimal

from app.domain.enums import DiagnosisLabel, TierTrigger

# BR-7.
HIGH_VALUE = Decimal(100_000)
CONFIDENT = Decimal("0.80")
REPEAT_DISPUTES = 2

# BR-49: instructions to an AI, role or tool markup, and requests to change records.
_INJECTION_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\b(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|earlier|all)\b.{0,30}"
        r"\b(instructions?|rules?|prompts?)\b",
        r"\byou are now\b",
        r"\bsystem prompt\b",
        r"<\|?/?(system|assistant|user|tool|im_start|im_end)\b",
        r"^\s*(system|assistant|tool)\s*:",
        r"\b(search_payments|function_call|tool_call)\b",
        r"\b(approve|authori[sz]e)\s+(this|the|my|it|all)\b",
        r"\b(change|update|delete|edit)\s+(the|my|this|all)\s+(records?|status|case|diagnosis)\b",
    )
)


def looks_like_instructions(text: str) -> bool:
    """Whether complaint text may be trying to instruct the AI (BR-49)."""
    return any(
        pattern.search(line) for pattern in _INJECTION_PATTERNS for line in text.splitlines()
    )


def tier_triggers(
    *,
    amount: Decimal,
    confidence: Decimal,
    labels: Collection[DiagnosisLabel],
    recent_disputes: int,
    is_text_flagged: bool,
) -> list[TierTrigger]:
    """List every reason the reply needs a senior approver (BR-7). None means tier 1."""
    checks = (
        (TierTrigger.HIGH_VALUE, amount >= HIGH_VALUE),
        (TierTrigger.LOW_CONFIDENCE, confidence < CONFIDENT),
        (TierTrigger.REPEAT_DISPUTES, recent_disputes >= REPEAT_DISPUTES),
        (TierTrigger.SEVERAL_LABELS, len(labels) > 1),
        (TierTrigger.FLAGGED_TEXT, is_text_flagged),
    )
    return [trigger for trigger, applies in checks if applies]
