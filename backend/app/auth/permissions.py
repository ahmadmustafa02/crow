"""What each role may do (BR-4), from the use-case table of the specification."""

from enum import StrEnum

from app.domain.enums import Role


class Permission(StrEnum):
    READ_CASES = "read_cases"
    """Cases, their payments and timelines, drafted replies and audit entries."""
    DECIDE_REPLIES = "decide_replies"
    VERIFY_AUDIT = "verify_audit"
    EXPORT_EVIDENCE = "export_evidence"
    SEE_AGENTS = "see_agents"
    """Whether agents are running, for the banner every screen shows."""
    PAUSE_AGENTS = "pause_agents"
    RESUME_AGENTS = "resume_agents"
    READ_ANALYTICS = "read_analytics"


_READER = frozenset(
    {
        Permission.READ_CASES,
        Permission.VERIFY_AUDIT,
        Permission.EXPORT_EVIDENCE,
        Permission.SEE_AGENTS,
    }
)
_OFFICER = _READER | {Permission.DECIDE_REPLIES}

PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OFFICER: _OFFICER,
    # The second approval is decided per reply, in ``app.approvals.service``.
    # BR-29: a senior approver may stop the agents, but only an administrator restarts them.
    Role.SENIOR_APPROVER: _OFFICER | {Permission.PAUSE_AGENTS, Permission.READ_ANALYTICS},
    Role.COMPLIANCE_MANAGER: _READER | {Permission.READ_ANALYTICS},
    # Runs the platform, and has no access to what is in a case.
    Role.ADMINISTRATOR: frozenset(
        {
            Permission.VERIFY_AUDIT,
            Permission.SEE_AGENTS,
            Permission.PAUSE_AGENTS,
            Permission.RESUME_AGENTS,
        }
    ),
}
