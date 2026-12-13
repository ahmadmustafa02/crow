"""Exporting a case as an evidence pack."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from app import audit
from app.api.current_user import CurrentUserDep
from app.db.session import SessionDep
from app.evidence.pack import build_pack
from app.models import Case, EvidencePack, User
from app.schemas import format_case_reference
from app.schemas.evidence_pack import EvidencePack as EvidencePackSchema

router = APIRouter(tags=["evidence"])

_CASE_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    status.HTTP_404_NOT_FOUND: {"description": "Case not found"}
}


@router.post(
    "/cases/{case_id}/evidence-packs",
    status_code=status.HTTP_201_CREATED,
    responses=_CASE_NOT_FOUND,
)
async def create_pack(
    case_id: UUID, user: CurrentUserDep, session: SessionDep
) -> EvidencePackSchema:
    """Export the case as it is now. Personal details are masked."""
    case = await session.get(Case, case_id)
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="case not found")
    return _describe(await build_pack(session, case, user), user.name)


@router.get("/cases/{case_id}/evidence-packs", responses=_CASE_NOT_FOUND)
async def list_packs(case_id: UUID, session: SessionDep) -> list[EvidencePackSchema]:
    """List a case's exports, newest first."""
    if await session.get(Case, case_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="case not found")
    rows = await session.execute(
        select(EvidencePack, User.name)
        .join(User, User.id == EvidencePack.created_by)
        .where(EvidencePack.case_id == case_id)
        .order_by(EvidencePack.created_at.desc(), EvidencePack.id)
    )
    return [_describe(pack, name) for pack, name in rows]


@router.get(
    "/evidence-packs/{pack_id}",
    response_class=Response,
    responses={
        status.HTTP_200_OK: {"content": {"application/pdf": {}}},
        status.HTTP_404_NOT_FOUND: {"description": "Pack not found"},
    },
)
async def download_pack(pack_id: UUID, user: CurrentUserDep, session: SessionDep) -> Response:
    """Download a pack exactly as it was made. Every download is recorded."""
    row = (
        await session.execute(
            select(EvidencePack.content, EvidencePack.sha256, Case.id, Case.number)
            .join(Case, Case.id == EvidencePack.case_id)
            .where(EvidencePack.id == pack_id)
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="pack not found")
    content, sha256, case_id, number = row
    await audit.write(
        session,
        actor=f"user:{user.id}",
        action="evidence.downloaded",
        case_id=case_id,
        detail={"pack_id": pack_id, "sha256": sha256},
    )
    name = f"{format_case_reference(number)}-evidence.pdf"
    return Response(
        content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )


def _describe(pack: EvidencePack, created_by_name: str) -> EvidencePackSchema:
    return EvidencePackSchema(
        id=pack.id,
        case_id=pack.case_id,
        created_at=pack.created_at,
        created_by=pack.created_by,
        created_by_name=created_by_name,
        sha256=pack.sha256,
    )
