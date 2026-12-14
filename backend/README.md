# Crow backend

FastAPI service, agent worker and domain modules. Python 3.12, managed with
[uv](https://docs.astral.sh/uv/).

## Setup

```sh
uv sync
cp .env.example .env          # then point CROW_DATABASE_URL at a PostgreSQL 16 database
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --reload
```

On Windows keep `--reload`: without it uvicorn uses the Proactor event loop, which
psycopg's async driver does not support. Containers run on Linux and are unaffected.

## Demo data

Crow polls each payment source that has an address in `.env`. The example file points at
mock sources, which hold one transfer that got stuck 45 minutes before they started:

```sh
uv run uvicorn app.mocks.server:create_app --factory --port 8001
uv run python -m app.mocks.complain    # once the API has polled; prints the new case
```

Start from an empty database: restarting the mock sources moves the transfer's times, but
records already stored are never changed.

## Simulated traffic

The simulator makes payments on the wallet, 1LINK and Raast with known failures (stuck,
reversed, duplicate charge, credited late) and complaints about them, including decoys about
payments that went through. Records pass through the real adapters, so Crow receives exactly
what live sources would send.

```sh
uv run crow-sim run --seed 20261020 --n 5000             # sends to http://localhost:8000
uv run crow-sim run --seed 20261020 --n 5000 --dry-run   # only writes the files
```

Each run is written to `sim-runs/seed-<seed>/`: `events.jsonl`, `complaints.jsonl`,
`labels.csv` with the true label of every payment, and `scenarios.jsonl`, one complaint with
its events and true label per line, which the investigator's evaluation reads with `--file`. The same seed
always gives the same files, and sending a run twice changes nothing. Payments start on
20 October 2026 unless `--start` says otherwise; a run may not end in the future.

## Agent runs

Each linked case runs as a LangGraph graph (`app/agents/graph.py`) that stops until a person
decides on the drafted reply. Its progress is saved in the `agent_runs` schema after every
step, so a waiting case survives a restart. LangGraph creates those tables itself when the
service starts; Alembic only creates the schema.

The approved template for a finding decides which facts the customer is told. With a language
model configured, the model writes the reply from those facts; without one, or while it cannot be
reached, the template itself is the reply. Either way every sentence is checked against the payment's events, and a draft that
fails is written again at most twice before the case goes to a person. The audit log keeps which
of the two wrote the reply. Nothing is really sent yet.

## Using a language model

Fixed rules make the finding and templates the reply until a language model is configured. Any
service with the OpenAI chat completions API works, including Gemini, Groq, OpenRouter and a
local Ollama:

```sh
CROW_LLM_URL=https://api.openai.com/v1
CROW_LLM_MODEL=<model name>
CROW_LLM_API_KEY=<key>
```

The model gets the complaint and the payment's timeline, and can search the same account's other
payments. Account numbers, references, CNICs and phone numbers are not sent; names in a complaint
are. A finding that the records contradict is sent back to the model, and after 6 answers without
a proved one the case goes to a person. While the service cannot be reached the rules decide
again, and it is tried again a minute later. The console shows which of the two made each
finding, and the audit log keeps the steps.

## Stopping the agents

`POST /agents/pause` stops every run before its next step; `POST /agents/resume` lets them
continue from where they stopped. Both need a reason and are written to the audit log. A
senior approver or an administrator may pause, and only an administrator may resume (BR-29).
`GET /agents/status` says who changed it, when and why.

The switch lives in Redis at `CROW_REDIS_URL`. If Redis cannot be read the agents stay
paused. Without the setting the agents always run, which production refuses. At most 30
replies are drafted a minute (BR-51); the rest wait their turn, oldest case first.

## Measuring the investigator

`python -m app.evaluation` runs complaints with known answers through correlation, linking and
investigation, and prints precision and recall for the agent next to the rule baseline (BR-59).
It needs an empty, migrated database of its own, and rolls every case back:

```sh
export CROW_DATABASE_URL=postgresql+psycopg://crow:crow@localhost:5432/crow_eval
uv run alembic upgrade head
uv run python -m app.evaluation --cases 500 --seed 1
```

Without a configured model only the rules are measured. The scenarios are generated until the
payment simulator exists; `--file` reads its runs instead, one `Scenario` from
`app/evaluation/scenario.py` as JSON on each line. Change prompts and thresholds on other seeds
than the ones you report.

## Signing in

There is no default account. Add one, which asks for a password of at least 12 characters with
a letter and a digit:

```sh
uv run python -m app.auth.add_user hira.javed@kestrelpay.example "Hira Javed" officer
```

`POST /auth/sign-in` returns an access token for the `Authorization: Bearer` header, valid for
5 minutes, and sets a cookie that `POST /auth/refresh` uses to issue the next one. Who may call
what is listed in `app/api/access.py`; a new endpoint is refused until it is added there.

`/events` and `/complaints` are called by other systems and have no access control yet.

## Evidence packs

`POST /cases/{id}/evidence-packs` exports a case as a PDF, stores it and writes its SHA-256 to
the audit log. `GET /evidence-packs/{id}` downloads exactly that file. Accounts, phone numbers
and CNICs are masked; names a customer wrote in a message are not.

The packs are not digitally signed yet, and say so on every page. Urdu script is printed as
`[not printable]`, because the PDF's built-in fonts do not cover it.

## Migrations

Change the models in `app/models`, then generate and review a migration:

```sh
uv run alembic revision --autogenerate -m "add dispute filings"
uv run alembic upgrade head
uv run alembic check        # fails if the models and migrations have drifted
```

Autogenerate does not see triggers, functions or data changes; write those by hand.
Never edit a migration that has been merged to `main`; add a new one.

## Checks

These are the same checks CI runs; run them before pushing.

```sh
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

Tests under `tests/integration` need a disposable PostgreSQL database and are skipped
unless `CROW_TEST_DATABASE_URL` is set, for example
`postgresql+psycopg://crow:crow@localhost:5432/crow_test`. Tests of the agents' switch
need a Redis database they may empty, set in `CROW_TEST_REDIS_URL`, for example
`redis://localhost:6379/15`.

## Layout

| Package | Responsibility |
| --- | --- |
| `app/api` | HTTP routers |
| `app/core` | Settings and cross-cutting utilities |
| `app/db` | Declarative base, engine and session handling |
| `app/domain` | Enumerations and value types shared across modules |
| `app/models` | SQLAlchemy ORM models (the database contract) |
| `app/schemas` | Pydantic models (the API and inter-module contract) |
| `app/adapters` | Reads the payment sources and normalises their records into events |
| `app/mocks` | Stand-ins for those sources, run as a separate application |
| `app/simulator` | Seeded payment traffic with known failures and its true labels (`crow-sim`) |
| `app/correlation` | Correlates events into payments, tracks their state, links complaints to them |
| `app/cases` | Complaint intake and case creation |
| `app/investigation` | Diagnosing payments; holds the rule baseline the agent is measured against |
| `app/evaluation` | Scores the investigator and the rule baseline on complaints with known answers |
| `app/agents` | Runs each linked case as a graph: diagnose, draft, verify, wait for approval |
| `app/board` | Lists cases by urgency, with each one's deadline |
| `app/sla` | SBP deadlines in working days, the holiday calendar and urgency bands |
| `app/evidence` | Exports a case as a PDF with personal details masked |
| `app/analytics` | Counts failure types and rails, and measures how long cases take |
| `app/approvals` | Records decisions on drafted replies and sends the approved ones |
| `app/auth` | Staff accounts, sign-in, sessions and what each role may do |
| `app/audit` | Hash-chained audit log; `audit.write()` records every state change |
| `migrations/` | Alembic migrations |
