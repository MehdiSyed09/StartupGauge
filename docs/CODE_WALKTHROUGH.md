# Code walkthrough

Read this with the code open. It follows the order things happen: start-up, building the knowledge
base, signing in, onboarding, asking a question, and evaluation. File paths are relative to the project folder.

## 0. Start-up

- `Start_StartupGauge.bat` runs `python run.py`.
- `run.py` starts the FastAPI server (uvicorn) on port 8000 and opens http://localhost:8000.
- `backend/app/config.py` holds every setting with a default. Any of them can be changed in `.env`.
- `backend/app/main.py` on start-up: creates or migrates the database (`store/db.py: init_db`), loads the
  search index (`retrieval/index.py: INDEX.load`), loads the two local models, loads the answer cache and
  the test set (`agents/memory.py: MEMORY.load`), and schedules the weekly evaluation
  (`evaluation/scheduler.py`). The endpoints themselves are in `backend/app/routes/`: `ask.py`, `documents.py`,
  `system.py`, `evaluation.py`. It then serves the API under `/api/...` and the built React site.

## 1. Building the knowledge base (ingest/)

- `corpus/manifest.json` lists every document: id, title, agent (domain), source link.
- `ingest/loaders.py` reads PDF pages (pypdf) or TXT files and cleans the text.
- `ingest/chunker.py` cuts each document into passages of about 220 words with 40 words of overlap and
  keeps the section heading and page numbers for citations.
- `ingest/pipeline.py: build` embeds every passage (`retrieval/models.py: embed_passages`), saves the vectors
  to `data/index/embeddings.npy` and the passages to the `chunks` table. `add_or_replace` and
  `remove_document` handle admin uploads with versioning.
- Command: `python -m scripts.ingest --rebuild` (takes about 25 minutes for 10,700 passages on a laptop).

## 2. Search (retrieval/)

- `models.py`: the embedding model (multilingual-e5-small, adds "query: " and "passage: " prefixes) and the
  cross-encoder reranker (ms-marco-MiniLM-L-6-v2). Both run on the CPU, offline, from `models/local/`.
- `bm25.py`: keyword search written from the BM25 formula, no extra library.
- `index.py`: `SubIndex` is one searchable group (vectors + BM25). `CorpusIndex.load` builds one per agent and
  one over all documents, skipping passages of removed documents. Optional FAISS IVF-Flat or HNSW, optional
  PostgreSQL + pgvector.
- `statutes.py`: where every section of every law starts and ends, read from the text itself, footnotes left out. It gives each
  citation its exact section and lets a question name one ("section 21 of the Companies Act").
- `expand.py`: adds full names for acronyms (PTA, FBR, SECP...).
- `hybrid.py: retrieve` is the heart of search: embed the question, dense search, BM25 search, Reciprocal Rank
  Fusion, rerank the top 30, keep at most 3 passages per document, return the best 6 with all their scores.

## 3. Accounts (auth/, security.py)

- `auth/` holds one file per job: `sessions.py` (cookie, who is signed in), `signin.py`, `recovery.py` (confirm email, reset
  password), `twofactor.py`, `account.py`, `admin.py`. Routes: `/api/auth/signup`, `/signin`, `/google`, `/demo`, `/me`, `/logout`, the account options
  under `/api/account/...` (details, password, settings, devices, two-step verification, activity, export,
  history, delete) and `/api/admin/users` for roles. `current_user` reads the session cookie; `require_admin` guards admin routes.
- `security.py`: `hash_password` and `verify_password` (scrypt), `check_email`, `check_password`, `clean_text`,
  `RateLimiter`, `injection_signals` and `neutralise_passage` (prompt-injection guard), `encrypt` and
  `decrypt` (Fernet) for API keys.

## 4. Onboarding and personalisation (profile/)

- `questions.py`: the 10 questions and their options, plus the Module 1 fields and the 4 steps (`steps.py` saves them).
- `rules.py`: 36 `Rule`s. Each has a title, why it matters, which agent, a search query, a kind (Required,
  Check, Opportunity), a `when` test on the profile, and suggested questions. `match(profile)` returns the
  rules that apply.
- `service.py`: `validate` checks the answers, `derive` works out the segment, the agents that matter, the
  rules and the most related documents, `for_prompt` turns the profile into readable lines for the model,
  `recommended_questions`, and `build_checklist`, which searches the documents for every rule.
- `routes.py`: `/api/onboarding/questions`, `/api/profile`, `/api/checklist`.

## 5. Asking a question (routes/ask.py, chat.py, agents/, llm/)

1. The React page calls `POST /api/ask/stream` (`frontend/src/api.ts: askStream`).
2. `routes/ask.py` loads the founder's profile, the conversation memory (`chat.py: memory`) and their preferences.
   A new chat is created with `chat.py: start`.
3. `agents/orchestrator.py: answer` hands one `Turn` (`agents/result.py`) from step to step. The file reads top to bottom
   in the order things happen, and each step has its own file:

