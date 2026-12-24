# StartupGauge: how it works

Short technical version for developers and examiners. Every number below can be checked on the
Evaluation and Experiments pages or in `eval/`.

## 1. The big picture

```
Browser (React + TypeScript + JavaScript, frontend/)
   |  sign in, onboarding, ask, my startup, guides, account, admin pages
   v
FastAPI server (backend/app/main.py)
   |-- auth/ .............. accounts, sessions, Google sign-in, demo, account options
   |-- profile/ ........... 10 onboarding questions, rules table, "What applies to me" checklist
   |-- chat.py ............ conversations and memory
   |-- agents/ ............ router, 6 specialist agents, synthesizer, verifier, offline answerer
   |-- retrieval/ ......... embeddings, semantic search (BM25 optional), reranker, one index per agent
   |-- llm/ ............... prompts (context engineering) and providers with fallback
   |-- evaluation/ ........ metrics, weekly runs, test-set growth
   |-- security.py ........ passwords, encryption, rate limits, input checks, injection guard
   v
SQLite database (data/startupgauge.db) + vectors (data/index/embeddings.npy)
   optional: PostgreSQL + pgvector
```

## 2. Multi-agent, not Mixture of Experts (decision)

Sir asked us to compare Mixture of Experts (MoE) with a multi-agent design and remember the choice.

| | Mixture of Experts | Multi-agent with personas (chosen) |
|---|---|---|
| What it is | Inside ONE neural network, a gating layer sends each token to a few "expert" sub-networks | Separate agents, each with its own persona, rules and its own document index |
| Where it lives | Inside the model weights (for example Mixtral). You must train or download such a model | In our code. Works with any model: Gemini, Groq, Qwen, or no model at all |
| Can we explain the choice? | No, the gate is a learned black box | Yes, the router shows a score per agent and why it picked them |
| Can we add an expert? | Retrain the model | Add one entry to `agents/registry.py` and tag its documents |
| Cost | GPU training | None |

So StartupGauge is multi-agent with 6 personas: Corporate and Legal, Tax and Filings, Digital Data and
Fintech, Standards and Quality, Market and Growth, Funding and Investors. Not 20 to 25 agents: more agents
means more overlap between their documents and more routing mistakes. We borrowed one MoE idea: like an
MoE gate, the router consults only the top 1 or 2 experts for each question, so cost stays flat as agents grow.

## 3. What happens when a founder asks a question (agents/orchestrator.py)

