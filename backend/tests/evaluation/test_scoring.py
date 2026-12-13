import pytest

from app.domain.enums import DiagnosisLabel
from app.evaluation.scoring import LabelSet, score

STUCK = DiagnosisLabel.STUCK
DUPLICATE = DiagnosisLabel.DUPLICATE
NO_FAULT = DiagnosisLabel.NO_FAULT
REVERSED = DiagnosisLabel.REVERSED


def _set(*labels: DiagnosisLabel) -> LabelSet:
    return frozenset(labels)


# BR-59, worked out by hand.
def test_each_label_is_scored_against_the_rest() -> None:
    scores = score(
        [
            (_set(STUCK), _set(STUCK)),
            (_set(DUPLICATE, STUCK), _set(DUPLICATE)),
            (_set(NO_FAULT), _set(STUCK)),
            (_set(NO_FAULT), _set(NO_FAULT)),
        ]
    )

    stuck = scores.labels[STUCK]
    assert (stuck.precision, stuck.recall, stuck.f1, stuck.cases) == (0.5, 0.5, 0.5, 2)
    no_fault = scores.labels[NO_FAULT]
    assert (no_fault.precision, no_fault.recall) == (1.0, 0.5)
    assert no_fault.f1 == pytest.approx(2 / 3)
    assert scores.labels[DUPLICATE].f1 == 1.0
    assert scores.macro_precision == pytest.approx((0.5 + 1 + 1) / 3)
    assert scores.macro_recall == pytest.approx((0.5 + 0.5 + 1) / 3)
    assert scores.exact_match == 0.5


def test_missed_and_invented_labels_count_and_absent_ones_do_not() -> None:
    scores = score([(_set(STUCK), _set()), (_set(NO_FAULT), _set(NO_FAULT, REVERSED))])

    assert set(scores.labels) == {STUCK, REVERSED, NO_FAULT}
    assert scores.labels[STUCK].recall == 0
    assert scores.labels[REVERSED].precision == 0
    assert scores.macro_recall == pytest.approx(1 / 3)


def test_nothing_to_score_is_an_error() -> None:
    with pytest.raises(ValueError, match="nothing"):
        score([])
