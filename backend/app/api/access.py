"""Who may call which endpoint.

Every router except ``health`` is included with :func:`authorise`, and each of its endpoints
is listed here. One that is missing is refused, so forgetting it cannot leave it open.
"""

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api import (
    agents,
    analytics,
    audit,
    auth,
    board,
    cases,
    complaints,
    control_room,
    demo,
    drafts,
    events,
    evidence,
    payments,
    reconciliation,
)
from app.auth.permissions import PERMISSIONS, Permission
from app.auth.sessions import find_active_user
from app.auth.tokens import read_access_token
from app.db.session import SessionDep

PUBLIC: frozenset[Callable[..., Any]] = frozenset(
    {
        auth.sign_in,
        auth.refresh,
        auth.sign_out,
        # TODO(Saad): called by other systems, not by people. The specification asks for
        # an HMAC signature on them; until then anyone who can reach the API can use them.
        events.ingest_event,
        events.ingest_batch,
        complaints.register_complaint,
        # The customer's phone in the live demo. Its code, made by an officer, is the key.
        demo.get_chat,
        demo.pay_from_phone,
        demo.complain_from_phone,
    }
)

NEEDS: dict[Callable[..., Any], Permission] = {
    agents.get_status: Permission.SEE_AGENTS,
    agents.pause: Permission.PAUSE_AGENTS,
    agents.resume: Permission.RESUME_AGENTS,
    analytics.get_analytics: Permission.READ_ANALYTICS,
    audit.verify_chain: Permission.VERIFY_AUDIT,
    audit.list_case_entries: Permission.READ_CASES,
    board.list_cases: Permission.READ_CASES,
    board.get_summary: Permission.READ_CASES,
    cases.get_case: Permission.READ_CASES,
    cases.get_baseline: Permission.READ_CASES,
    cases.get_sla: Permission.READ_CASES,
    payments.get_timeline: Permission.READ_CASES,
    control_room.get_control_room: Permission.READ_CASES,
    control_room.approve_message: Permission.DECIDE_REPLIES,
    reconciliation.list_checks: Permission.READ_CASES,
    reconciliation.get_check: Permission.READ_CASES,
    reconciliation.check_file: Permission.DECIDE_REPLIES,
    reconciliation.approve_claim: Permission.DECIDE_REPLIES,
    # The demo ends with a decision on the reply, so it is for those who may take one.
    demo.get_demo_status: Permission.DECIDE_REPLIES,
    demo.add_phone: Permission.DECIDE_REPLIES,
    demo.get_phone: Permission.DECIDE_REPLIES,
    demo.start_round: Permission.DECIDE_REPLIES,
    demo.get_traffic: Permission.DECIDE_REPLIES,
    demo.change_traffic: Permission.DECIDE_REPLIES,
    demo.get_settlement_file: Permission.DECIDE_REPLIES,
    drafts.list_drafts: Permission.READ_CASES,
    drafts.approve_draft: Permission.DECIDE_REPLIES,
    drafts.reject_draft: Permission.DECIDE_REPLIES,
    evidence.create_pack: Permission.EXPORT_EVIDENCE,
    evidence.list_packs: Permission.EXPORT_EVIDENCE,
    evidence.download_pack: Permission.EXPORT_EVIDENCE,
}

_bearer = HTTPBearer(auto_error=False)


async def authorise(
    request: Request,
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    """Let the request through if its user's role allows it, and remember the user."""
    endpoint = request.scope["endpoint"]
    if endpoint in PUBLIC:
        return
    session_id = (
        read_access_token(credentials.credentials, request.app.state.token_secret)
        if credentials
        else None
    )
    user = await find_active_user(session, session_id) if session_id else None
    if user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="sign in first",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if NEEDS.get(endpoint) not in PERMISSIONS[user.role]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="your role cannot do this")
    request.state.user = user
