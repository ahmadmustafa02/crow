"""Figures for the people who run operations and answer for them."""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query

from app.analytics import queries
from app.db.session import SessionDep
from app.schemas.analytics import Analytics

router = APIRouter(tags=["analytics"])


@router.get("/analytics")
async def get_analytics(
    session: SessionDep, days: Annotated[int, Query(ge=1, le=366)] = 30
) -> Analytics:
    """Summarise the cases of the last ``days`` days: what went wrong, where, and how fast."""
    since = datetime.now(UTC) - timedelta(days=days)
    return Analytics.model_validate(
        {
            "since": since,
            "cases": await queries.count_cases(session, since),
            "failures": await queries.count_failures(session, since),
            "rails": await queries.count_rails(session, since),
            "stages": await queries.measure_stages(session, since),
        }
    )
