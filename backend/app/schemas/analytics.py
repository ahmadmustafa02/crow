from pydantic import Field

from app.analytics.queries import CaseStage
from app.domain.enums import DiagnosisLabel, Rail
from app.domain.types import UtcDatetime
from app.schemas.base import ReadModel


class CaseCounts(ReadModel):
    received: int
    linked: int = Field(description="Cases whose payment is known.")
    diagnosed: int = Field(description="Cases with a finding.")


class FailureCount(ReadModel):
    label: DiagnosisLabel
    cases: int


class RailCount(ReadModel):
    rail: Rail
    cases: int = Field(description="Complaint cases about a payment on this rail.")
    payments: int = Field(description="Payments that started in the period.")
    stuck_payments: int = Field(description="Those of them that are stuck now.")


class StageTime(ReadModel):
    """Time from the complaint until a case reached a stage, nights and weekends included."""

    stage: CaseStage
    cases: int = Field(description="Cases that have reached the stage.")
    median_seconds: float | None = Field(description="Null if no case has.")
    p90_seconds: float | None = Field(description="9 in 10 cases were at least this fast.")


class Analytics(ReadModel):
    since: UtcDatetime
    cases: CaseCounts
    failures: list[FailureCount] = Field(
        description="Cases per label of their latest finding. One with two labels counts twice."
    )
    rails: list[RailCount]
    stages: list[StageTime]
