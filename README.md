# StartupGauge

AI assistant for startup founders in Pakistan. FYP Group 17, BS Business Data Analytics, COMSATS
University Islamabad.

A founder fills a short 4-step profile about their startup. StartupGauge then shows which laws, taxes and
standards apply to them, answers their questions in English or Urdu from 79 official documents with the
source of every fact, and helps with finding investors and building a pitch deck.

| Part | Technology |
|---|---|
| Frontend | React 18 + TypeScript + JavaScript (Vite), navy and teal theme from the poster |
| Backend | Python FastAPI |
| Database | SQLite by default, PostgreSQL + pgvector optional |
| Search | query routing (5 routes), then multilingual-e5-small semantic search (English, Urdu, Roman Urdu) + cross-encoder reranker, FAISS Flat (HNSW switchable), router as a hint, two-part questions, knowledge escalation, parent context (docs/ADVANCED_RAG.md) |
| Agents | router + 6 specialists with personas + synthesizer + verifier + critic that sends weak sentences back + deep research agent; tools for exact sections, sums and the document list |
| AI writers | Gemini, then Groq, then Qwen 2.5 on the laptop (Ollama), then offline extracts |
| Accounts | email and password, Google, demo; onboarding profile; account and privacy options |
| Evaluation | 60 test questions + 20 Urdu + 20 paraphrases + 301 machine-written, 40 in everyday words, quality gate and drift monitor, learned confidence score, retriever and generator metrics, weekly runs, experiments |

---

## Run it on Windows

1. Install **Python 3.11 or 3.12** from https://www.python.org/downloads/ and tick **"Add python.exe to PATH"**.
2. Unzip this folder (for example to the Desktop).
3. Double-click **`Setup_StartupGauge.bat`** (one time; installs the app and the free local AI, needs internet).
4. Double-click **`Start_StartupGauge.bat`**. The browser opens **http://localhost:8000**.
5. Click **Create account**. Confirm your email: with no email settings the email is saved in `data\outbox\`
   (open it with Notepad) and printed in the Start window. Sign in, create your workspace, then fill the 4-step
   startup profile. The first account becomes the admin (super admin) and needs a password of at least 14 characters.
6. Admin menu, **System and keys**: paste a Gemini key (https://aistudio.google.com/apikey) and a Groq key
   (https://console.groq.com/keys). Without keys StartupGauge still works and answers with exact extracts.

Every time after that: double-click `Start_StartupGauge.bat`.

Optional extras, all one double-click:

| File | What it does |
|---|---|
| `Account_Tool.bat` | lists the accounts in this folder; sets a new password if the reset email does not arrive, makes an account admin, or puts back a daily copy of the database |
| `Export_Results.bat` | exports every evaluation result to CSV files in `eval/results_csv` (open in Excel) |
| `Setup_StartupGauge.bat` (step 2) | also installs Ollama and Qwen 2.5 3B (about 2 GB) so answers are still written with no internet |
| `Run_Evaluation.bat` | runs the 60-question evaluation; results on the Evaluation page and as CSV in `eval/results_csv` |
| `Schedule_Weekly_Evaluation.bat` | adds a Windows task that runs the evaluation every Monday |
| `Run_Experiments.bat` | re-runs the comparison experiments; results on the Experiments page |
| `Test.bat` | runs every test (pipeline, Module 1, every page in English and Urdu, accounts); close StartupGauge first. Results in `docs/module1_test_results.md` |

Google sign-in: follow `docs/GOOGLE_SIGN_IN.md` (10 minutes, free).
Real emails (verification, reset, invites): put a Gmail address and a Gmail app password in `.env` (see `docs/MODULE1.md`).

---

## What to show in the demo

| Page | What it shows |
|---|---|
| Sign in | email + password with checks, Create account, Try a demo (asks name and occupation), Google |
| Create workspace, Team, Plans | one workspace per startup, Admin and Member roles, email invites, plan limits (demo mode, no payment) |
| Onboarding | 4 steps + optional investors step, saved after each step; answers are matched with the rules table and the documents |
| Files | the organization's own documents (PDF, DOCX, TXT, real type checked): indexed in the background and searched for every member, never for another organization |
| Language button | every page in Urdu, right to left; emails in the chosen language |
| Analytics, Console | workspace charts with CSV; super admin console with users, workspaces, plans, blocked words, audit log |
| My startup | "What applies to me" checklist with the passage behind each item, questions to ask next |
| Ask | chats with memory; each answer comes first, then its sources with a link to the exact page; the used sentences, the fact check and the reasoning are one click away; Deep research writes a cited report |
| Guides | finding investors in Pakistan, pitch deck, investor questions, market research |
| Account | details, password, two-step verification, devices, activity, preferences, download my data, clear history, delete account |
| Admin (organization admin) | Team and invites, Organization documents, Question quality for the team, Analytics, Plans, Workspace settings |
| Super admin | Console (create an organization and invite its admin), Question quality for every organization (teach the router, re-check, re-index everyone), Model health, RAG lab, Knowledge base, Evaluation, Experiments, System, Users and roles |

A good story for the viva: sign up as a wearables startup (like Whoop or Fitbit) in Lahore that imports
parts and collects health data. The checklist then shows PTA approval for wireless devices, DRAP medical
devices, customs, data protection and the Punjab consumer law, each with its source.

---

## Documents in docs/

| File | For |
|---|---|
| `ARCHITECTURE.md` | how it works, MoE vs multi-agent decision, context engineering, scaling, evaluation |
| `CODE_WALKTHROUGH.md` | the code in the order it runs |
| `SECURITY.md` | security review and folder structure |
| `DATA_POLICY.md` | document sources, admin control, versioning, update policy, access to user data |
| `ADVANCED_RAG.md` | what was added to the RAG, what each change is worth in numbers, what was tried and dropped, the limits |
| `BENCHMARKS.md` | results of every experiment and evaluation |
| `MASTER_PROMPT.md` | project rules, full specification prompt, runtime prompts |
| `CURSOR_GUIDE.md` | working on the code in Cursor |
| `GOOGLE_SIGN_IN.md` | turning on Google sign-in |
| `REQUIREMENTS_AUDIT.md` | every requirement, where it is, and the proof |
| `history_nov2026_upgrade.md` | FAISS Flat and HNSW indexing, the ground-truth relevance matrix, light and dark mode, with results |
| `ACCOUNT_OPTIONS.md` | research on account options and what we built |
| `ORGANIZATIONS.md` | super admin, organization admin and team; each organization's own documents; question quality (Sir Waleed's Dec feedback) |
| `MODULE1.md` | Module 1 (sign up, accounts, workspaces, profile): how to use it, permission table, done-when checks, data dictionary |
| `decisions.md` | every change from the proposal and the Module 1 guide, with the reason |
| `coding_standard.md` | coding rules for the team |
| `diagrams/` | ER diagram, use case diagram, sequence diagrams (sign up with verification, invite acceptance) |
| `module1_test_results.md` | pass or fail table from the last test run |

StartupGauge explains what the documents say. It is not formal legal or tax advice.
