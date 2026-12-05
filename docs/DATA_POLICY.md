# Data management, access and update policy

## 1. Two kinds of data

| | Knowledge base | User data |
|---|---|---|
| What | public laws, regulator guides, standards, startup reports | accounts, startup profiles, checklists, chats, questions, feedback |
| Where | `corpus/` (files) and `data/index/` (vectors) | `data/startupgauge.db` only |
| Who can read | every signed-in user sees the document list and the passages in answers | the user themself; admins see the question log without names |
| Who can change | admins only | the user themself |

## 2. Where the documents come from (authority rules)

A document is added only if it comes from one of these, in this order:
1. The official source: the law's own gazette or the regulator's website (SECP, FBR, SBP, PTA, DRAP,
   PSQCA, PSEB, MoITT, Board of Investment, SMEDA, PSX).
2. An official legal database copy of the same text (for example FAOLEX for the Punjab Consumer
   Protection Act, 2005), when the regulator's own site cannot be downloaded.
3. Recognised international standards bodies (NIST, OWASP).
4. Well-known startup guides for founder skills only (pitch decks, fundraising), never for Pakistani law.

`corpus/manifest.json` records the source link, version, who added it and when. The answer card links to
the source so anyone can check the original.

## 3. Admin-only document control

- Add: Knowledge base page, Add a document (PDF with text or TXT, up to 25 MB, choose the agent).
- Update: press Update on a document, upload the new file, write a short change note. The new version is
  searchable at once.
- Remove: press Remove. Its passages are switched off (not deleted) and its file moves to `corpus/archive/`.
- Every action is written to the audit log (System page) with the admin's id and time.

## 4. Versioning

- Each document has a version number and a SHA-256 hash of its file. Uploading an identical file is refused.
- A new version switches the old passages off and keeps the old file in `corpus/archive/<id>_v<n>.<ext>`.
  The table `document_versions` keeps every version with its date, admin and note, so we can always say
  which text an old answer was based on.
- The knowledge base has a version code (shown on the System page). Cached answers and checklists made with
  an older version are not reused; the founder sees "Check again" on their checklist.

## 5. Update policy

| When | What we do |
|---|---|
| A law is amended (Finance Act every June, SECP circulars, new policies) | upload the new consolidated text as a new version within 2 weeks |
| Every 3 months | check each official source link in the manifest for a newer version |
| After adding 5 or more documents | run `python -m scripts.calibrate --write`, then the evaluation |
| Every week (automatic) | the evaluation runs; a drop in Hit@6 or faithfulness of more than 5 points is investigated before the next demo |
| A user reports a wrong answer (thumbs down) | it becomes a candidate test question; an admin checks the source and approves or fixes it |

## 6. Access to user data

- Users can download everything we hold about them (Account, Your data) and delete it.
- The question log stores questions for evaluation. Admins see the question, not the user's name or email.
- Passwords are never stored in plain text; API keys are encrypted.
- Questions are sent to Gemini or Groq only to write the answer, together with the passages. With the local
  Qwen model, nothing leaves the laptop.
- Nothing is sold or shared. Deleting an account removes its data at once.
