# Decisions

Every change from the proposal or from the Module 1 build guide, with the reason. Fill in "Agreed by" at the
next group meeting.

| Date | Decision | Reason | Agreed by |
|---|---|---|---|
| 2026-10 | React + TypeScript + JavaScript frontend, FastAPI backend (not Streamlit) | Sir Waleed's instruction | Sir Waleed Umar |
| 2026-11-09 | Module 1 is built inside the existing FastAPI + React app, not as a new Django 5.2 + allauth + HTMX project | The working model (RAG, agents, accounts) was built on Sir Waleed's instructions; a rewrite in Django would throw it away. Every feature of the guide has an equivalent here (table below) | |
| 2026-11-09 | SQLite on the laptop, PostgreSQL + pgvector (Neon or Supabase) when hosted | Same code runs on both (`VECTOR_STORE=postgres`); SQLite needs no setup for demos | |
| 2026-11-09 | Accounts, sessions and two-step verification stay our own (`auth.py`), not django-allauth | Already built and tested (35 API tests); scrypt hashing instead of Argon2 (both are memory-hard and recommended; scrypt needs no extra package) | |
| 2026-11-09 | Email verification is mandatory for new email accounts; accounts made before Module 1 count as verified | The guide's rule, without locking out existing users | |
| 2026-11-09 | Emails go to `data/outbox/` and the Start window until a Gmail app password is put in `.env` | The whole flow works on a laptop with no email account; switching to real email is two lines | |
| 2026-11-09 | Password minimum raised from 8 to 10 characters for new passwords, plus "not common" and "not like your email or name" | The guide's four Django checks; existing passwords keep working | |
| 2026-11-09 | Verification and reset links are signed tokens (HMAC with the key in `data/secret.key`), not a table | No extra table; a reset link stops working once the password changes, so it works once | |
| 2026-11-09 | Invitation tokens: only a SHA-256 hash is stored | A copied database cannot be used to join a workspace | |
| 2026-11-09 | Our global "admin" role is the guide's super admin; workspace Admin and Member are new and separate | Keeps the existing admin pages (knowledge base, evaluation, keys) unchanged | |
| 2026-11-09 | The startup profile belongs to the workspace; the original ten questions are kept and grouped into the guide's 4 steps; the new fields are added | The rules table, checklist and tailored answers keep working; old profiles move into the user's first workspace | |
| 2026-11-09 | The 4-step answers feed the rules (for example UK customers add "customers abroad", payment data adds "online payments") | The extra answers make the checklist more accurate; nothing the founder ticked is removed | |
| 2026-11-09 | Plan prices: Free PKR 0, Founder PKR 1,500 (from the proposal); Team PKR 4,000 and Incubator PKR 12,000 are placeholders | The Team and Incubator prices were not in our material; the super admin can change every price and limit on the console | |
| 2026-11-09 | Uploads: number of stored files counts against the plan (deleting a file frees a slot); questions count per calendar month | The guide's table gives "Uploads 3" without "a month"; calendar months need no reset job | |
| 2026-11-09 | Urdu: one dictionary (`frontend/src/lib/ur.ts`) and a small watcher that shows Urdu text as React draws the page, instead of gettext files | No gettext tools needed on Windows, and existing pages did not need rewriting. Admin-only technical pages (Evaluation, Experiments, System) stay mostly English | |
| 2026-11-09 | Charts are small SVG components, not Chart.js | No extra library to load; each chart still has "Download CSV" | |
| 2026-11-09 | Super admin console is a React page (`/#/console`) instead of Django admin | Same jobs: search users, deactivate users and workspaces, revoke invites, edit plans and blocked words, read-only audit log and usage events | |
| 2026-11-09 | The first account (the super admin) needs a 14-character password | The guide: "super admins sign in with a long password" | |
| 2026-11-09 | Private file chunks (is_shared = false) are left for Module 3 | The guide says Module 3 ingests stored files; uploads are saved with status "stored" ready for it | |
| 2026-11-24 | FAISS Flat (exact) is the default vector index; HNSW, IVF and NumPy can be chosen on the System page | Requested: HNSW and FAISS Flat indexing. FAISS Flat gives the same exact results as before in optimised code; HNSW is ready for large collections (same quality measured at our size) | Evaluation feedback |
| 2026-11-24 | Light and Dark mode saved in the browser, first visit follows the computer setting | Requested: theme customisation | Evaluation feedback |
| 2026-11-24 | Semantic chunking is the default (fixed-size kept as an option); retrieval difference vs fixed-size not significant (McNemar p >= 0.39, 100 questions, English and Roman Urdu) | Requested: semantic chunking |
| 2026-11-24 | Dark palette set to navy to dark teal, cards #0f2236, teal accent #14c8b0; chart colours moved to theme variables | Requested: dark mode colours |

## Guide item to code (Module 1)

