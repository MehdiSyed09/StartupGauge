# Requirements audit

Every item from the upgrade list, where it is, and how it was checked. "Done" means built and tested in
this version. "Partly" means built, with a limit stated honestly.

## Items that were partly done before

| # | Requirement | Status | Where | Proof |
|---|---|---|---|---|
| 1 | Inconsistent results ("upar 3, neeche 6"): top-3 vs top-6 | Done | Experiments: Top-3 vs top-6 | top 3 = first 3 of top 6 in 50/50 questions; same question, same passages 50/50; paraphrases 19/20 correct |
| 2 | Indexing: IVF-Flat and HNSW, compare with flat | Done | `retrieval/index.py` (VECTOR_INDEX), Experiments: Flat vs IVF-Flat vs HNSW | speed and recall for FAISS flat, IVF, HNSW and pgvector HNSW, IVFFlat; 10.7k and 100k passages |
| 3 | Long context, memory, guardrails, optimisation (question embeddings cached and shared by router and search; agents search in parallel) | Done | `chat.py` (last 6 messages + running summary), `llm/prompts.py` (fixed budget), `security.py` + orchestrator (injection guard), parallel per-agent search, cache | smoke test 10 to 12 |
| 4 | Ollama / Qwen: install, test, measure | Done | `Setup_StartupGauge.bat` (installs Ollama, downloads qwen2.5:3b, then runs `scripts/test_local_ai.py`), Ollama provider in `llm/providers.py`, Experiments: Local model | the real Ollama provider code answered test questions end to end (Ollama's API served by llama.cpp with the same Qwen file, because the Ollama program could not be installed on our build machine); a sampled evaluation run with only Qwen is on the Evaluation page (trigger "local-qwen"); on your laptop `Setup_StartupGauge.bat` repeats the test with real Ollama |
| 5 | Data management: admin-only control, versions, update policy, access | Done | Knowledge base page, `ingest/pipeline.py`, `docs/DATA_POLICY.md` | upload, same-file refusal, new version, remove, audit log tested |
| 6 | Security: encrypted keys, input checks, rate limits, review | Done | `security.py`, `auth/`, `docs/SECURITY.md` | tests listed in SECURITY.md section 5 |
| 7 | Folder structure tied to security, documented | Done | `docs/SECURITY.md` section 1, `.gitignore` | user data only in `data/`; zip ships it empty |
| 8 | Separate RAG per agent | Done | `retrieval/index.py` SubIndex per agent | System page: 6 separate agent indexes |
| 9 | Code walkthrough | Done | `docs/CODE_WALKTHROUGH.md` | |
| 10 | Timeouts and generator metrics with real Gemini and Groq | Partly | timeouts, retries, circuit breaker in `llm/providers.py`; local model timeout raised to 300 s | smoke test 3 to 7 pass; generator metrics measured with a real model (Qwen, local-qwen run); the Gemini and Groq run needs your keys: add them on the System page, then `Run_Evaluation.bat` |
| 11 | Google sign-in on localhost:8000 with the right headers | Partly | `auth/`, `auth.ts`, `docs/GOOGLE_SIGN_IN.md`, app opens at http://localhost:8000 | tested: Google's button loads and renders on localhost:8000 with our headers, and forged tokens are refused; the final click-through needs your free Client ID |

## Items that were missing

| # | Requirement | Status | Where | Proof |
|---|---|---|---|---|
| 12 | Vector database comparison (Pinecone, ChromaDB, pgvector and others) on our documents | Done | Experiments: Vector database comparison | NumPy, FAISS, ChromaDB, Qdrant, pgvector measured; Pinecone compared on features (needs a paid cloud account) |
| 13 | Multilingual embeddings and re-embedding | Done | `retrieval/models.py` (multilingual-e5-small), knowledge base rebuilt, Urdu text shown right to left in a Nastaliq font | Urdu Hit@6 0.15 to 0.90 on the same passages; English unchanged or better; offline Urdu answers now picked by the multilingual model (key facts 0.25 to 0.475) |
| 14 | With vs without context (plain Gemini vs our RAG) | Partly | Experiments: With vs without context (Qwen, done); Experiments: Plain AI model vs StartupGauge (`scripts/experiments.py --only plain`, runs with Gemini as soon as a key is set, also inside `Run_Experiments.bat`) | Qwen: key facts 0.95 with documents vs 0.38 from memory, invented numbers only without context; the Gemini version needs your key |
| 15 | Detailed master prompt | Done | `docs/MASTER_PROMPT.md` | |
| 16 | Cursor guide | Done | `docs/CURSOR_GUIDE.md` | |
| 17 | "What applies to me" checklist with section and page | Done | My startup page, `profile/rules.py` (36 rules) | each item shows the law, section, page and quoted text; `scripts/check_rules.py` found a passage for every rule for 5 different startups (wearables, software exporter, fintech, food brand, edtech); a note appears when a province's own law is not in the knowledge base |

## Sir Waleed's list

| # | Requirement | Status | Where |
|---|---|---|---|
| 18 | Best, human answers, plain content, no em dashes | Done | prompt rule 5 (direct answer, meaning, next step), `clean_output`; whole project scanned for em dashes and emojis |
| 19 | Full login and sign-up with proper checks | Done | Sign in page; checks in browser (`lib/validate.js`) and server (`security.py`); lockout after 5 tries |
| 20 | Google sign-up and a demo that asks name, occupation and more | Done (Google live test needs your Client ID) | demo asks name, occupation, organisation, city, what they want to find out |
| 21 | Account deletion and other account options (researched) | Done | Account page: details, password, two-step verification with backup codes, devices signed in, account activity, language and length, download my data, clear history, sign out everywhere, delete; admin Users and roles page; research in `docs/ACCOUNT_OPTIONS.md`; tested by `scripts/api_test.py` |
| 22 | About 10 onboarding questions compared with the database to build a profile | Done | Onboarding page, `profile/service.py: derive` (rules table + meaning search over the documents) |
| 23 | Answers tailored to the profile (for example a wearables startup) | Done | profile in every prompt, routing bonus, checklist; wearables example in README |
| 24 | Update the databases | Done | 79 documents (was 51), about 10,780 passages; added this round: Punjab and Balochistan consumer protection acts |
| 25 | Profile shows laws and standards, recommended questions, investor questions, finding investors, pitch deck | Done | My startup page + Guides page |
| 26 | RAG at the core, strong databases | Done | embeddings + reranker as the core, BM25 as a measured helper (Experiments: Which search parts matter), per-agent indexes, SQLite or pgvector |
| 27 | React + TypeScript + JavaScript, not Streamlit | Done | `frontend/src` (.tsx pages, .ts types and API, .js helpers) |
| 28 | Multi-agent with personas, not 20 to 25 agents | Done | 6 personas in `agents/registry.py` |
| 29 | MoE vs multi-agent, decision remembered | Done | `docs/ARCHITECTURE.md` section 2 |
| 30 | Context engineering with explainability (reason with the answer) | Done | "Why:" line under every answer + "Why this answer?" panel |
| 31 | Scaling without losing accuracy or memory | Done | per-agent indexes, HNSW switch point measured, chat summary, `docs/ARCHITECTURE.md` section 6 |
| 32 | Robust pipeline (internet drops mid-answer) | Done | stream reconnect by request id, provider fallback, offline answers |
| 33 | Evaluation with concrete proof | Done | Evaluation page, `eval/reports/`, `docs/BENCHMARKS.md` |
| 34 | Retriever and generator metrics and how to check them | Done | `docs/ARCHITECTURE.md` section 8, `evaluation/metrics.py` |
| 35 | Authoritative sources | Done | `docs/DATA_POLICY.md` section 2, source link on every document |
| 36 | Better UI and UX, properly organised, no emojis or AI hints | Done | top navigation, separate pages, account menu, admin menu |

## Module 1 build guide (sign up, accounts and profile)

Details in `docs/MODULE1.md`; every difference from the guide (Django to FastAPI + React) in `docs/decisions.md`.

| # | Guide step | Status | Where | Proof |
|---|---|---|---|---|
| 37 | Coding rules, decisions log | Done | `docs/coding_standard.md`, `docs/decisions.md` | |
| 38 | One-click files, Test.bat | Done | `Setup_StartupGauge.bat`, `Start_StartupGauge.bat`, `Test.bat` | |
| 39 | 11 tables, 4 plans created on a fresh database | Done | `backend/app/store/db.py`, `module1/plans.py` | ER diagram and data dictionary |
| 40 | Sign up with terms, mandatory email verification (3 days, resend), login with remember me, one general error, reset link (1 hour, once), 10-character passwords, logout, account settings with language and delete rules, usage and audit events, EN/UR emails | Done | `auth/`, `module1/emailer.py`, `module1/tokens.py`, `LoginPage.tsx`, `AuthPages.tsx` | `module1_test` sign up and login (19 checks) |
| 41 | Workspaces, switcher, isolation, member and admin checks, members page, last admin rule, settings (rename, plan, delete by typing the name), audit | Done | `module1/workspaces.py`, `WorkspacePages.tsx`, top bar | isolation, roles, last admin (21 checks) |
| 42 | Invitations: token, 7 days, accept page for every case, pending list with resend and revoke, 20 a day, audit and usage | Done | `module1/workspaces.py`, `AuthPages.tsx` (invite page) | invitations (10 checks) |
| 43 | Plans page, `check_limit`, blocked message with the date, usage bar, calendar months, downgrade rule | Done | `module1/plans.py`, `PlansPage`, `UsageBar` on My startup | plan limits (8 checks) |
| 44 | Private uploads: type checked from content, size and number limits, file name filtered, private storage, scoped download, list, delete from disk, status "stored" for Module 3 | Done | `module1/uploads.py`, `FilesPage.tsx` | uploads (6 checks) + isolation |
| 45 | Content filter: about 50 English and Urdu terms, normalised whole-word match, 5-minute cache, on chat, workspace and startup names, profile text, file names; logs term and workspace only | Done | `module1/moderation.py` | content filter (8 checks) |
| 46 | English/Urdu switch saved on the account, right to left with Noto Nastaliq Urdu, emails in the chosen language | Done | `lib/i18n.ts`, `lib/ur.ts`, `emailer.py` | language (3 checks) + browser check of `dir="rtl"`; Urdu text needs a native speaker's proofread |
| 47 | Super admin console: totals, users by email, deactivate user or workspace, revoke all invites, plans, blocked words, read-only audit log and usage events, Knowledge base and Run test set | Done | `module1/console.py`, `ConsolePage.tsx` | console (10 checks) |
| 48 | Workspace analytics (30-day questions, limits, member sign-ins, uploads by status) and platform analytics (sign-ups, active workspaces, plan mix, blocked attempts, average questions; IDs only), CSV on every chart | Done | `module1/console.py`, `AnalyticsPage.tsx` | |
| 49 | 4-step onboarding + optional investors step, "Not sure" everywhere, progress bar, save per step with resume, validation per field, hints, conditional fields, filter on free text, summary with Edit, banner until finished | Done | `profile/steps.py`, `profile/questions.py`, `OnboardingPage.tsx` | onboarding (18 checks) |
| 50 | Profile cards with completeness, edits logged with old and new values, `profile_as_text` | Done | `profile/steps.py` | onboarding checks |
| 51 | Tests for every area in the guide's table, report deliverables | Done | `scripts/module1_test.py`, `docs/diagrams/`, `docs/module1_test_results.md` | 105 of 105 pass |

Not done by us (team tasks from step 1): the GitHub organisation, Neon account and branch rules; screenshots of every page
a native Urdu speaker's check of the translations; a test by someone outside the team. (Screenshots of every page in both
languages are now in `docs/screenshots/`.)

