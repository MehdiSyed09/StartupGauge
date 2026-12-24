# RAG upgrades, December 2026

What was wrong with the search and answer pipeline, what was changed, what each change is worth in numbers, and what
was tried and thrown away. Every number can be produced again (section 6).

## 1. What the audit found

| # | Problem | Why it matters |
|---|---|---|
| 1 | The router was a lock: only the documents of the one or two chosen agents were searched | When the router was wrong, the right law was never looked at. On 301 machine-written questions the router missed the right field for about 1 in 5 |
| 2 | A message with two questions was searched as one | One half usually pushed the other out: evidence for both halves was found in 5% of 40 messages |
| 3 | A weak search went straight to "not found" | Mostly hurt Roman Urdu and everyday wording |
| 4 | A fact one sentence outside the passage was lost, and the verifier could not see it | Laws often continue in the next passage |
| 5 | A startup blog and an Act looked equally strong to the reader | A founder should know when advice is not law |
| 6 | The weekly evaluation in GitHub passed at any score | A broken model would have stayed green |
| 7 | Nothing noticed when real questions started to fail more often | Sir Waleed asked for deviation detection |
| 8 | Saved answers never expired | Sir Waleed asked for removal after 10 to 20 days |

## 2. What Sir Waleed asked for in the meetings, and what goes further

| Topic in the meeting notes | Now in the app | Where |
|---|---|---|
| Contextual retrieval | The text around the two best passages goes to the writer and the verifier ("parent context"); the title and section were already part of every embedding | `retrieval/parent.py` |
| Knowledge escalation | Weak evidence is searched again: in other words plus a guessed passage with an AI key (RAG-Fusion and HyDE), with keywords without one. Only then "not found" | `agents/orchestrator.py: _escalate` |
| Deep research agent | "Deep research" on the Ask page: plans up to 5 questions, answers each with the full checked pipeline, one source list, a verified summary, and an open list of what the documents do not cover | `agents/research.py` |
| Decision weightage | Every cited source shows its share of the evidence: relevance times authority of the document type | `retrieval/authority.py` |
| Deviation: detect, analyse, refine, revalidate | Model health page: quality gate, statistical test on real questions, failed questions grouped by meaning, and buttons to the pages that fix them | `evaluation/monitor.py` |
| Cache removal after 10 to 20 days | A saved answer unused for 20 days is not reused | `config.py: cache_expiry_days` |

Beyond what was asked:

- **Evidence chooses the specialist.** All documents are searched once; the router gives a small bonus; the agents that
  own the best passages answer.
- **Several questions in one message** are split by rules (no AI call) and searched one by one.
- **Highlighted evidence.** In each source the sentences the answer came from are marked.
- **RAG lab** (super admin): one question, every step in the open, side by side with other methods. Works offline.
- **Ask next.** Follow-up questions, only ones the documents are known to answer.
- **Larger ground truth.** 301 questions written by an AI model from single passages and 40 two-part messages.
- **Confidence calibration** in every evaluation: how often High, Medium and Low answers are actually right.
- Ask page: Stop button, chats on phones, search in chats, copy with sources, save a report.

## 3. Measured: before and after

| Question set | Questions | Right passage first | Right passage in top 6 | MRR | Right agent | Key facts in context |
|---|---|---|---|---|---|---|
| Hand-checked questions | 50 | 0.74 to 0.74 | 0.90 to 0.92 | 0.82 to 0.82 | 0.98 to 1.00 | 0.90 to 0.95 |
| Same questions in Roman Urdu | 50 | 0.58 to 0.56 | 0.82 to 0.82 | 0.68 to 0.67 | 0.98 to 1.00 | 0.85 to 0.90 |
| Machine-written, held out | 150 | 0.71 to 0.83 | 0.75 to 0.95 | 0.72 to 0.88 | 0.77 to 0.97 | 0.74 to 0.93 |

Two questions in one message (40): evidence for both parts found 5% before, 75% after; average share of parts found 42% before, 88% after.

Before = the design until 21 December 2026. After = this version. Same index, same models, no AI.

Knowledge escalation, measured on the questions whose first search was weak (AI wording by Gemini):

| Weak questions | n | Right passage found with enough evidence, before | After, AI wording | After, keywords only |
|---|---|---|---|---|
| Roman Urdu | 34 | 12 | 32 | 12 |
| Machine-written | 36 | 20 | 22 | 24 |
| Off-topic (should NOT pass) | 18 | 4 pass | 4 pass | 4 pass |

The whole system on the 60 hand-checked questions (before = 22 December, after the number check was added):

