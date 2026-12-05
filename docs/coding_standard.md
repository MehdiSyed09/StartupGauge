# Coding standard

Rules every member follows. Short on purpose; the reviewer checks them on every pull request.

## Python (backend/app)

- PEP 8. Names in snake_case; classes in PascalCase; constants in UPPER_CASE.
- One folder per area, like the guide's "one Django app per area":
  `module1/` (workspaces, invites, plans, uploads, moderation, console, emails), `profile/` (onboarding and profile),
  `auth.py` (accounts), `agents/`, `retrieval/`, `ingest/`, `llm/`, `evaluation/` (the RAG, Module 3).
- A docstring on every module and on every function that is not obvious from its name, in plain English.
- Every query on startup data filters by the workspace: load a record by its ID **and** the current workspace,
  never by ID alone (`uploads._scoped`, `need_member`, `need_admin`).
- Every route that changes data calls one permission helper first: `need_member(user, write=True)` or
  `need_admin(user)` (the guide's `@workspace_member_required` and `@workspace_admin_required`).
- Every text a user sends goes through `moderation.require_clean` before it is saved or sent to the AI.
- Every feature with a plan limit calls `plans.enforce(workspace, kind)` before it acts.
- Never log passwords, tokens, keys, emails or question text. `db.audit` stores the action, the target and short details;
  `db.usage` stores counts only.
- Errors shown to users are plain sentences, never stack traces.

## TypeScript and JavaScript (frontend/src)

- React function components, one page per file in `pages/`, shared pieces in `components/`.
- Types in `types.ts`; small helpers in `lib/` (`.js` is allowed for plain helpers such as `validate.js`).
- Page text is written in English; the Urdu text lives in `lib/ur.ts`. Sentences with values use `t("... {x} ...", { x })`.
- No inline secrets, no `localStorage` for anything that must be private or shared.

## Writing style (code comments, UI text, docs)

- Simple words, no em dashes, no emojis.
- StartupGauge gives guidance, not legal advice: say so wherever an answer could be taken as advice.

## Git

- `main` always runs. Each feature gets its own branch and is merged by pull request after one other member reviews it.
- Never commit `.env`, `data/secret.key`, `data/keys.json`, the database, `private_media/` or `data/outbox/`
  (all in `.gitignore`).
- Run `Test.bat` before every merge.
