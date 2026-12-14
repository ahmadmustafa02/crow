"""Run the payment simulator: ``crow-sim run --seed 20261020 --n 5000``.

Writes the run to ``--out`` (events, complaints and the true labels), then sends the events
and complaints to Crow's API unless ``--dry-run`` is given.
"""

import argparse
import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

from app.api.events import MAX_BATCH_SIZE
from app.correlation.rules import PAKISTAN_TIME
from app.simulator.generate import DEFAULT_MIX, ORDINARY_MIX, Run, simulate

DEFAULT_START = datetime(2026, 10, 20, tzinfo=PAKISTAN_TIME)


def write(run: Run, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with (out / "events.jsonl").open("w", encoding="utf-8") as file:
        file.writelines(event.model_dump_json() + "\n" for event in run.events())
    with (out / "complaints.jsonl").open("w", encoding="utf-8") as file:
        file.writelines(complaint.model_dump_json() + "\n" for complaint in run.complaints)
    with (out / "scenarios.jsonl").open("w", encoding="utf-8") as file:
        file.writelines(
            json.dumps(scenario, separators=(",", ":")) + "\n" for scenario in run.scenarios()
        )
    with (out / "labels.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                "transaction_id",
                "rail",
                "label",
                "amount",
                "sender_account",
                "paid_at",
                "complaint_id",
            ]
        )
        for label in run.labels:
            writer.writerow(
                [
                    label.transaction_id,
                    label.rail,
                    label.label,
                    label.amount,
                    label.sender_account,
                    label.paid_at.isoformat(),
                    label.complaint_id or "",
                ]
            )


def send(run: Run, api: str) -> None:
    """Deliver the events in source order, then the complaints. Safe to run twice."""
    events = run.events()
    with httpx.Client(base_url=api, timeout=60) as client:
        for start in range(0, len(events), MAX_BATCH_SIZE):
            batch = events[start : start + MAX_BATCH_SIZE]
            client.post(
                "/events/batch", json=[event.model_dump(mode="json") for event in batch]
            ).raise_for_status()
            print(f"events {start + len(batch)}/{len(events)}", end="\r", flush=True)
        print()
        for number, complaint in enumerate(run.complaints, 1):
            client.post("/complaints", json=complaint.model_dump(mode="json")).raise_for_status()
            print(f"complaints {number}/{len(run.complaints)}", end="\r", flush=True)
        print()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="crow-sim", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run_command = commands.add_parser("run", help="generate a run and send it to Crow")
    run_command.add_argument("--seed", type=int, required=True)
    run_command.add_argument("--n", type=int, default=5000, help="payments to make")
    run_command.add_argument(
        "--start",
        type=datetime.fromisoformat,
        default=DEFAULT_START,
        help="first day, for example 2026-10-20T00:00+05:00",
    )
    run_command.add_argument("--days", type=int, default=1, help="days the payments span")
    run_command.add_argument("--api", default="http://localhost:8000")
    run_command.add_argument("--out", type=Path, default=Path("sim-runs"))
    run_command.add_argument(
        "--ordinary", action="store_true", help="a normal day: few failures and no complaints"
    )
    run_command.add_argument("--dry-run", action="store_true", help="only write the files")
    args = parser.parse_args(argv)

    if args.start.tzinfo is None:
        args.start = args.start.replace(tzinfo=PAKISTAN_TIME)
    run = simulate(
        seed=args.seed,
        payments=args.n,
        start=args.start,
        days=args.days,
        mix=ORDINARY_MIX if args.ordinary else DEFAULT_MIX,
        has_complaints=not args.ordinary,
    )
    if run.last_moment > datetime.now(UTC):
        sys.exit("the run would end in the future, which Crow refuses: choose an earlier --start")
    out = args.out / f"seed-{args.seed}"
    write(run, out)
    print(
        f"{args.n} payments, {len(run.complaints)} complaints, "
        f"{sum(1 for label in run.labels if label.complaint_id)} labelled; written to {out}"
    )
    if not args.dry_run:
        send(run, args.api)


if __name__ == "__main__":
    main()
