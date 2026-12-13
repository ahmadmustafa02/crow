# Crow console

Where officers see the deadline board, read a case and decide on its reply. React 18,
TypeScript, Vite and TanStack Query.

## Running it

Start the backend first (see [`../backend/README.md`](../backend/README.md)), then:

```sh
npm ci
npm run dev
```

Open <http://127.0.0.1:5173>. The console sends `/api` to `http://127.0.0.1:8000`; set
`CROW_API_URL` for another address. `python -m app.auth.add_user` in the backend adds people.

| Command         | What it does                                          |
| --------------- | ----------------------------------------------------- |
| `npm run lint`  | ESLint and Prettier                                   |
| `npm test`      | Tests                                                 |
| `npm run build` | Checks the types and builds `dist/`                   |
| `npm run types` | Regenerates `src/api/schema.ts` after the API changes |

## How it works

- The access token is kept in memory. The refresh token is in a cookie scripts cannot read, so
  reloading the page keeps people signed in and no token is ever in browser storage.
- Open screens ask for changes every 2 seconds, and analytics every 10. They stop after a minute without activity,
  because each request would otherwise keep the session open past its 30 minute limit.
- Approving and rejecting send the hash of the text on the screen. The API refuses it if the
  text has changed.
- Hiding a button is only a convenience. The API checks every permission.

## Not built yet

Manual review, logging a complaint, bulk decisions, keyboard triage, editing a reply, and the
compliance and administration screens. Nothing shows a control for them.