| Score | Offline, before | Offline, after | Gemini, before | Gemini, after |
|---|---|---|---|---|
| Key facts correct | 0.66 | 0.66 | 0.91 | 0.92 |
| Citations on the right page | 0.64 | 0.61 | 0.74 | 0.76 |
| Startup questions answered | 0.98 | 0.98 | 0.98 | 1.00 |
| Off-topic questions refused | 0.90 | 0.90 | 0.90 | 0.90 |

- With 50 questions, one question moves a score by 0.02, so the Gemini differences are small. What did change: the term of a
  patent is now answered (before: "not in the passages"), and the electronic signature answer now cites the Electronic
  Transactions Ordinance instead of the cybercrime Act.
- **The offline citation score went down.** Searching all documents adds a second source more often, and the test set lists
  only one right page per question. In the two questions that changed, one extra source was correct (a SMEDA guide on the
  PSQCA licence) and one was not useful.
- **The confidence label needed work** (done in section 7). With Gemini, answers marked High had 0.90 of the key facts (34 answers) and Medium
  0.97 (15 answers). The label shows how well an answer is supported by its sources; it does not yet predict which answers are right.
- The Gemini runs were made through Google's OpenAI-compatible address with `gemini-3.5-flash-lite`, with the project's own
  prompts, search and verifier. Groq was not measured again after this upgrade.


## 4. Tried and not used

| Idea | Result | Decision |
|---|---|---|
| Reorder results by authority | No gain; the stronger setting was slightly worse on the hand-checked set | Authority is shown, not used for ranking |
| Train our own adapter on top of the embedding model (contrastive training on 151 questions) | Strong version much worse on held-out questions, gentle version no clear gain | Not used: too little training data |
| Search everything and ignore the router | Slightly worse on the hand-checked set than a small bonus | Small bonus kept |
| Keyword search for every question | No significant difference (Experiments page) | Only used when the first search is weak and no AI is available |

## 5. Limits, honestly

- The 301 questions were written by an AI model, each from one passage. Each key fact was checked word for word against
  its passage, but **no person has reviewed them**. They are used to compare two designs, not as proof of accuracy. The
  hand-checked 60 stay the official test set.
- Several hand-checked questions are used again inside the two-part set, so that set is not independent of it.
- Roman Urdu without an AI key did not improve; one or two questions moved down.
- Offline deep research uses general founder questions, because planning needs an AI model.
- The planner and the summary are AI-written. Every sentence is checked against its source for numbers and support, but a
  rule can still be described more generally than the law states it. The sources are one click away for that reason.
- Everyday words that no document uses ("pension money" for provident fund) can still end in "not found".
- One deep research report makes about 8 to 15 AI calls (measured on one topic) but counts as one question in the plan limits, so it uses up a
  free Gemini or Groq key faster.
- The change detector needs at least 20 real questions on each side before it says anything.

## 6. Run it again

`python -m scripts.advanced_rag_eval` writes the table of section 3 (also on the Experiments page).
`python -m scripts.run_eval --gate` runs the 60 questions and fails below `eval/baseline.json`; `Run_Evaluation.bat` runs
the same test set on Windows. `python -m scripts.smoke_test` covers every feature above with simulated AI models.

## 7. Second round: what strong RAG systems do that ours did not

| What was missing | What the app does now | Where |
|---|---|---|
| Exact references. Meaning search is poor at "section 21" | The question's section is opened directly from a map of every section of every law. A section number beyond the end of a law gets "there is no such section", not a neighbour | `retrieval/statutes.py`, `agents/lookup.py` |
| Following references. A law says "subject to section 39" and the answer stopped there | The one section the best passages point to, if it helps with the question, is read too | `agents/lookup.py: follow_pointers` |
| Right names on citations. A passage carried the name of the section it started in | All 10,197 passages were relabelled with the section their text belongs to. The text, the cuts and the counts did not change | `scripts/relabel_sections.py` |
| Safe arithmetic. AI models get sums wrong and sound sure | The model writes the sum, the program works it out and shows it. Numbers in the sum must come from the sources or the founder | `agents/calculator.py` |
| Self-correction | Sentences that fail the fact check go back to the writer once, with the reason. The new version is kept only if it is measurably better | `agents/drafting.py: repair` |
| Honest confidence | The score is learned from 151 questions (right document present, and the same question with it hidden) and tested on 150 others | `agents/result.py`, `scripts/calibrate_confidence.py` |
| Follow-up questions ("and for an LLP?") | Rewritten to stand on their own before the search | `agents/memory.py` |
| Knowing when to ask back | One missing fact that changes the answer (such as province) is asked for, with buttons | `agents/drafting.py` |
| Admitting half answers | "Partly answered" when the documents cover only part of the question | `agents/orchestrator.py` |
| Old facts told as new | The year of a report is shown to the writer and the reader; the writer knows today's date | `retrieval/authority.py` |
| Foreign rules told as ours | The US small business guides are marked "US guide, general advice only" and their legal parts are left out | `retrieval/authority.py` |
| A dead end at "not found" | The closest pages are listed with links, clearly marked as not an answer | `agents/orchestrator.py: _closest` |
| A limit on waiting | The optional AI steps (second look, second judge, repair) are skipped once a question has taken 25 seconds | `config.py: extra_steps_within_s` |
| Questions about the library itself | "Which tax laws do you have?" is answered from the document list | `agents/library.py` |

