# Working on StartupGauge in Cursor

Cursor is VS Code with an AI assistant built in. This guide is for group members who want to read,
change or extend the code. Running the app for a demo still only needs the two .bat files.

## 1. Open the project

1. Install Cursor from https://cursor.com and Python 3.11 or 3.12 (tick "Add python.exe to PATH").
2. Run `Setup_StartupGauge.bat` once.
3. In Cursor: **File, Open Folder**, choose the StartupGauge folder.
4. Install the suggested extensions when asked: Python, Pylance, ESLint.

## 2. Give the AI the right context

Cursor works best when it knows the project's rules. Create the file `.cursor/rules/startupgauge.mdc`
and paste the "Project rules" block from `docs/MASTER_PROMPT.md`. Cursor then follows them in every chat.

When you ask for a change, point it at the files with `@`:
- `@backend/app/agents/orchestrator.py` for the answer pipeline
- `@backend/app/retrieval/hybrid.py` for search
- `@backend/app/llm/prompts.py` for what the model sees
- `@backend/app/profile/rules.py` for "What applies to me"
- `@frontend/src/pages/AskPage.tsx` for the chat screen
- `@docs/ARCHITECTURE.md` so it understands the design first

Good prompts are specific. Instead of "make answers better", write:
"In `@backend/app/profile/rules.py` add a rule for startups that sell food online: it should apply when
activities include food_medicine and customers include consumers, use the standards agent, and search for
'food safety licence registration'. Add one test question for it to `@eval/gold.jsonl`."

## 3. Run and test while you work

Open Cursor's terminal (**View, Terminal**):

| Task | Command |
|---|---|
| Run the server | `python run.py` (then open http://localhost:8000) |
| Quick check that nothing broke | `python -m scripts.smoke_test` |
| Small rules (section numbers, sums, fact check, confidence), 1 second | `python -m pytest tests -q` |
| Code mistakes | `ruff check backend scripts tests` |
| Retriever metrics only (2 minutes, no AI key) | `python -m scripts.run_eval --retrieval-only` |
| Full evaluation | `python -m scripts.run_eval` |
| Rebuild the frontend after changing React code | `cd frontend`, `npm install` (first time), `npm run build` |
| Frontend with live reload | `cd frontend`, `npm run dev`, open http://localhost:5173 (the server must also run) |
| Refit the confidence score after changing documents or the reranker | `python -m scripts.calibrate_confidence` |
| Questions in everyday words | `python -m scripts.founder_voice_eval --show` |
| Recalibrate the "not found" threshold after adding documents | `python -m scripts.calibrate --write` |

The .bat files do the same things for people who do not use a terminal.

## 4. Rules for changes

1. Never paste API keys into code or chat. Put them on the System page or in `.env`.
2. After changing retrieval, prompts or agents, run the retrieval evaluation and compare with the last run
   on the Evaluation page. If Hit@6 or faithfulness drops, undo the change.
3. Keep the text plain: short sentences, no em dashes, no emojis.
4. Do not commit `data/` or `.env` (they hold user data and keys).
5. After changing React code, run `npm run build` so Start_StartupGauge.bat serves the new version.
