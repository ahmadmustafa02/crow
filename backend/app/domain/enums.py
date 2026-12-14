"""Enumerations shared by the database, the API and the agent graph.

Values are lowercase snake_case strings. They are stored as text in PostgreSQL
(guarded by CHECK constraints) and appear verbatim in JSON, so renaming a value
is a breaking change that needs a migration.
"""

from enum import StrEnum


class Rail(StrEnum):
    """The payment rail a transfer travels on."""

    ONELINK_IBFT = "onelink_ibft"
    """Interbank funds transfer through the 1LINK switch."""
    RAAST = "raast"
    """SBP's instant payment system."""
    WALLET = "wallet"
    """Internal transfer between two accounts of the same wallet or EMI."""


class SourceSystem(StrEnum):
    """The system of record an event was read from."""

    WALLET_LEDGER = "wallet_ledger"
    ONELINK = "onelink"
    RAAST = "raast"


class EventType(StrEnum):
    """What a single source record says happened to a payment."""

    INITIATED = "initiated"
    """The sender submitted the transfer."""
    DEBITED = "debited"
    """The sender's account was debited."""
    FORWARDED = "forwarded"
    """The transfer was handed to the switch or rail (the first switch-leg event)."""
    CREDITED = "credited"
    """The beneficiary's account was credited."""
    FAILED = "failed"
    """The switch or beneficiary institution rejected the transfer."""
    TIMED_OUT = "timed_out"
    """The switch reported no response from the beneficiary institution in time."""
    REVERSED = "reversed"
    """The debit was returned to the sender."""


class PaymentState(StrEnum):
    """Lifecycle state of a correlated payment.

    Allowed transitions: ``sent -> in_transit``, ``in_transit -> credited | failed |
    reversed`` and ``failed -> reversed``. Wallet transfers have no switch leg, so they may
    also go straight from ``sent`` to any outcome. Any other transition is held as an
    anomaly rather than applied. Conditions that can hold in any state (stuck, duplicate,
    amount mismatch) are flags on the payment, not states.
    """

    SENT = "sent"
    IN_TRANSIT = "in_transit"
    CREDITED = "credited"
    FAILED = "failed"
    REVERSED = "reversed"

    @property
    def is_terminal(self) -> bool:
        return self in _TERMINAL_PAYMENT_STATES


_TERMINAL_PAYMENT_STATES = frozenset(
    {PaymentState.CREDITED, PaymentState.FAILED, PaymentState.REVERSED}
)


class CorrelationOutcome(StrEnum):
    """What correlation did with an event."""

    NEW_TIMELINE = "new_timeline"
    ATTACHED = "attached"
    IN_REVIEW = "in_review"
    """Plausibly part of a known payment, but a person has to confirm it."""


class CorrelationSignal(StrEnum):
    """A field on which an event and a payment can agree."""

    REFERENCE = "reference"
    AMOUNT = "amount"
    ACCOUNT = "account"
    TIME_WINDOW = "time_window"


class LinkSignal(StrEnum):
    """A detail on which a complaint and a payment can agree."""

    AMOUNT = "amount"
    ACCOUNT = "account"
    TIME = "time"
    INSTITUTION = "institution"
    REFERENCE = "reference"


class ComplaintChannel(StrEnum):
    WHATSAPP = "whatsapp"
    IN_APP = "in_app"
    SMS = "sms"
    EMAIL = "email"
    PHONE = "phone"
    BRANCH = "branch"


class SlaCategory(StrEnum):
    """SBP complaint category, which selects the resolution deadline."""

    CATEGORY_A = "category_a"
    """Simple minor complaint."""
    CATEGORY_B = "category_b"
    """Other minor complaint."""
    MAJOR = "major"


class CaseStatus(StrEnum):
    NEW = "new"
    LINKING = "linking"
    AWAITING_LINK_REVIEW = "awaiting_link_review"
    UNLINKED = "unlinked"
    INVESTIGATING = "investigating"
    DRAFTING = "drafting"
    AWAITING_APPROVAL = "awaiting_approval"
    AWAITING_SENIOR_APPROVAL = "awaiting_senior_approval"
    EXECUTING = "executing"
    MANUAL_HANDLING = "manual_handling"
    RESOLVED = "resolved"
    CLOSED = "closed"


class DiagnosisLabel(StrEnum):
    """Failure types the investigator and the rule baseline can assign.

    The first four may apply together; ``no_fault`` is exclusive.
    """

    STUCK = "stuck"
    REVERSED = "reversed"
    CREDITED_LATE = "credited_late"
    DUPLICATE = "duplicate"
    NO_FAULT = "no_fault"


class Role(StrEnum):
    OFFICER = "officer"
    """Operations Officer."""
    SENIOR_APPROVER = "senior_approver"
    COMPLIANCE_MANAGER = "compliance_manager"
    ADMINISTRATOR = "administrator"


class ActionStatus(StrEnum):
    """Where a drafted reply is between being proposed and being sent."""

    AWAITING_APPROVAL = "awaiting_approval"
    AWAITING_SENIOR_APPROVAL = "awaiting_senior_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    SENT = "sent"
    SUPERSEDED = "superseded"
    """Approved, but the payment had changed since it was drafted, so it was not sent."""


class ApprovalDecision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class RejectionReason(StrEnum):
    WRONG_DIAGNOSIS = "wrong_diagnosis"
    INACCURATE_FACTS = "inaccurate_facts"
    INAPPROPRIATE_TONE = "inappropriate_tone"
    MISSING_INFORMATION = "missing_information"
    OTHER = "other"


class TierTrigger(StrEnum):
    """Why a drafted reply needs a second, senior approval."""

    HIGH_VALUE = "high_value"
    LOW_CONFIDENCE = "low_confidence"
    REPEAT_DISPUTES = "repeat_disputes"
    SEVERAL_LABELS = "several_labels"
    FLAGGED_TEXT = "flagged_text"


class NoticeKind(StrEnum):
    """What a message to the customers of an incident tells them."""

    DELAY = "delay"
    ARRIVAL = "arrival"


class DifferenceKind(StrEnum):
    """How a payment in a rail's settlement file differs from our own record of it."""

    MISSING = "missing"
    """It was confirmed to us, but the file does not have it."""
    UNKNOWN = "unknown"
    """The file has it, but we never sent it."""
    PAID_TWICE = "paid_twice"
    """The file has it more than once."""
    WRONG_AMOUNT = "wrong_amount"
    REFUNDED = "refunded"
    """It failed or was returned, but the file says that it was paid out."""
    FOUND = "found"
    """No answer ever reached us, and the file shows that it was paid out."""

    @property
    def costs_money(self) -> bool:
        return self is not DifferenceKind.FOUND