### Measured

Search, before and after the relabelling (same models): hand-checked questions, right passage first 0.74 to 0.76, in the
top 6 0.92 to 0.92, MRR 0.825 to 0.837. Machine-written, held out: 0.833 to 0.840, 0.953 to 0.947, 0.878 to 0.882. This is
level, not better: the gain is that a citation now names the right section.

Confidence on the 150 held-out questions, each searched with and without its document: Brier score 0.192 to 0.134,
calibration error 0.174 to 0.048 (lower is better for both), AUC 0.868 to 0.883.

The whole system on the 60 hand-checked questions, 23 December 2026:

| Score | Offline, first round | Offline, now | Gemini, first round | Gemini, now |
|---|---|---|---|---|
| Key facts correct | 0.66 | 0.70 | 0.92 | 0.96 |
| Citations on the right page | 0.61 | 0.63 | 0.76 | 0.75 |
| Startup questions answered | 0.98 | 0.98 | 1.00 | 1.00 |
| Off-topic questions refused | 0.90 | 0.90 | 0.90 | 0.90 |

A second full run with Gemini on 24 December, stored in the app and shown on the Evaluation page: key facts 0.94, citations
0.76, startup questions answered 1.00, off-topic questions refused 0.90, sentences backed by a source 0.80. Two runs of the
same system differ by one question, so read the result as "about 0.95". The confidence label was not a good guide in this
run: answers marked High had 0.97 of the key facts, Medium 0.89 and Low 1.00 (9 answers each for Medium and Low). The slowest answer times
include waiting for the free limit of the key.

One question is 0.02 here, so the Gemini step from 0.92 to 0.96 is two questions: a hint, not proof. The off-topic question that Gemini did not refuse
asks about registering with Companies House in the United Kingdom. The answer says that this is not in the documents, then
explains registration in Pakistan, and is marked "Partly answered". Groq was not measured in this round.

A fault found while testing under load: when several people asked the first questions after a start at the same moment, 7 of
12 requests failed, because two tables of example questions were read before they were complete. This was also in the
first round. It is fixed and tested (smoke test 25).

### Everyday words: the biggest weakness that is left

`eval/founder_voice.jsonl` holds 40 questions in the words a founder would use ("a customer paid me with a cheque and it
bounced"). They were written for this test while the system was being built; no founder wrote or reviewed them.

| 40 everyday questions | Result |
|---|---|
| The right document is among the 6 passages found | 36 |
| Answered with no AI model | about 1 in 4 of the 20 test questions; the rest end in "not found" |
| Answered with Gemini | 36 |
| ...and the answer cites the right document | 35 |

The search finds the right law, but the local reranker scores everyday wording too low to trust. With an AI key the
question is searched again in legal words. The imagined passage is now scored in its own legal wording: before that change 7
of the first 25 questions ended in "not found". Citing the right document is not the same as a right answer, and the 36
answers were read by the developer only, not by a lawyer.

A larger reranker (bge-reranker-v2-m3, 0.57 GB) was tested as the fix for offline use. It put the right document first on 72% of these
questions against 51%, but it separates answerable from off-topic questions no better (AUC 0.863 against 0.859), did not
help Roman Urdu, and took about 0.8 seconds per passage on one processor core, so it was not added. A table of everyday words helps only the
wordings that are in it: questions it was not written for did not improve.

## 8. Five-minute demo

1. **RAG lab** (super admin): "Who is exempt from being regarded as carrying on broker-dealer services?" The router says tax.
   The new search finds the Virtual Assets Act anyway; "Old design: router decides" only sees tax law and misses it.
2. **RAG lab** again: "When is the first annual general meeting due, and what is the punishment for unauthorized access to
   data?" Two parts, two laws.
3. **Ask**: the same two-part question, then "Why this answer?" for the highlighted sentences, the kind of document and its weight.
4. **Ask, Deep research** (needs an AI key): "What do I need before I launch a food delivery app in Lahore?" The plan, the
   checked sections, one source list.
5. **Model health**: the quality gate, then what people could not find.
