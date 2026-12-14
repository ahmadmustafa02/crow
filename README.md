# Crow

[![CI](https://github.com/ahmadmustafa02/crow/actions/workflows/ci.yml/badge.svg)](https://github.com/ahmadmustafa02/crow/actions/workflows/ci.yml)

A trust and control layer for payment complaint investigation at EMIs, fintechs and banks.

Crow is a self-hosted service. It ingests payment events from a wallet ledger, the 1LINK
switch and Raast, correlates them into one timeline per payment, links customer complaints
to those payments, and runs a governed AI investigation whose drafted replies are never sent
without an explicit, audited human approval.

## Repository layout

| Path | Contents |
| --- | --- |
| `backend/` | FastAPI service, agent worker, adapters, correlation, route monitoring, reconciliation, audit, SLA, simulator |
| `console/` | React and TypeScript operations console |
| `infra/` | Caddy, the console image, the demo seed script and how to deploy |

## Running it

```sh
cp .env.example .env && docker compose up -d --build && ./infra/seed.sh
```

Then open <http://localhost>. [`infra/README.md`](infra/README.md) covers the demo accounts and
deploying to a server with HTTPS.

## Development

Each component documents its own setup. Start with [`backend/README.md`](backend/README.md),
then [`console/README.md`](console/README.md).

## Contributing

- `main` is protected. Work on a short-lived branch named `<type>/<module>-<topic>`,
  for example `feat/m3-correlation-scoring`, and open a pull request.
- Every pull request needs one approving review from a teammate and a green CI run.
- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/):
  `feat(correlation): score candidate timelines by agreeing signals`.
  Keep commits focused; squash fix-up commits before merging.
- Any change to a shared contract (event schema, domain models, API paths, `audit.write`,
  `control.check`, `sla.deadline`, the LLM provider interface) needs approval from its owner.
