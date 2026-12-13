"""What each role may do (BR-4), from the use-case table of the specification."""

from enum import StrEnum

from app.domain.enums import Role


class Permission(StrEnum):
    READ_CASES = "read_cases"
    """Cases, their payments and timelines, drafted replies and audit entries."""
    DECIDE_REPLIES = "decide_replies"
    VERIFY_AUDIT = "verify_audit"


_OFFICER = frozenset({Permission.READ_CASES, Permission.DECIDE_REPLIES, Permission.VERIFY_AUDIT})

PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OFFICER: _OFFICER,
    # The second approval is decided per reply, in ``app.approvals.service``.
    Role.SENIOR_APPROVER: _OFFICER,
    Role.COMPLIANCE_MANAGER: frozenset({Permission.READ_CASES, Permission.VERIFY_AUDIT}),
    # Runs the platform, and has no access to what is in a case.
    Role.ADMINISTRATOR: frozenset({Permission.VERIFY_AUDIT}),
}
