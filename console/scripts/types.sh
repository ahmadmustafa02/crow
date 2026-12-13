#!/bin/sh
# Regenerate src/api/schema.ts from the backend's OpenAPI description.
set -e
cd "$(dirname "$0")/.."
schema=$(mktemp)
trap 'rm -f "$schema"' EXIT
# The address is never connected to: describing the API needs no database.
(cd ../backend && CROW_DATABASE_URL=postgresql+psycopg://unused@localhost/unused uv run python -c \
  'import json; from app.main import create_app; print(json.dumps(create_app().openapi()))') >"$schema"
npx openapi-typescript "$schema" -o src/api/schema.ts
npx prettier --write src/api/schema.ts