## Meeting notes checked again (22 December 2026)

| # | Requirement | Status | Where | Proof |
|---|---|---|---|---|
| 52 | Contextual retrieval | Done | `retrieval/parent.py` | `docs/ADVANCED_RAG.md` section 3 (key facts in context) |
| 53 | Knowledge escalation before giving up | Done | `agents/orchestrator.py: _escalate` | smoke test 15; `docs/ADVANCED_RAG.md` section 3 |
| 54 | Deep research agent | Done, English quality checked by hand on one topic only | `agents/research.py`, Ask page | smoke test 16 |
| 55 | Decision weightage | Done (shown per source, not used for ranking) | `retrieval/authority.py` | `docs/ADVANCED_RAG.md` section 4 |
| 56 | Deviation: detect, analyse, refine, revalidate | Done; "retrain" means teaching the router and adding documents, no model weights are trained | `evaluation/monitor.py`, Model health page | smoke test 17 |
| 57 | Cache removal after 10 to 20 days | Done (20 unused days) | `config.py: cache_expiry_days` | smoke test 17 |
| 58 | Exact section lookup, and references followed (beyond the request) | Done | `retrieval/statutes.py`, `agents/lookup.py` | smoke test 18, `tests/test_statutes.py` |
| 59 | Sums worked out by the program, not the AI model (beyond the request) | Done | `agents/calculator.py` | smoke test 21, `tests/test_calculator.py` |
| 60 | A critic that sends unsupported sentences back once (beyond the request) | Done | `agents/drafting.py: repair` | smoke test 22 |
| 61 | Confidence learned from data (beyond the request) | Done; learned from machine-written questions that no person reviewed | `scripts/calibrate_confidence.py` | `docs/ADVANCED_RAG.md` section 7 |
| 62 | Questions in everyday words | Partly: 36 of 40 answered with Gemini, about 1 in 4 with no AI model | `scripts/founder_voice_eval.py` | `docs/ADVANCED_RAG.md` section 7 |

