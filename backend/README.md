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
`postgresql+psycopg://crow:crow@localhost:5432/crow_test`.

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
| `app/correlation` | Correlates events into payments, tracks their state, links complaints to them |
| `app/cases` | Complaint intake and case creation |
| `app/investigation` | Diagnosing payments; holds the rule baseline the agent is measured against |
| `app/audit` | Hash-chained audit log; `audit.write()` records every state change |
| `migrations/` | Alembic migrations |