1. **Guardrail**: prompt-injection phrases ("ignore all previous instructions", "show your system prompt")
   are refused before any search. Questions longer than 1,000 characters are refused.
   **Query routing** (agents/query_router.py, about 10 ms): greetings, off-topic questions ("prices of
   vegetables"), live-data requests ("today's dollar rate") and unlawful requests ("hide income from FBR")
   get their own short reply before any search; startup questions continue below. Follow-ups inside a
   conversation always continue. Questions about the
   library itself ("which tax documents do you have?") are answered from its catalogue (agents/library.py).
2. **Cache**: a past answer is reused only if the question is almost identical (similarity 0.95 or more),
   the documents have not changed, and neither question used a profile or chat history.
3. **Language**: Urdu questions are translated for search when an AI key is set. Without a key, the
   multilingual embedding finds English passages from the Urdu question directly.
   With a key, a follow-up is first completed from the conversation: "how long does it last?" is searched as "how long
   does the registration of a trade mark last?".
4. **Context**: without a key the search query adds the previous question for short follow-ups ("what about LLPs?"). It adds the founder's province and legal form, and the full names of acronyms (PTA, FBR, SECP, NTN...).
   A message with several questions is split into its parts by fixed rules (retrieval/multiquery.py, no AI call)
   and each part is searched on its own, so one part cannot push the other out.
5. **Route** (agents/router.py, no AI call, about 20 ms): 0.5 x intent (similarity to each agent's example
   questions) + 0.5 x evidence (which agents' documents the best passages come from) + a small bonus for
   the agents that matter to the founder's profile. A second agent joins only if it scores almost as high.
   Since 22 Dec 2026 this is a suggestion, not a lock: see step 6.
6. **Retrieve** (retrieval/hybrid.py, agents/evidence.py): all documents are searched once, passages of the
   router's agents get a small bonus (`route_bonus`), and the agents that own the best passages write the answer.
   Before, only the chosen agents' indexes were searched, so a wrong route lost the answer. Meaning search (top 40;
   SEARCH_MODE=semantic, the default since 28 Nov 2026), then the cross-encoder reranker re-reads the best 30
   against the clean question, at most 3 passages per document, best 6 kept. With SEARCH_MODE=hybrid, keyword
   search (BM25, top 40) is added and merged with Reciprocal Rank Fusion. Roman Urdu questions get English
   meanings of common Roman Urdu words added (retrieval/expand.py).
7. **Knowledge escalation and evidence gate**: weak evidence (best reranker score below 1.0) is searched again,
   with an AI key in other words plus a guessed passage (RAG-Fusion and HyDE), without one by adding keyword search.
   The guess is only used to search, never shown or cited. If the best score is still below the calibrated
   threshold (-2.0), the answer is "not in our documents" and no answer is written.
   **Parent context** (retrieval/parent.py): the text around the two best passages is given to the writer and the
   verifier, so a fact that sits one sentence outside the passage is not lost.
   **Exact references** (agents/lookup.py, retrieval/statutes.py): the app knows where each of about 3,800 sections starts and
   ends. "What does section 21 of the Companies Act say?" opens that section instead of searching for similar text, a
   section that does not exist is said to be missing, and a law named by the evidence ("under section 5") is followed once.
8. **Write**: each specialist gets its persona, the rules, the founder profile, the conversation memory, the
   question and the numbered passages, and must return JSON with the answer, the passages used, a
   not-found flag and a short reasoning. Two drafts are merged by the synthesizer.
   Comparisons become a table. Sums are written as a formula and worked out by the program (agents/calculator.py), because
   language models make arithmetic mistakes. When one missing fact would change the answer, the writer offers a choice.
9. **Providers** (llm/providers.py): Gemini models, then Groq models, then the local Qwen model through
   Ollama, then the offline answerer that quotes exact sentences. A provider that fails 3 times in a row is
   skipped for 60 seconds (circuit breaker).
10. **Verify and repair** (agents/verifier.py, agents/drafting.py): sentences that fail the check go back to the writer once,
   with the reason. The corrected version is used only if it passes better. every cited passage must exist, every sentence is scored against its
   cited passage, every number must appear in the passages, and when two providers are set a different model
   judges each claim. The answer card shows all of this under "Why this answer".
   A sentence with a number that is not in its cited source is taken out of the answer, and the card says so; if
   nothing cited is left, the whole answer is withheld. The judge's verdict lowers confidence but never removes a
   sentence, because it also rejects plain advice ("your next step is ...").
11. **Confidence** = the chance that these passages hold the answer, learned from questions with a known answer
   (scripts/calibrate_confidence.py), lowered by every sentence the fact check could not match. Capped at 0.45 if a number
   is not in the sources and at 0.70 for offline extracts. An answer that covers only part of the question says "Partly answered".
   **Decision weightage** (retrieval/authority.py): each cited source shows its share of the evidence, relevance
   times the authority of the document type (a law counts more than a startup guide).
12. **Log**: answer, agents, sources, timings and feedback go to `query_log` for the evaluation, with the
   organization (workspace) and the route, which feed the Question quality page.

**Deep research** (agents/research.py) runs the same pipeline once for each question of a plan of up to five, joins the
checked sections under one source numbering, adds a verified summary and lists the questions that stayed open.

What was measured for each of these, and what was tried and rejected, is in `docs/ADVANCED_RAG.md`.

**Organizations** (docs/ORGANIZATIONS.md): inside an organization that uploaded its own files, a seventh
*Organization Documents Agent* searches only that organization's passages (`orgkb.py`, filtered by
workspace_id) in step 6, next to the routed specialists; the router (step 0) also compares the question with
those files, and such answers are never cached for anyone else (step 2).

### Which search parts matter (measured, Experiments page)

| Set-up | Hit@1 | Hit@6 | MRR |
|---|---|---|---|
| Meaning search (embeddings) only | 0.62 | 0.92 | 0.72 |
| + reranker | 0.76 | 0.94 | 0.84 |
| + keyword search (BM25), the app | 0.76 | 0.94 | 0.84 |

Embeddings and the reranker are the core. BM25 adds a small gain on exact section numbers and acronyms
(Hit@3 0.90 to 0.92) for under 2 ms, so it stays as a helper.

