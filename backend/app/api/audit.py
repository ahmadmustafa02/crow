"""Read access to the audit log. Entries are only ever written by the service itself."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app import audit
from app.db.session import SessionDep
from app.models import AuditEntry, Case
from app.schemas.audit import AuditRecord, AuditVerification

router = APIRouter(tags=["audit"])


@router.get("/audit/verify")
async def verify_chain(session: SessionDep) -> AuditVerification:
    """Recompute every hash in the audit chain and report the first broken entry.

    A broken chain is a successful check with ``is_valid: false``, not an HTTP error.
    """
    return AuditVerification.model_validate(await audit.verify(session))


@router.get(
    "/cases/{case_id}/audit",
    responses={status.HTTP_404_NOT_FOUND: {"description": "Case not found"}},
)
async def list_case_entries(case_id: UUID, session: SessionDep) -> list[AuditRecord]:
    """List a case's audit entries, oldest first."""
    if await session.get(Case, case_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="case not found")
    entries = await session.scalars(
        select(AuditEntry).where(AuditEntry.case_id == case_id).order_by(AuditEntry.seq)
    )
    return [AuditRecord.model_validate(entry) for entry in entries]
