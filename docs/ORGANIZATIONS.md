# Organizations, their own documents, and question quality (Dec 2026)

Sir Waleed's feedback on the demo, and what we built for it.

> Technical screens like HNSW vs IVF vs Flat, and query counts, do not matter to a startup owner as a user;
> they belong to the admin. The flow should be: a super admin creates an admin below; a company comes with its
> own documents; the admin adds the team, and by default the whole team uses the same document database. The
> super admin keeps seeing which queries have problems and of what kind, fixes them at one point, and the
> updates run for everyone below.

## 1. Three levels

| Level | Who | What they see |
|---|---|---|
| **Super admin** | the StartupGauge team (`users.role = admin`) | **Super admin** menu: Console, Question quality (all organizations), Knowledge base, Evaluation, Experiments, System and keys, Users and roles. Works without a workspace of its own. |
| **Admin** | an organization's admin (`memberships.role = admin`); a founder who signs up alone is the admin of their own startup | **Admin** menu: Team and invites, Organization documents, Question quality (own team only), Analytics (query counts), Plans and usage, Workspace settings. No technical pages. |
| **Member** | the team | Ask, My startup, Files, Guides. No query counts and no technical pages. |

"Why this answer" shows the reasoning, the sources and the fact check in plain words to everyone; the scores,
search ranks, query-route numbers and the pipeline tab are shown only to the super admin, because a startup
owner (who is the admin of their own workspace) does not need them.

A workspace is an organization (a startup, or a company such as a DevOps firm). The pages and the API both
check the level: a member who types `#/experiments` lands on their own pages, and the API answers 403.

## 2. The flow Sir described

1. **Super admin creates the organization.** Console, Workspaces, "Create an organization": name, plan and
   the admin's email. The super admin does not become a member; the admin gets an email invite (7 days, one use).
2. **The admin accepts, adds the documents** (Files), then **invites the team**. In an organization created
   this way only admins add documents by default, because every file changes the whole team's answers.
   The admin can let members add files (Workspace settings). Self-created startup workspaces keep "everyone
   can add files", as before.
3. **Every member searches those documents by default**, together with the shared startup knowledge base.
4. **The super admin watches question quality** across all organizations, fixes causes once, re-checks, and
   the fix reaches every organization (section 4).

## 3. Each organization's own knowledge base (`backend/app/orgkb.py`)

```
upload  ->  stored  ->  reading  ->  searchable   (or failed, with the reason in plain words)
  text from PDF, Word or .txt  ->  prompt-injection check  ->  the same chunker as the shared knowledge base
  ->  the same embedding model  ->  org_chunks rows tagged with the workspace_id
```

- **Segregation.** Every read filters by `workspace_id`, and the search always takes the workspace of the
  person asking (from the session, never from the request). Organization A's passages cannot reach
  organization B's answers. Tested: `scripts/org_test.py` asks the same question in two organizations.
- **The seventh agent.** Inside an organization with documents, an *Organization Documents Agent* searches
  only that organization's files, in parallel with the routed specialists. It goes through the same evidence
  gate, writer, verifier and citations; when its file answers best it leads. Sources show the file name and
  "Your organization".
- **Router.** The query router also compares the question with the organization's documents, so an internal
  question ("When does the deployment freeze apply?") is not declined as off-topic in that organization.
- **Cache.** An organization with its own documents never receives a shared cached answer, and an answer that
  used an organization's file is never reused for anyone else.
- **Short notes are kept whole.** The shared chunker skips passages under 25 words, and the shared PDF reader
  skips pages under 15 words (right for long laws). For organization files every page with text is kept, and
  if the chunker would cover less than 90% of a file's words, the file is cut into plain overlapping windows.
- **Sources link to the file**, so a member can open the organization document an answer came from.
- **Deleting** a file removes its passages at once; deleting the organization removes all of them.
- **The shared knowledge base is untouched**: its index, evaluation and benchmarks are exactly as before
  (routing accuracy still 95.5% on the 200 held-out messages).

### How the segregation works, layer by layer