| Step | What it does | File |
|---|---|---|
| `screen` | blocked attempts to change the rules, greetings, off-topic questions, questions about the library itself | `query_router.py`, `library.py` |
| `recall` | an answer given before, if the meaning is the same and it is not too old | `memory.py` |
| `understand` | the question in English and complete on its own ("how long does it last?" becomes "how long does a trade mark last?"), split if it holds several questions | `retrieval/multiquery.py` |
| `search` | all documents by meaning, reranked; a section named in the question is opened directly; a section the evidence points to is fetched too; weak evidence is searched again in other words | `evidence.py`, `lookup.py`, `retrieval/` |
| `write` | the specialists who own the evidence write, one writer merges; sums are worked out by the program | `drafting.py`, `calculator.py`, `llm/prompts.py` |
| `verify_and_finish` | every sentence is checked; sentences that fail go back once to be corrected; a number that is still not in its source is taken out; confidence, related questions, the log | `verifier.py`, `drafting.py: repair`, `result.py` |

4. `llm/providers.py`: `Gemini`, `Groq`, `Ollama` classes with the same `call` method; `LLMChain.generate`
   tries them in order with timeouts, retries and a circuit breaker per provider. Keys are decrypted only in memory.
5. `agents/extractive.py`: the offline answerer, used when no model answers: quotes the best one or two
   sentence windows from the top passages.
   Deep research goes through `agents/research.py: research`, which calls `answer` for each planned question.
   `agents/related.py` suggests what to ask next, `retrieval/authority.py` weighs the cited sources.
6. `chat.py: save_turn` stores the question and answer; `refresh_summary` folds older turns into a summary.
7. The page renders the result with `components/answer/AnswerCard.tsx`.

## 6. Evaluation (evaluation/, scripts/)

- `eval/gold.jsonl`: test questions with the gold document, pages and key facts.
- `eval/silver.jsonl`: 301 questions written by an AI model from single passages, half for tuning and half held out.
  Not reviewed by a person. `eval/compound.jsonl`: 40 two-part messages. `scripts/advanced_rag_eval.py` uses both.
- `evaluation/monitor.py`: quality gate (`eval/baseline.json`), change detection on real questions, grouped knowledge
  gaps; shown on the Model health page. `lab.py`: the RAG lab page.
- `evaluation/metrics.py`: all metric definitions.
- `evaluation/runner.py: run_eval`: runs the test set through retrieval and (optionally) the full pipeline,
  saves a report to `eval/reports/` and the `eval_runs` table.
- `evaluation/dataset.py`: candidate test questions from feedback and new documents.
- `evaluation/scheduler.py`: the weekly run, and the search-only check after start-up when a week was missed.
- `scripts/experiments.py`: the comparison experiments shown on the Experiments page.
- `scripts/calibrate_confidence.py`: teaches the confidence score from questions with a known answer.
- `scripts/relabel_sections.py`: corrects section names in the finished index without rebuilding it.
- `scripts/calibrate.py`: finds the "not found" threshold that best separates in-scope from out-of-scope.
- `scripts/check_rules.py`: checks every checklist rule against the documents for five very different startups.
- `scripts/test_local_ai.py`: asks test questions through the real pipeline with only the local Qwen model on.
- `scripts/write_benchmarks.py`: writes `docs/BENCHMARKS.md` from the saved results.
- `scripts/smoke_test.py`: the whole pipeline with simulated AI models and AI failures.
- `tests/`: fast checks of the rules that need no AI model and no index (`python -m pytest tests`). They run on every push
  with a code check and a type check (`.github/workflows/checks.yml`).

## 7. Frontend (frontend/src)

- `main.tsx` mounts `App.tsx`, which checks the session, shows `LoginPage` or the app, sends new accounts to
  `OnboardingPage`, and draws the top bar with the Admin menu and the account menu.
- Pages: `AskPage`, `StartupPage`, `GuidesPage`, `OnboardingPage`, `AccountPage`, and the admin pages
  `KnowledgePage`, `EvaluationPage`, `ExperimentsPage`, `SystemPage`, `UsersPage`.
- `api.ts`: fetch helpers and the streaming client with reconnect. `auth.ts`: Google button.
- `types.ts`: the shapes of every API response (TypeScript). `lib/format.js` and `lib/validate.js`: small
  JavaScript helpers for dates and form checks.
- `styles.css`: the whole design (navy and teal, Montserrat and Poppins).

## Module 1 (sign up, accounts, workspaces, profile)

1. `auth/signin.py` signs people up. Email accounts get a signed confirmation link (`module1/tokens.py`) sent by
   `module1/emailer.py`; sign-in is refused until it is clicked. `/auth/forgot` and `/auth/reset` do the same for passwords.
2. `current_user` also returns the session's chosen workspace. `module1/workspaces.py: current_workspace` checks the user
   may use it; `need_member` and `need_admin` guard every startup route.
3. Every startup record carries the workspace ID: profile and checklist rows are keyed by it (`profile/routes.py`),
   files by it (`module1/uploads.py`), usage counts by it (`db.usage`).
4. `/api/ask` (`routes/ask.py`) now: content filter, plan limit, then the same RAG pipeline as before, then a usage event.
5. `profile/steps.py` saves the 4-step form step by step and, when steps 1 to 4 are done, runs the original
   `service.validate` and `service.derive`, so the rules checklist and tailored answers work as before.
6. `module1/console.py` holds the super admin console and both analytics pages.
7. In the browser, `lib/i18n.ts` switches the page to Urdu (right to left) using the dictionary in `lib/ur.ts`.
