import pytest
from pydantic import ValidationError

from app.domain.enums import DiagnosisLabel
from app.schemas.diagnosis import Diagnosis

STUCK = DiagnosisLabel.STUCK
NO_FAULT = DiagnosisLabel.NO_FAULT


def _diagnosis(*labels: DiagnosisLabel) -> Diagnosis:
    return Diagnosis.model_validate(
        {"labels": labels, "confidence": "0.9", "event_ids": [], "source": "test"}
    )


# BR-20.
def test_faults_can_apply_together() -> None:
    labels = (DiagnosisLabel.DUPLICATE, STUCK)

    assert _diagnosis(*labels).labels == labels


@pytest.mark.parametrize("labels", [(), (STUCK, STUCK), (NO_FAULT, STUCK)])
def test_impossible_combination_is_rejected(labels: tuple[DiagnosisLabel, ...]) -> None:
    with pytest.raises(ValidationError):
        _diagnosis(*labels)