| Guide | Here |
|---|---|
| Django apps: accounts, workspaces, profiles, uploads, moderation, analytics, console | `auth.py`, `module1/workspaces.py` + `plans.py`, `profile/steps.py`, `module1/uploads.py`, `module1/moderation.py`, `module1/console.py` (analytics and console) |
| `AUTH_USER_MODEL`, 11 tables | `store/db.py`: users, plans, workspaces, memberships, invitations, startup_profile, investor_preferences, uploaded_file, blocked_term, audit_log, usage_event |
| allauth signup, verify, reset, login limits | `auth.py`: `/auth/signup`, `/auth/verify`, `/auth/resend-verification`, `/auth/forgot`, `/auth/reset`, rate limiter and lockout |
| `CurrentWorkspaceMiddleware`, `@workspace_member_required`, `@workspace_admin_required` | `module1/workspaces.py`: `current_workspace`, `need_member`, `need_admin` (the chosen workspace is stored on the session row) |
| `check_limit(workspace, kind)` | `module1/plans.py: check_limit` and `enforce` |
| `check_text(text)` with a 5-minute cache | `module1/moderation.py: check_text`, `require_clean` |
| `profile_as_text(workspace)` | `profile/steps.py: profile_as_text` (also `GET /api/profile/text`) |
| `/plans/`, `/analytics/`, `/console/`, `/console/analytics/`, `/invite/<token>/`, `/uploads/<id>/download/` | `/#/plans`, `/#/analytics`, `/#/console` (Platform analytics tab), `/#/invite/<token>`, `/api/workspace/files/<id>/download` |
| pytest + Test.bat | `scripts/module1_test.py` (105 checks) and `scripts/api_test.py`, both run by `Test.bat` |
| Setup.bat, Start.bat | `Setup_StartupGauge.bat`, `Start_StartupGauge.bat` (unchanged way of running) |
| 2026-11-28 | Semantic-only search is the default (hybrid kept as SEARCH_MODE=hybrid); no significant retrieval difference (McNemar p >= 0.45, 100 questions) | Requested: keywords to semantic |
| 2026-11-28 | Online and offline AI code separated into marked sections of llm/providers.py; same app, same Setup and Start files | Requested: separate online and offline code |
| 2026-11-28 | One font (Plus Jakarta Sans), themed status colours, polish layer | Requested: consistent, attractive UI |
| 2026-11-29 | Multi-route query routing before RAG (greeting, out of scope, live data, not allowed); 95.0% on 200 held-out messages, 0.8% false refusals | Panel question: what happens with 'prices of vegetables'? |
| 2026-11-29 | Follow-ups in a conversation stay in scope; Roman Urdu glossary in query expansion; closest-document hints on not-found; freshness note; route analytics | Audit before the Sunday video |
| 2026-11-29 | Three levels: super admin (StartupGauge team), organization admin, member. Technical pages (Experiments, Evaluation, Knowledge base, System) only in the Super admin menu; analytics, plans, settings and question quality in the organization's Admin menu; members see Ask, My startup, Files, Guides and a plain "Why this answer" | Sir Waleed: HNSW, IVF, Flat and query counts do not matter to a startup owner as a user; they belong to the admin | Sir Waleed Umar |
| 2026-11-29 | Each organization's uploaded files become its own knowledge base (Module 3, `orgkb.py`), searched for every member by default next to the shared one, filtered by workspace_id; a seventh "Organization Documents Agent" handles them | Sir Waleed: the admin adds the company's documents and the team, and by default everyone uses the same document database | Sir Waleed Umar |
| 2026-11-29 | The super admin creates an organization and invites its admin; such organizations start with "only admins add documents" | Sir Waleed's flow: super admin, then admin, then team; a file changes everyone's answers | Sir Waleed Umar |
| 2026-11-29 | Question quality page: problem questions by type, organization and agent; the super admin fixes once (router examples, test set, re-index) and re-checks, and the fix reaches every organization | Sir Waleed: the super admin should see which queries have problems and of what kind, and run the updates for everyone below | Sir Waleed Umar |
| 2026-11-29 | Organization answers are never cached for others, and the router also checks the organization's documents | Without this, one organization's answer could reach another, and internal questions would be declined as off-topic | |
| 2026-11-29 | Short organization files are cut into plain overlapping windows when the semantic chunker would drop more than 10% of the words | The chunker skips passages under 25 words, right for laws but it would lose a short internal note | |
| 2026-11-29 | Technical answer details (scores, ranks, query route, pipeline) only for the super admin; the organization admin and members see reasoning, sources and fact check | A founder who signs up alone is the admin of their own workspace, and Sir said these details do not matter to a startup owner | Sir Waleed Umar |
| 2026-11-29 | Answers from an organization's own files never enter the shared test set, and no answer given inside an organization with its own documents is cached for others | Keeps one organization's private content out of shared data |  |
| 2026-12-22 | A sentence with a number that is not in its cited source is taken out of an AI answer (before, it was shown with low confidence). Law names, list markers, "2 million" / "2,000,000", Urdu digits and numbers from the question are now read correctly | A wrong deadline or amount is the worst error for this app. The old check flagged correct sentences such as "Companies Act, 2017", so it was corrected before it was allowed to remove anything | |
| 2026-12-22 | Offline extracts trust the passage's search score more (weight 0.6 to 2.0) | Citation precision rose on all three test sets with no loss of key facts | |
| 2026-12-22 | Model lists: Gemini 3.5 Flash-Lite first, Groq gpt-oss-120b first | Gemini 2.5 is closed to new keys and Groq retired its Llama models, so new keys got errors | |
| 2026-12-22 | The router's choice is a hint (small bonus), not a lock; all documents are searched once and the owners of the best passages answer | The router missed the right field for about 1 in 5 machine-written questions, and the right document was then never searched | |
| 2026-12-22 | Two-part messages split by rules; weak evidence searched again in other words (AI) or with keywords (offline); surrounding text given to writer and verifier; deep research agent; authority shown as decision weightage; cached answers expire after 20 unused days | Meeting notes: contextual retrieval, knowledge escalation, deep research, decision weightage, cache removal | From Sir Waleed's meeting notes |
| 2026-12-22 | Model health page and quality gate: a test run or the weekly check fails when a score drops below `eval/baseline.json`; a change in real questions is reported only with enough questions and a 95% test | Meeting notes: detect, analyse, refine, revalidate. Before, the weekly check passed at any score | From Sir Waleed's meeting notes |
| 2026-12-22 | Authority does not reorder results, and no trained query adapter | Both measured: no gain, or worse (docs/ADVANCED_RAG.md) | |
