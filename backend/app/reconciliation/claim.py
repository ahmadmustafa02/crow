"""The message that asks a rail to correct what does not agree."""

import hashlib
import json
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from uuid import UUID

from app.domain.enums import DifferenceKind, Rail
from app.domain.institutions import name_of
from app.reconciliation.matching import Difference

RAIL_NAMES = {Rail.ONELINK_IBFT: "1LINK", Rail.RAAST: "Raast"}
_REFERENCE_NAMES = {Rail.ONELINK_IBFT: "RRN", Rail.RAAST: "ID"}


def write_claim(
    rail: Rail, day: date, agreed: int, differences: Sequence[Difference]
) -> str | None:
    """Write the claim from the compared figures alone, or None if there is nothing to claim."""
    wrong = sorted(
        (difference for difference in differences if difference.kind.costs_money),
        # The largest first, as on the screen.
        key=lambda difference: (-difference.gap, difference.position),
    )
    if not wrong:
        return None
    is_one = len(wrong) == 1
    lines = [
        f"To the {RAIL_NAMES[rail]} settlement desk",
        "",
        f"We compared your settlement file for {day.day} {day:%B %Y} with our records. "
        f"{agreed:,} {'payment agrees' if agreed == 1 else 'payments agree'}. "
        f"{'This one does' if is_one else f'These {len(wrong):,} do'} not:",
        "",
        *(
            f"{number}. {_REFERENCE_NAMES[rail]} {difference.reference}, "
            f"{name_of(difference.bank)}: {_explain(difference)}"
            for number, difference in enumerate(wrong, 1)
        ),
        "",
        f"Please check {'it' if is_one else 'them'} and tell us what you correct.",
    ]
    return "\n".join(lines)


def hash_claim(check_id: UUID, claim: str) -> str:
    """Bind the text to its check, so that an approval covers exactly this one (BR-28)."""
    fields = {"reconciliation_id": str(check_id), "claim": claim}
    canonical = json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _explain(difference: Difference) -> str:
    ours, theirs = _money(difference.our_amount), _money(difference.file_amount)
    match difference.kind:
        case DifferenceKind.MISSING:
            return f"{ours} was confirmed to us, but it is not in your file."
        case DifferenceKind.UNKNOWN:
            return f"your file has {theirs}, but we did not send this payment."
        case DifferenceKind.PAID_TWICE:
            return f"your file has {theirs} more than once. We sent it once."
        case DifferenceKind.WRONG_AMOUNT:
            return f"your file has {theirs}, but we sent {ours}."
        case DifferenceKind.REFUNDED:
            return f"your file has {theirs} as paid, but this payment failed."
        case DifferenceKind.FOUND:
            raise ValueError("a payment that was found is not claimed")


def _money(amount: Decimal | None) -> str:
    if amount is None:
        return "nothing"
    return f"PKR {amount:,.0f}" if amount == amount.to_integral_value() else f"PKR {amount:,.2f}"