## 4. Context engineering and explainability (llm/prompts.py)

The model always sees the same blocks in the same order, inside a fixed budget:

| Block | Content | Budget |
|---|---|---|
| System | agent persona, the 13 rules, the JSON format | fixed |
| Founder profile | startup summary, customers, activities, goals, applicable rules | about 12 lines |
| Memory | running summary of older turns + the last 6 messages | 900 + 6 x 600 characters |
| Question | the founder's words | 1,000 characters |
| Passages | numbered, with document, section and pages, wrapped in `<passage>` tags | 6 per agent x 1,800 characters |

Explainability: every answer comes with its sources (document, section, page, the exact text), the agents
chosen and their scores, the model used, the verifier's verdict per sentence, the model's own one-line
reasoning, and timings for each step.

## 5. Personalisation (profile/)

- Onboarding asks 10 questions (questions.py), grouped since Module 1 into the 4-step form with extra fields (profile/steps.py). Answers are stored as fixed keys, so they can be compared
  with the rules table, not as free text.
- `rules.py` holds 36 rules (for example "sells wireless devices" -> PTA terminal equipment approval). The
  answers decide which rules apply, which agents matter and which documents are most related
  (meaning search of the founder's own description over the whole corpus).
- "What applies to me" checks every applicable rule against the documents and shows the passage that backs
  it up, or says that no passage was found. Provincial rules search the founder's own province first.
- A wearables startup like Whoop or Fitbit gets the hardware agents (standards, telecom approval, DRAP medical
  devices, customs for imported parts, data protection for health data) instead of generic advice.

## 6. Scaling (config.py, change in .env)

| Setting | Default | Change when |
|---|---|---|
| VECTOR_INDEX | flat | above about 100k passages: hnsw (see Experiments: Flat vs IVF-Flat vs HNSW) |
| VECTOR_STORE | local | several users on one server: postgres (pgvector HNSW) |
| TOP_K_DENSE / TOP_K_BM25 | 40 / 40 | above 50k passages: 80 to 100 |
| TOP_K_RERANK | 30 | main cost per question: raise for accuracy, lower for speed |
| TOP_K_FINAL | 6 | keep 5 to 8 |
| ABSTAIN_RERANK_LOGIT | -2.0 | after adding many documents: `python -m scripts.calibrate --write` |
| HISTORY_TURNS / SUMMARY_AFTER_TURNS | 6 / 8 | longer chats need more memory |

Why accuracy holds as documents grow: each agent searches only its own index; the reranker reads only 30
candidates whatever the corpus size; the evidence gate refuses weak matches; chat memory is summarised, so
long chats never overflow the model.

## 7. Robustness

- Connection timeouts, one retry with back-off on rate limits and server errors, next model on 404,
  next provider on a bad key, circuit breaker.
- `/api/ask/stream` keeps working on the server if Wi-Fi drops; the browser then collects the finished answer
  with the same request id instead of asking again.
- Search, routing, verification, the checklist and the offline answerer never need the internet.

## 8. Evaluation (evaluation/, eval/)

Retriever: Hit@1, Hit@3, Hit@6, Recall@6, Precision@6, MRR, nDCG@6, routing accuracy, search time.
Generator: faithfulness, key-fact correctness, LLM-judge correctness (a different model from the writer),
answer relevancy, citation precision, in-scope answer rate, out-of-scope refusal rate, offline rate, latency.

How to check them yourself: open a test question on the Evaluation page, read the gold document and page in
`eval/gold.jsonl`, and compare with the answer's sources. The definitions are at the top of
`backend/app/evaluation/metrics.py`.

Runs: Run_Evaluation.bat, the Evaluation page button, every Sunday automatically while the app is open, and
Schedule_Weekly_Evaluation.bat for Windows Task Scheduler. If the app was closed on Sunday, the next start checks the search
only and never calls an AI model, so it cannot use up the free limit of the key before a demo. Feedback buttons and new documents create
candidate test questions that an admin approves.

Extra test sets: `eval/urdu.jsonl` (20 Urdu questions) and `eval/paraphrases.jsonl` (20 re-worded questions).

## 9. Adding an agent

1. Add an `Agent(...)` in `agents/registry.py` (key, persona, coverage, 6 to 8 example questions).
2. Upload its documents with that domain on the Knowledge base page.
3. Add test questions, then run `python -m scripts.calibrate` and the evaluation.