## Tests you can re-run

| Script | What it checks | Result now |
|---|---|---|
| `python -m scripts.smoke_test` | pipeline, fallbacks, verifier, cache, guardrails | 25 of 25 pass |
| `python -m scripts.api_test` (app running) | sign-up checks (now with email confirmation), roles, profile, checklist, chats, injection, two-step, devices, lockout, demo, export, delete, rate limit | 37 of 37 pass |
| `python -m scripts.module1_test` (app running) | the Module 1 guide's test table: sign up and login, isolation, roles, last admin, invitations, plan limits, uploads, content filter, onboarding, language, console | 105 of 105 pass |
| `python -m scripts.ui_test` (app running, needs Playwright) | every page in English and Urdu: right to left, Urdu font, no English menus, buttons, headings or labels; `--screenshots` saves them for the report | 16 of 16 pages pass |
| `Test.bat` | all of the above in one double-click | |
| `python -m scripts.check_rules` | every checklist rule finds a passage for 5 different startups | 0 rules without a passage |
| `python -m scripts.test_local_ai` (Ollama running) | the local model answers through the real pipeline | 3 of 3 answered by Qwen, out-of-scope refused |
| `Run_Evaluation.bat` | 60 test questions, retriever and generator metrics | see `docs/BENCHMARKS.md` |
| `Run_Experiments.bat` | all comparisons on the Experiments page | see `docs/BENCHMARKS.md` |

## Known limits (honest)

- No Gemini or Groq key was available while building, so the evaluation's generator numbers come from
  the offline answerer (key-fact correctness 0.60, faithfulness 0.99). The AI-written answers will score
  higher on key facts; run `Run_Evaluation.bat` with your keys to get the real numbers for the report.
- Offline answers quote the law word for word, so they read like legal text. They are the last fallback.
- The PTA type approval regulations could not be downloaded from pta.gov.pk; the checklist uses the
  Telecom Act's section on terminal equipment instead. Add the regulations on the Knowledge base page when
  you have the PDF.
- Qwen 2.5 3B cited sources in only about a third of its answers in our first test, so it stays the third
  fallback, behind Gemini and Groq.
- Three checks need something only you have: Gemini and Groq keys (full generator evaluation and the plain
  Gemini comparison) and a Google Client ID (live Google sign-in). Everything for them is built and wired;
  each is one step once you have the key or ID.
- Provincial laws still missing from the knowledge base: Khyber Pakhtunkhwa consumer protection, and the
  sales tax on services laws of Sindh, Punjab and Islamabad (their sites refused downloads or only had
  amendments). The checklist says so when it applies.
