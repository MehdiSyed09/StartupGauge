# Upgrade, November 2026: indexing, ground-truth matrix, semantic chunking, light and dark mode

Requested: a proper RAG pipeline with a robust database, a reranker, HNSW and FAISS Flat indexing, a semantic
ground-truth matrix for evaluation, and a Light / Dark mode switch. What already existed is listed so the panel can
see the whole picture; what is new is marked **New**.

| Requirement | Where it is | Status |
|---|---|---|
| RAG pipeline | guardrail, router, hybrid search (embeddings + BM25), RRF, reranker, evidence gate, LLM chain, verifier, cited answer (`backend/app/agents`, `backend/app/retrieval`) | Existing |
| Robust database for document storage, management and retrieval | SQLite (WAL) on the laptop, PostgreSQL + pgvector when hosted (`VECTOR_STORE=postgres`); documents, versions, passages and embeddings stored together; admin-only upload, replace and remove with an audit log (Knowledge base page) | Existing |
| Reranking before the LLM | cross-encoder ms-marco-MiniLM-L-6-v2 re-reads the top 30 and keeps the best 6 (Hit@1 0.62 to 0.76) | Existing |
| FAISS Flat indexing | **New:** `VECTOR_INDEX=faiss_flat` is now the default for every agent index (FAISS `IndexFlatIP`, exact) | New |
| HNSW indexing | FAISS `IndexHNSWFlat` (M 16, efConstruction 64, efSearch 80); pgvector HNSW when hosted. **New:** admins switch between FAISS Flat, FAISS HNSW, IVF and NumPy on the System page, all agent indexes rebuild in seconds, and the choice is remembered | Improved |
| Semantic ground-truth matrix | **New:** `scripts/ground_truth_matrix.py` builds `eval/ground_truth_matrix.csv` (question x passage x relevance grade) and the Experiments page entry "Ground-truth relevance matrix and RAG performance" | New |
| Semantic chunking | **New:** `CHUNKING=semantic` is the default. Passages end where the meaning changes between sentences (multilingual-e5-small, top 15% of changes per document), 80 to 300 words, never across a section heading. Fixed-size (220 words, 40 overlap) stays available with `CHUNKING=fixed` | New |
| Light and Dark mode | **New:** sun/moon button in the top bar and on the sign-in and public pages; first visit follows the computer setting; the choice is saved in the browser. Dark palette: navy to dark teal background (#0a1628 to #0d2a38), cards and sidebar #0f2236 with faint borders, text #f1f5f9 / #9fb0c3, teal accent #14c8b0, charts teal / blue / amber on a transparent background | New |

## Ground-truth matrix: how it works

1. For each of the 50 answerable test questions, the top passages from meaning search, keyword search and the full
   pipeline are pooled (855 passages in total), so the judgement does not favour one method.
2. Each pooled passage gets a relevance grade:
   - **2, highly relevant:** from a hand-marked gold document, on or next to a gold page (212 passages)
   - **1, partly relevant:** from a gold document on another page and judged on-topic by the cross-encoder (score 0 or
     more), or from another document but a strong semantic match (score 3 or more) (306 passages)
   - **0, not relevant** (337 passages)
3. Retrieval is scored with graded nDCG@6, precision@6, recall@6, Hit@6 and MRR for each vector index, and joined
   with the answer results (every key fact present) per agent and per question.

## Results (50 answerable questions)

| Index | nDCG@6 | Precision@6 | Recall@6 | Hit@6 | MRR | p50 ms (whole retrieval) |
|---|---|---|---|---|---|---|
| FAISS Flat (exact, default) | 0.644 | 0.553 | 0.406 | 0.94 | 0.842 | 1257 |
| FAISS HNSW | 0.644 | 0.553 | 0.406 | 0.94 | 0.842 | 1210 |
| NumPy exact | 0.644 | 0.553 | 0.406 | 0.94 | 0.842 | 1326 |

| Agent | Questions | nDCG@6 | Precision@6 | Hit@6 | Answer accuracy with documents | From memory |
|---|---|---|---|---|---|---|
| Corporate and Legal | 17 | 0.639 | 0.471 | 0.941 | 0.941 | 0.294 |
| Tax and Filings | 6 | 0.656 | 0.500 | 1.000 | 0.833 | 0.000 |
| Digital, Data and Fintech | 7 | 0.558 | 0.571 | 0.857 | 0.714 | 0.143 |
| Standards and Quality | 7 | 0.645 | 0.571 | 1.000 | 0.857 | 0.000 |
| Market and Growth | 5 | 0.596 | 0.600 | 1.000 | 0.800 | 0.000 |
| Funding and Investors | 8 | 0.749 | 0.708 | 0.875 | 0.625 | 0.000 |
| **All** | **50** | **0.644** | **0.553** | **0.940** | **0.820** | **0.120** |

**Reading the results:**
- FAISS HNSW returns the same top 6 as exact search at our size (recall@10 against exact: 0.98 in `scripts/index_test.py`),
  so it keeps quality while being the index built for very large collections (at 100k passages: 0.82 ms against 16 ms).
- The whole retrieval time is about 1.2 to 1.3 s whatever the index, because the reranker, not the vector search, is the slow step.
- Recall@6 is below 1 by design: many questions have more than 6 relevant passages in the pool.
- The weakest agent for answers is Funding and Investors (0.625): investor material is less structured than laws.
  This is where FYP-II work (investor matching) starts.
- Answers were written by the local Qwen 2.5 3B model; Gemini and Groq are scored in FYP-II.

## Semantic chunking: results (50 English + 50 Roman Urdu questions)

The knowledge base was chunked both ways and searched with the 50 answerable English test questions and the same 50
questions written in Roman Urdu (`eval/roman_urdu.jsonl`, same gold documents and pages). Full pipeline: router,
hybrid search, reranker. A passage counts as relevant when it comes from a gold document and overlaps a gold page.

| Chunking | Language | Questions | Hit@1 | Hit@3 | Hit@6 | MRR | nDCG@6 | Precision@6 |
|---|---|---|---|---|---|---|---|---|
| Fixed-size (220 words, 40 overlap) | English | 50 | 0.76 | 0.92 | 0.94 | 0.842 | 0.860 | 0.283 |
| Fixed-size (220 words, 40 overlap) | Roman Urdu | 50 | 0.54 | 0.78 | 0.84 | 0.663 | 0.704 | 0.250 |
| Fixed-size (220 words, 40 overlap) | Total | 100 | 0.65 | 0.85 | 0.89 | 0.752 | 0.782 | 0.267 |
| Semantic (topic breaks) | English | 50 | 0.72 | 0.90 | 0.92 | 0.811 | 0.828 | 0.280 |
| Semantic (topic breaks) | Roman Urdu | 50 | 0.52 | 0.74 | 0.78 | 0.616 | 0.651 | 0.230 |
| Semantic (topic breaks) | Total | 100 | 0.62 | 0.82 | 0.85 | 0.713 | 0.739 | 0.255 |

Passages: fixed-size 10,776 (average 164 words), semantic 10,197 (average 148 words).

Paired test (McNemar) on the same questions:

| Measure | Language | Only fixed found it | Only semantic found it | p-value |
|---|---|---|---|---|
| Hit@1 | English | 7 | 5 | 0.77 |
| Hit@1 | Roman Urdu | 3 | 2 | 1.0 |
| Hit@1 | Total | 10 | 7 | 0.63 |
| Hit@6 | English | 2 | 1 | 1.0 |
| Hit@6 | Roman Urdu | 6 | 3 | 0.51 |
| Hit@6 | Total | 8 | 4 | 0.39 |

**Honest reading:** fixed-size is a few questions ahead (Hit@6 total 0.89 vs 0.85), but no difference is statistically
significant (every p-value is 0.39 or more), so on this test set neither method is shown to be better. Roman Urdu is
harder for both methods (Hit@6 0.84 / 0.78 vs 0.94 / 0.92 in English). Semantic chunking is the default because
passages end at a change of topic instead of mid-sentence and there are 579 fewer passages. The other experiments on
the Experiments page were run before this change, on fixed-size passages.

## How to run

- Tests: `Test.bat` now also runs `scripts/index_test.py` (FAISS Flat, HNSW and IVF against exact search).
- Re-run the matrix: `python -m scripts.ground_truth_matrix` (about 6 minutes on a laptop).
- Chunking: `python -m scripts.chunking_eval --label semantic` (and `--label fixed` with `DATA_DIR` set to a fixed-size knowledge base), then `python -m scripts.chunking_eval --report`.
- Theme: `python -m scripts.theme_test --screenshots` (app running) checks the switch and saves `docs/screenshots/dark_*.png`.

## Files changed

- `backend/app/retrieval/index.py`, `backend/app/config.py`, `backend/app/main.py`: FAISS Flat default, switch endpoint
- `frontend/src/pages/SystemPage.tsx`: vector index switch
- `frontend/src/styles.css`, `frontend/src/lib/theme.ts`, `frontend/src/main.tsx`, `frontend/src/App.tsx`,
  `frontend/src/components/ui.tsx`, `frontend/src/lib/ur.ts`: light and dark mode
- `scripts/ground_truth_matrix.py`, `scripts/index_test.py`, `scripts/theme_test.py`, `Test.bat`, `requirements.txt` (faiss-cpu)
- `backend/app/ingest/chunker.py`, `backend/app/ingest/pipeline.py`, `backend/app/config.py`: semantic chunking
- `scripts/chunking_eval.py`, `eval/roman_urdu.jsonl`, `eval/chunking_runs/`, `eval/experiments/chunking_comparison.json`: chunking evaluation
- `frontend/src/components/LineChart.tsx`, `frontend/src/components/SimpleCharts.tsx`, `frontend/src/pages/AnalyticsPage.tsx`: chart colours follow the theme
- Group number corrected to 17 across the app and docs

## Update 28 Nov 2026: semantic search, online/offline split, UI polish

**Semantic search (keywords to meaning).** `SEARCH_MODE=semantic` is now the default: search and routing use
meaning (multilingual-e5-small embeddings) plus the cross-encoder reranker, with no keyword (BM25) index.
`SEARCH_MODE=hybrid` restores keywords + meaning. Tested on 50 English + 50 Roman Urdu questions:

| Search | Language | Qs | Hit@1 | Hit@3 | Hit@6 | MRR | nDCG@6 |
|---|---|---|---|---|---|---|---|
| Hybrid | English | 50 | 0.74 | 0.9 | 0.92 | 0.821 | 0.832 |
| Hybrid | Roman Urdu | 50 | 0.52 | 0.72 | 0.76 | 0.61 | 0.642 |
| Hybrid | Total | 100 | 0.63 | 0.81 | 0.84 | 0.715 | 0.737 |
| Semantic | English | 50 | 0.74 | 0.9 | 0.9 | 0.817 | 0.824 |
| Semantic | Roman Urdu | 50 | 0.56 | 0.7 | 0.72 | 0.618 | 0.638 |
| Semantic | Total | 100 | 0.65 | 0.8 | 0.81 | 0.718 | 0.731 |

Total Hit@6: hybrid 0.84 vs semantic 0.81; MRR 0.715 vs 0.718. English Hit@6 0.92 vs 0.9; Roman Urdu Hit@6 0.76 vs 0.72. No difference is statistically significant (McNemar p >= 0.45).

**Online and offline AI code separated.** `backend/app/llm/providers.py` is now organised in four marked
sections: 1. SHARED, 2. ONLINE AI (Gemini, Groq, API keys), 3. OFFLINE AI (Ollama local model; the extractive
fallback is in `app/agents/extractive.py`), 4. CHAIN (online first, then offline). The app, the Setup file and
the Start file are the same as before; online and offline still switch automatically.

**UI.** One font family (Plus Jakarta Sans) everywhere; success, warning and error colours are theme
variables, so light and dark mode match; refined cards, buttons, inputs, tables, focus rings and scrollbars;
top-bar items stay on one line. Layout and features are unchanged.

Tests after the change: smoke 21/21, module1 105/105, UI 16 pages, API 37/38 (the rate-limit check needs the
normal limit), index and theme tests pass.

## Update 29 Nov 2026: multi-route query routing, results export, architecture document

**Multi-route query routing** (`backend/app/agents/query_router.py`). Before any search, every message goes down
one of five routes: startup question (to the 6 agents), greeting, out of scope ("prices of vegetables"), live
data ("today's dollar rate") or not allowed ("hide income from FBR"). It compares the message with example
messages for each route (multilingual-e5-small, English, Roman Urdu and Urdu), checks how close the knowledge base
is, and looks for unlawful intent; when in doubt the question stays in scope. Settings: `QUERY_ROUTING`,
`QROUTE_*` in `.env`. Shown as a badge and in "Why this answer?", with clickable example questions.

Results on 200 held-out messages (`eval/route_test.jsonl`; thresholds set on `eval/route_dev.jsonl`):
routing accuracy 95.0%, macro F1 0.923, 1 of 126 startup questions wrongly sent away (fixed after the test),
90.3% of off-topic, live-data and unlawful requests declined before any search. Before routing, 13 of 74 such
messages got an answer built from document passages (including bribery and counterfeit invoices) and every one
searched the documents (4.1 s median); now about 8 ms. Experiments page: "Multi-route query routing".
`Test.bat` checks it (fails below 90% accuracy or above 2% false refusals).

**Results as CSV.** `Export_Results.bat` (scripts/export_results.py) writes every Experiments table and the latest
Evaluation run to `eval/results_csv/` (33 files plus `index.csv`); per-message routing results are in
`eval/results_csv/route_predictions.csv`.

### Audit additions, 29 Nov 2026

* **Conversation follow-ups** ("why?", "and the fee?", "Urdu mein batao") stay with the agents; only pure courtesies
  ("thanks", "bye") get the greeting reply. Check set: `eval/route_followups.jsonl`, 20 of 20, part of `Test.bat`.
* **Roman Urdu glossary** (`retrieval/expand.py`, 138 words): Roman Urdu Hit@6 0.72 -> 0.78, MRR 0.618 -> 0.672,
  English unchanged; not statistically significant with 50 questions (p = 0.38). Experiments page entry.
* **"Not in documents" replies** name the closest documents the knowledge base does have, instead of asking a
  founder to add a document.
* **Freshness note**: questions about the latest or current rule get the source documents named and a reminder to
  confirm the current version on the regulator's website.
* **Analytics**: new "Messages by route (last 30 days)" panel with CSV download.
* Query routing report: 95.0% when first measured; 95.5% after fixing its one false refusal (both recorded).
