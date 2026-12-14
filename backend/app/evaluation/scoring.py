"""Precision and recall per label (BR-59)."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from statistics import fmean

from app.domain.enums import DiagnosisLabel

type LabelSet = frozenset[DiagnosisLabel]


@dataclass(frozen=True, slots=True)
class LabelScore:
    precision: float
    recall: float
    f1: float
    cases: int
    """How many cases really have the label."""


@dataclass(frozen=True, slots=True)
class Scores:
    labels: dict[DiagnosisLabel, LabelScore]
    macro_precision: float
    macro_recall: float
    exact_match: float
    """Share of cases whose labels are all right, with none missing."""


def score(answers: Sequence[tuple[LabelSet, LabelSet]]) -> Scores:
    """Score pairs of true and predicted labels, each label against the rest.

    A label that neither occurs nor is predicted has no precision or recall, so it is left
    out of the averages. One that is never predicted although it occurs scores 0.
    """
    if not answers:
        raise ValueError("there is nothing to score")
    labels = {
        label: _score_label(
            [label in truth for truth, _ in answers], [label in found for _, found in answers]
        )
        for label in DiagnosisLabel
        if any(label in truth | found for truth, found in answers)
    }
    return Scores(
        labels=labels,
        macro_precision=_mean([item.precision for item in labels.values()]),
        macro_recall=_mean([item.recall for item in labels.values()]),
        exact_match=_mean([truth == found for truth, found in answers]),
    )


def _score_label(truth: Sequence[bool], found: Sequence[bool]) -> LabelScore:
    both = sum(is_true and is_found for is_true, is_found in zip(truth, found, strict=True))
    precision = both / sum(found) if any(found) else 0.0
    recall = both / sum(truth) if any(truth) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if both else 0.0
    return LabelScore(precision, recall, f1, sum(truth))


def _mean(values: Collection[float]) -> float:
    return fmean(values) if values else 0.0
