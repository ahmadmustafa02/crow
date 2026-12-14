from itertools import chain
from pathlib import Path

import pytest

from app.domain.enums import DiagnosisLabel, Rail
from app.evaluation.samples import generate
from app.evaluation.scenario import Language, Noise, read_scenarios


def test_a_seed_always_gives_the_same_scenarios() -> None:
    assert list(generate(7, 30)) == list(generate(7, 30))
    assert list(generate(7, 30)) != list(generate(8, 30))


def test_samples_cover_every_label_and_slice() -> None:
    scenarios = list(generate(1, 200))

    assert set(chain.from_iterable(item.labels for item in scenarios)) == set(DiagnosisLabel)
    assert {item.noise for item in scenarios} == set(Noise)
    assert {item.language for item in scenarios} == set(Language)
    assert {item.events[0].rail for item in scenarios} == set(Rail)


def test_scenarios_survive_being_written_to_a_file(tmp_path: Path) -> None:
    scenarios = list(generate(1, 20))
    path = tmp_path / "run.jsonl"
    path.write_text(
        "\n".join(item.model_dump_json() for item in scenarios) + "\n\n", encoding="utf-8"
    )

    assert list(read_scenarios(path)) == scenarios


def test_unusable_line_is_named(tmp_path: Path) -> None:
    good = next(generate(1, 1))
    bad = good.model_copy(update={"payment_event_id": "unknown"})
    path = tmp_path / "run.jsonl"
    path.write_text(f"{good.model_dump_json()}\n{bad.model_dump_json()}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="line 2"):
        list(read_scenarios(path))
