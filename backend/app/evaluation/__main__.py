"""Measure the investigator against the rule baseline: ``python -m app.evaluation``.

Needs an empty, migrated database, and leaves it empty. Without a configured model only the
rules are measured.
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict
from functools import partial
from pathlib import Path

import httpx

from app.agents.investigator import configured_investigator
from app.agents.llm import ModelUnavailableError
from app.core.config import Settings, get_settings
from app.db.session import create_engine
from app.evaluation.report import Report, build_report, describe
from app.evaluation.runner import Result, run_scenarios
from app.evaluation.samples import generate
from app.evaluation.scenario import Scenario, read_scenarios


async def _evaluate(settings: Settings, scenarios: Sequence[Scenario]) -> Report:
    """Evaluate every scenario, or as many as the model stays available for."""
    results: list[Result] = []
    engine = create_engine(settings)
    try:
        async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
            investigator = partial(configured_investigator, settings, client)
            async for result in run_scenarios(engine, scenarios, investigator):
                results.append(result)
    except ModelUnavailableError as error:
        if not results:
            raise
        print(f"Stopped after {len(results)} of {len(scenarios)} cases: {error}", file=sys.stderr)
    finally:
        await engine.dispose()
    return build_report(results, settings.llm_model)


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure the investigator and the rules.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--file", type=Path, help="scenarios, one as JSON on each line")
    source.add_argument("--seed", type=int, default=1, help="generate them from this seed")
    parser.add_argument("--cases", type=int, default=500, help="how many to generate")
    parser.add_argument("--rules-only", action="store_true", help="do not call the model")
    parser.add_argument("--json", type=Path, help="also write the report to this file")
    args = parser.parse_args()

    settings = get_settings()
    if args.rules_only:
        settings = settings.model_copy(update={"llm_url": None, "llm_model": None})
    # psycopg's async mode cannot run on Windows' default Proactor event loop.
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    try:
        scenarios = list(
            read_scenarios(args.file) if args.file else generate(args.seed, args.cases)
        )
        report = asyncio.run(_evaluate(settings, scenarios), loop_factory=loop_factory)
    except (OSError, ValueError, ModelUnavailableError) as error:
        sys.exit(str(error))
    print(describe(report))
    if args.json:
        args.json.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
