"""Turning results into the figures the specification asks for (BR-59)."""

from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.enums import DiagnosisLabel
from app.evaluation.runner import Result
from app.evaluation.scenario import Language, Noise
from app.evaluation.scoring import Scores, score

_UNKNOWN = (None, None)


@dataclass(frozen=True, slots=True)
class Slice:
    complaints: int
    scored: int
    """Those that were linked to a payment, and so were diagnosed."""
    rules: Scores | None
    agent: Scores | None


@dataclass(frozen=True, slots=True)
class Report:
    scenarios: int
    left_for_a_person: int
    """Complaints that were not linked. Neither side diagnosed them, so they are not scored."""
    wrong_payment: int
    """Complaints linked to the wrong payment. They are scored like any other."""
    model: str | None
    no_finding: int
    """Cases in which the agent reached no proved finding. They count as missed."""
    slices: dict[str, Slice]


def build_report(results: Sequence[Result], model: str | None) -> Report:
    """Score the rules and the agent on the same cases: all of them, and each slice."""
    linked = [result for result in results if result.is_linked]
    slices = {"all": list(results)}
    slices |= {noise: [item for item in results if item.scenario.noise is noise] for noise in Noise}
    slices |= {
        language: [item for item in results if item.scenario.language is language]
        for language in Language
    }
    # Complaints about payments that went well.
    slices["decoys"] = [
        item for item in results if item.scenario.labels == (DiagnosisLabel.NO_FAULT,)
    ]
    return Report(
        scenarios=len(results),
        left_for_a_person=len(results) - len(linked),
        wrong_payment=sum(not result.is_right_payment for result in linked),
        model=model,
        no_finding=sum(result.by_agent == frozenset() for result in linked),
        slices={name: _score_slice(members) for name, members in slices.items() if members},
    )


def _score_slice(results: Sequence[Result]) -> Slice:
    linked = [result for result in results if result.is_linked]
    truth = [frozenset(result.scenario.labels) for result in linked]
    by_rules = [result.by_rules for result in linked]
    by_agent = [result.by_agent for result in linked if result.by_agent is not None]
    return Slice(
        complaints=len(results),
        scored=len(linked),
        rules=score(list(zip(truth, by_rules, strict=True))) if linked else None,
        agent=score(list(zip(truth, by_agent, strict=True))) if by_agent else None,
    )


def describe(report: Report) -> str:
    """Lay the report out as text, the rules next to the agent."""
    reached = f"{report.model}, without a proved finding in {report.no_finding} cases"
    lines = [
        f"Complaints: {report.scenarios}, of which {report.left_for_a_person} were left for a "
        f"person to link and {report.wrong_payment} were linked to the wrong payment",
        f"Agent: {reached if report.model else 'not measured'}",
    ]
    for name, part in report.slices.items():
        sides = (part.rules, part.agent)
        lines += ["", f"{name}: {part.scored} of {part.complaints} complaints scored"]
        if part.scored == 0:
            continue
        lines.append(_row("", "rules", "", "agent", ""))
        lines.append(_row("", "precision", "recall", "precision", "recall"))
        if name == "all":
            lines += [_row(label, *_label_cells(sides, label)) for label in DiagnosisLabel]
        macro = [
            value
            for side in sides
            for value in ((side.macro_precision, side.macro_recall) if side else _UNKNOWN)
        ]
        lines.append(_row("macro average", *map(_percent, macro)))
        exact = [side.exact_match if side else None for side in sides]
        lines.append(_row("all labels right", "", _percent(exact[0]), "", _percent(exact[1])))
    return "\n".join(line.rstrip() for line in lines)


def _label_cells(sides: Sequence[Scores | None], label: DiagnosisLabel) -> list[str]:
    scores = [side.labels.get(label) if side else None for side in sides]
    return [
        _percent(value)
        for item in scores
        for value in ((item.precision, item.recall) if item else _UNKNOWN)
    ]


def _percent(value: float | None) -> str:
    return "-" if value is None else f"{value:.1%}"


def _row(title: str, *cells: str) -> str:
    return f"{title:<20}" + "".join(f"{cell:>11}" for cell in cells)