```mermaid
flowchart TB
  SA[Super admin<br/>StartupGauge team] -->|creates, invites admin| A1[Admin, Northwind Cloud]
  SA -->|creates, invites admin| A2[Admin, Saffron Foods]
  A1 -->|adds documents, invites| T1[Team of Northwind Cloud]
  A2 -->|adds documents, invites| T2[Team of Saffron Foods]
  T1 --> Q1((question)) --> S1[shared startup knowledge base<br/>+ Northwind Cloud files only]
  T2 --> Q2((question)) --> S2[shared startup knowledge base<br/>+ Saffron Foods files only]
  S1 & S2 --> L[(question log, tagged with the organization)] --> SAQ[Super admin: Question quality<br/>fix once, re-check, re-index]
  SAQ -.->|router examples, shared documents, re-index| S1 & S2
```

| Layer | How one organization is kept apart from another |
|---|---|
| Sign-in and session | the session remembers the chosen workspace; a person can only choose a workspace they belong to |
| API | every route loads the workspace from the session and checks the role (member, admin, super admin); a record is never loaded by its ID alone, so another organization's file or question is "Not found" |
| Files on disk | `private_media/<workspace_id>/<random name>`, never a public address |
| Passages and embeddings | `org_chunks`, every row tagged with `workspace_id`; the search reads only the asker's rows |
| Search | shared knowledge base + the asker's organization only; the organization's agent never sees another organization |
| Answer cache | answers given inside an organization with its own documents are never reused for anyone |
| Router | compares the question with the asker's own documents only |
| Test set | answers from an organization's files never enter the shared test set (thumbs up, quality page) |
| Logs and quality page | every question is logged with its organization; an organization admin sees only their own; no names or emails |
| Deleting | a file's passages go at once; deleting an organization removes its files, passages and memberships |

Today all organizations share one database and one server, with the organization on every row (the usual
"shared database, separate rows" design, which also lets one fix reach everyone at once). If a very large client
ever needs full physical separation, it can run its own copy of StartupGauge with its own PostgreSQL database
(`VECTOR_STORE=postgres` and `DATABASE_URL` in `.env`); the code is the same.

## 4. Question quality (`backend/app/quality.py`, page "Question quality")

Every logged answer is checked for these problems:

| Problem | Meaning |
|---|---|
| Not in the documents | a startup question with no evidence good enough to answer |
| Low confidence | answered, but confidence below 0.4 or labelled Low |
| Thumbs down | the person marked the answer not helpful (their note is shown) |
| Declined as off-topic or live data | the router sent it away; may be a wrong refusal |
| Blocked as unlawful or rule-breaking | unlawful request or prompt-injection attempt |
| No AI model answered | an AI model was expected but none responded |
| Slow answer | over 20 seconds (not counting cached answers) |

The page shows totals, problems by type, per day, by organization (super admin) and by agent, and the list of
problem questions with their status (open, fixed, ignored) and a CSV download. No names or emails are shown.

**Fix once at the top, for everyone below** (super admin only):

- **Teach the router** from a question: "should be answered", "should be declined as off-topic", "as live
  data" or "refused as unlawful". It becomes a router example at once for every organization; removing it
  undoes it. Unlawful requests are still refused whatever is taught.
- **Add to test set**: the question becomes a candidate on the Evaluation page (organization files are never
  copied into the shared test set).
- **Re-index every organization's documents** after a change to the reader, chunker or embedding model.
- **Re-check** one question or all open ones: the question runs again through the current system, inside its
  own organization, without being logged or cached; the page shows "answered well now" or what is still wrong.

Organization admins see the same page for their own team only. They can re-check and mark questions, but
cannot change anything shared (403 from the API).

## 5. How to show it

1. Sign in as the super admin. Console, Workspaces: create "Northwind Cloud" and invite an admin email.
2. In another browser, the admin accepts the invite (the link is in `data/outbox/` when no Gmail is set),
   uploads a short handbook in Files, and invites a member.
3. The member asks a question about the handbook: the answer cites the file, from the Organization
   Documents Agent. A second organization asking the same question gets nothing from that file.
4. The member's menu has only Ask, My startup, Files and Guides. Typing `#/experiments` goes nowhere.
5. The super admin opens Question quality: problem questions from every organization, by type. Teach the
   router on a wrongly declined question, press Re-check, and it is answered.

## 6. Tests

`Test.bat` runs `scripts/org_test.py` (59 checks): creating an organization and its admin, upload rules,
PDF (including a one-line memo), Word and text indexing with plain failure reasons, source links, answers from the organization's file, segregation in
both directions, the cache rule, the test-set privacy rule, who gets 403 where, the quality monitor's scope, teaching and un-teaching
the router, re-check, re-index, and that deleting a file or an organization removes its passages.
