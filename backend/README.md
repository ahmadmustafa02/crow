# Crow backend

FastAPI service, agent worker and domain modules. Python 3.12, managed with
[uv](https://docs.astral.sh/uv/).

## Setup

```sh
uv sync
cp .env.example .env          # then point CROW_DATABASE_URL at a PostgreSQL 16 database
uv run uvicorn app.main:create_app --factory --reload
```

## Checks

These are the same checks CI runs; run them before pushing.

```sh
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

## Layout

| Package | Responsibility |
| --- | --- |
| `app/api` | HTTP routers |
| `app/core` | Settings and cross-cutting utilities |
| `app/db` | Declarative base, engine and session handling |
