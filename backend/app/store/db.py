"""Database layer (SQLAlchemy). Same code runs on SQLite (local) or PostgreSQL + pgvector.

Tables
  documents       one row per source document
  chunks          one row per passage (+ `embedding vector(384)` column in Postgres)
  query_log       every question asked: answer, agents, sources, confidence, timings, feedback
  eval_runs       every evaluation run with its metrics (weekly history)
  gold_candidates questions proposed for the test set (from logs / feedback / new documents)
  document_versions every version of every document (nothing is overwritten without a record)
  users, sessions accounts (email + password, Google, demo) and login sessions
  profiles        the founder's onboarding answers + the profile StartupGauge derives from them
  checklists      the "what applies to me" checklist generated from a profile
  conversations, messages   chat history (memory) per user
  audit_log       who did what: logins, uploads, deletions, key changes, account deletion

Module 1 tables (sign up, accounts and profile; see docs/decisions.md and docs/diagrams/)
  plans           Free, Founder, Team, Incubator with their limits (the super admin can edit them)
  workspaces      one row per startup; every startup record carries its workspace_id
  memberships     who belongs to which workspace, as admin or member
  invitations     email invites: only a hash of the link token is stored, 7 days, one use
  startup_profile the 4-step onboarding answers per workspace, with completed_steps for resume
  investor_preferences the optional 5th onboarding step
  uploaded_file   private files per workspace (stored under private_media/, never a public URL)
  blocked_term    the content filter's word list, English and Urdu
  usage_event     login, signup, question, upload, invite counts per workspace; no names or emails

Organizations and quality (Dec 2026)
  org_chunks      each organization's own knowledge base: passages of its uploaded files, with embeddings;
                  searched only for questions asked inside that workspace
  query_issue     the super admin's (and org admin's) review of problem questions: open, fixed or ignored
  route_example   example questions the super admin added to the query router; they apply to every organization
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from sqlalchemy import (JSON, Boolean, Column, Float, Integer, LargeBinary, MetaData, String, Table,
                        Text, UniqueConstraint, create_engine, event)

from ..config import settings

metadata = MetaData()
IS_PG = settings.vector_store == "postgres"

documents = Table(
    "documents", metadata,
    Column("doc_id", String(120), primary_key=True),
    Column("title", Text, nullable=False),
    Column("domain", String(40), nullable=False),
    Column("domains", JSON),
    Column("url", Text),
    Column("file", Text),
    Column("pages", Integer),
    Column("n_chunks", Integer),
    Column("added_at", String(32)),
    Column("version", Integer, default=1),
    Column("content_hash", String(64)),
    Column("added_by", String(255)),
    Column("status", String(16), default="active"),     # active | removed
    Column("flags", Text),                               # e.g. "instruction-like text found" (prompt-injection check)
)

document_versions = Table(
    "document_versions", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("doc_id", String(120), index=True),
    Column("version", Integer),
    Column("title", Text),
    Column("file", Text),
    Column("content_hash", String(64)),
    Column("pages", Integer),
    Column("n_chunks", Integer),
    Column("status", String(16)),            # active | superseded | removed
    Column("added_at", String(32)),
    Column("added_by", String(255)),
    Column("note", Text),
)

_chunk_cols = [
    Column("idx", Integer, primary_key=True, autoincrement=False),   # row number = position in vector matrix
    Column("chunk_id", String(160), unique=True, nullable=False),
    Column("doc_id", String(120), index=True, nullable=False),
    Column("domain", String(40), index=True),
    Column("domains", JSON),
    Column("section", Text),
    Column("page_start", Integer),
    Column("page_end", Integer),
    Column("header", Text),
    Column("text", Text),
    Column("active", Boolean, default=True),    # False when its document was replaced or removed
]
if IS_PG:
    from pgvector.sqlalchemy import Vector
    _chunk_cols.append(Column("embedding", Vector(384)))
chunks = Table("chunks", metadata, *_chunk_cols)

query_log = Table(
    "query_log", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("request_id", String(64), unique=True, index=True),
    Column("created_at", String(32), index=True),
    Column("user_id", String(128), index=True, nullable=True),     # filled once login is added
    Column("question", Text),
    Column("language", String(8)),
    Column("answer", Text),
    Column("confidence", Float),
    Column("confidence_label", String(16)),
    Column("agents", JSON),
    Column("provider", String(64)),
    Column("degraded", Boolean, default=False),
    Column("abstained", Boolean, default=False),
    Column("citations", JSON),
    Column("trace", JSON),
    Column("latency_ms", Integer),
    Column("cached_from", Integer, nullable=True),
    Column("gold_id", String(64), nullable=True),
    Column("live_score", Float, nullable=True),
    Column("feedback", Integer, nullable=True),        # +1 helpful, -1 not helpful
    Column("feedback_note", Text, nullable=True),
    Column("corpus_version", String(16)),
    Column("q_embedding", LargeBinary),
    Column("personalised", Boolean, default=False),       # tailored answers are never reused for others
    Column("workspace_id", String(36), index=True, nullable=True),   # the organization the question was asked in
    Column("last_used_at", String(32), nullable=True),    # last time the answer cache reused this answer (cache expiry)
    Column("route", String(16), nullable=True),           # in_scope | greeting | out_of_scope | live_data | unsafe | blocked
)

eval_runs = Table(
    "eval_runs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("created_at", String(32), index=True),
    Column("trigger", String(32)),          # manual | full | weekly | catch-up (search only) | cli
    Column("n_questions", Integer),
    Column("metrics", JSON),
    Column("report", JSON),
    Column("corpus_version", String(16)),
    Column("judge", String(64)),
)

gold_candidates = Table(
    "gold_candidates", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("created_at", String(32)),
    Column("source", String(32)),            # feedback | synthetic | manual
    Column("question", Text),
    Column("answer", Text),
    Column("doc_ids", JSON),
    Column("key_facts", JSON),
    Column("status", String(16), default="pending"),   # pending | approved | rejected
    Column("query_log_id", Integer, nullable=True),
)

users = Table(
    "users", metadata,
    Column("id", String(36), primary_key=True),
    Column("email", String(255), unique=True, index=True),
    Column("name", Text),
    Column("picture", Text),
    Column("provider", String(16)),             # email | google | demo
    Column("provider_sub", String(255), index=True),
    Column("password_hash", Text, nullable=True),   # scrypt hash, email accounts only
    Column("occupation", Text, nullable=True),
    Column("organisation", Text, nullable=True),
    Column("city", Text, nullable=True),
    Column("phone", String(32), nullable=True),
    Column("settings", JSON),                     # language, answer style, email updates
    Column("role", String(16), default="founder"),   # founder | admin
    Column("created_at", String(32)),
    Column("last_login", String(32)),
    Column("failed_logins", Integer, default=0),
    Column("locked_until", String(32), nullable=True),
    Column("totp_secret", Text, nullable=True),        # two-step verification key, encrypted
    Column("totp_enabled", Boolean, default=False),
    Column("backup_codes", JSON, nullable=True),       # SHA-256 hashes of one-time backup codes
    Column("email_verified", Boolean, nullable=True),  # Module 1: email accounts must click the link first
    Column("language", String(4), nullable=True),      # Module 1: page language, en or ur (emails use it too)
    Column("is_active", Boolean, nullable=True),       # Module 1: the super admin can deactivate an account
)

sessions = Table(
    "sessions", metadata,
    Column("token_hash", String(64), primary_key=True),   # only a hash of the cookie is stored
    Column("user_id", String(36), index=True),
    Column("created_at", String(32)),
    Column("expires_at", String(32)),
    Column("public_id", String(16)),          # shown on the account page; the token itself never is
    Column("device", Text),                   # browser and system, from the User-Agent header
    Column("last_seen", String(32)),
    Column("workspace_id", String(36), nullable=True),   # Module 1: the workspace chosen in this session
)

profiles = Table(
    "profiles", metadata,
    Column("user_id", String(36), primary_key=True),
    Column("profile", JSON),          # the onboarding answers, as given
    Column("derived", JSON),          # what StartupGauge works out: segment, agents, matched rules, documents
    Column("completed", Boolean, default=False),
    Column("updated_at", String(32)),
)

checklists = Table(
    "checklists", metadata,
    Column("user_id", String(36), primary_key=True),
    Column("items", JSON),
    Column("profile_hash", String(16)),
    Column("corpus_version", String(16)),
    Column("created_at", String(32)),
)

conversations = Table(
    "conversations", metadata,
    Column("id", String(36), primary_key=True),
    Column("user_id", String(36), index=True),
    Column("workspace_id", String(36), index=True, nullable=True),    # the organization it was held in: its files may be quoted
    Column("title", Text),
    Column("summary", Text),          # rolling summary of older turns (long-chat memory)
    Column("created_at", String(32)),
    Column("updated_at", String(32), index=True),
)

messages = Table(
    "messages", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("conversation_id", String(36), index=True),
    Column("role", String(16)),       # user | assistant
    Column("content", Text),
    Column("request_id", String(64), nullable=True),
    Column("created_at", String(32)),
)

audit_log = Table(
    "audit_log", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("at", String(32), index=True),
    Column("user_id", String(36), nullable=True),
    Column("action", String(48)),
    Column("detail", Text),
    Column("target_type", String(32), nullable=True),    # Module 1: workspace, membership, invite, file, profile ...
    Column("target_id", String(64), nullable=True),
    Column("workspace_id", String(36), nullable=True),
    Column("details", JSON, nullable=True),              # Module 1: structured details, e.g. old and new values
)

# ------------------------------------------------------------------ Module 1
plans = Table(
    "plans", metadata,
    Column("key", String(16), primary_key=True),          # free | founder | team | incubator
    Column("name", String(40)),
    Column("price_pkr", Integer),                         # display only, no payment is taken
    Column("max_members", Integer),
    Column("max_questions_per_month", Integer),
    Column("max_uploads", Integer),
    Column("max_upload_mb", Integer),
    Column("sort", Integer),
    Column("note", Text),
)

workspaces = Table(
    "workspaces", metadata,
    Column("id", String(36), primary_key=True),
    Column("name", String(80)),
    Column("slug", String(100), index=True),
    Column("plan", String(16), default="free"),
    Column("created_by", String(36)),
    Column("created_at", String(32)),
    Column("is_active", Boolean, default=True),
    Column("settings", JSON, nullable=True),              # e.g. {"members_can_upload": true}
)

memberships = Table(
    "memberships", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("workspace_id", String(36), index=True),
    Column("user_id", String(36), index=True),
    Column("role", String(8)),                            # admin | member
    Column("invited_by", String(36), nullable=True),
    Column("joined_at", String(32)),
    UniqueConstraint("user_id", "workspace_id", name="uq_membership_user_workspace"),
)

invitations = Table(
    "invitations", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("workspace_id", String(36), index=True),
    Column("email", String(255), index=True),
    Column("role", String(8)),
    Column("token", String(64), unique=True),             # SHA-256 of the link token; the token itself is only in the email
    Column("invited_by", String(36)),
    Column("created_at", String(32)),
    Column("expires_at", String(32)),
    Column("accepted_at", String(32), nullable=True),
    Column("accepted_by", String(36), nullable=True),
    Column("revoked", Boolean, default=False),
)

startup_profile = Table(
    "startup_profile", metadata,
    Column("workspace_id", String(36), primary_key=True),  # one profile per workspace
    Column("startup_name", Text), Column("one_line_idea", Text), Column("sector", String(24)),
    Column("stage", String(16)), Column("city", Text), Column("province", String(16)), Column("team_size", String(10)),
    Column("legal_form", String(20)), Column("secp_incorporated", String(10)), Column("has_ntn", String(10)),
    Column("pseb_registered", String(10)), Column("sells_abroad", String(10)), Column("customer_type", String(10)),
    Column("customer_locations", JSON), Column("data_collected", JSON), Column("data_storage", String(16)),
    Column("online_payments", String(10)), Column("has_privacy_policy", String(10)), Column("has_terms", String(10)),
    Column("top_needs", JSON), Column("raising_money", String(10)), Column("amount_needed", Float),
    Column("raise_by", String(10)), Column("marketing_budget_band", String(16)),
    Column("answers", JSON),                               # every answer as given (also the older onboarding keys)
    Column("completed_steps", JSON),                       # e.g. [1, 2] so a founder can resume at step 3
    Column("updated_at", String(32)),
)

investor_preferences = Table(
    "investor_preferences", metadata,
    Column("workspace_id", String(36), primary_key=True),
    Column("amount_needed", Float), Column("stage", String(16)), Column("investor_type", JSON),
    Column("wants_from_investor", JSON), Column("equity_range", String(16)), Column("local_or_foreign", String(16)),
    Column("updated_at", String(32)),
)

uploaded_file = Table(
    "uploaded_file", metadata,
    Column("id", String(36), primary_key=True),           # random, so IDs cannot be guessed
    Column("workspace_id", String(36), index=True),
    Column("uploaded_by", String(36)),
    Column("original_name", Text),                        # kept only here; the file on disk has a random name
    Column("stored_path", Text),
    Column("file_type", String(8)),                       # pdf | docx | txt (checked from the content)
    Column("size_bytes", Integer),
    Column("status", String(12), default="stored"),       # stored | processing | ready | failed (Module 3)
    Column("created_at", String(32)),
    Column("n_passages", Integer, nullable=True),         # passages in the organization's knowledge base
    Column("error", Text, nullable=True),                 # why indexing failed, in plain words
    Column("flags", Text, nullable=True),                 # e.g. instruction-like text found (prompt-injection check)
    Column("indexed_at", String(32), nullable=True),
)

# ------------------------------------------------------------------ organizations and quality
org_chunks = Table(
    "org_chunks", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("workspace_id", String(36), index=True, nullable=False),   # every search filters by this
    Column("file_id", String(36), index=True, nullable=False),
    Column("chunk_no", Integer),
    Column("title", Text),
    Column("section", Text),
    Column("page_start", Integer),
    Column("page_end", Integer),
    Column("header", Text),
    Column("text", Text),
    Column("embedding", LargeBinary),                     # 384 float32 values, normalised
)

query_issue = Table(
    "query_issue", metadata,
    Column("log_id", Integer, primary_key=True, autoincrement=False),   # one row per problem question
    Column("status", String(12), default="open"),         # open | fixed | ignored
    Column("note", Text, nullable=True),
    Column("updated_by", String(36), nullable=True),
    Column("updated_at", String(32), nullable=True),
    Column("recheck", JSON, nullable=True),               # the latest re-run with the current system
)

route_example = Table(
    "route_example", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("route", String(16)),                          # in_scope | out_of_scope | live_data | greeting | unsafe
    Column("text", Text),
    Column("source_log_id", Integer, nullable=True),
    Column("added_by", String(36), nullable=True),
    Column("created_at", String(32)),
    Column("active", Boolean, default=True),
)

blocked_term = Table(
    "blocked_term", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("term", String(80), unique=True),
    Column("language", String(4)),                        # en | ur
    Column("is_active", Boolean, default=True),
    Column("added_by", String(36), nullable=True),
    Column("created_at", String(32)),
)

usage_event = Table(
    "usage_event", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("workspace_id", String(36), index=True, nullable=True),
    Column("event_type", String(12), index=True),          # login | signup | question | upload | invite
    Column("tokens", Integer, nullable=True),
    Column("cost_pkr", Float, nullable=True),
    Column("seconds", Float, nullable=True),
    Column("created_at", String(32), index=True),
)

_engine = None


def engine():
    global _engine
    if _engine is None:
        if IS_PG:
            url = settings.database_url
            if url.startswith("postgresql://"):
                url = url.replace("postgresql://", "postgresql+psycopg://", 1)
            _engine = create_engine(url, pool_pre_ping=True, future=True)
        else:
            path = Path(settings.data_dir) / "startupgauge.db"
            _engine = create_engine(f"sqlite:///{path}", future=True,
                                    connect_args={"check_same_thread": False, "timeout": 30})

            @event.listens_for(_engine, "connect")
            def _pragmas(conn, _):
                cur = conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")      # readers don't block the writer
                cur.execute("PRAGMA synchronous=NORMAL")
                cur.close()
    return _engine


def init_db() -> None:
    eng = engine()
    if IS_PG:
        with eng.begin() as c:
            c.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
    metadata.create_all(eng)
    _migrate(eng)
    _place_old_chats(eng)
    _seed_knowledge(eng)
    _refresh_section_names(eng)
    _add_new_runs(eng)
    _module1_defaults(eng)
    if IS_PG:
        with eng.begin() as c:
            c.exec_driver_sql(
                f"CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw ON chunks USING hnsw "
                f"(embedding vector_cosine_ops) WITH (m = {settings.hnsw_m}, ef_construction = {settings.hnsw_ef_construction})")


def _seed_knowledge(eng) -> None:
    """A fresh copy from GitHub has the vectors (data/index) but no database, because startupgauge.db also holds
    accounts and is never uploaded. data/seed/knowledge.db holds only the public documents, their passages and
    the past evaluation runs, so the first start fills the empty tables from it. Existing data is never touched."""
    import json
    import sqlite3

    from sqlalchemy import func, insert, select

    from ..config import ROOT
    seed = ROOT / "data" / "seed" / "knowledge.db"
    if IS_PG or not seed.exists():
        return
    with eng.connect() as c:
        if c.execute(select(func.count()).select_from(chunks)).scalar():
            return
    src = sqlite3.connect(f"file:{seed.as_posix()}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    try:
        with eng.begin() as c:
            for name in ("documents", "document_versions", "chunks", "eval_runs"):
                table = metadata.tables[name]
                if c.execute(select(func.count()).select_from(table)).scalar():
                    continue
                kinds = {col.name: col.type for col in table.columns}
                rows = []
                for r in src.execute(f"SELECT * FROM {name}"):      # names come from the fixed list above
                    row = {}
                    for k in r.keys():
                        if k not in kinds:
                            continue
                        v = r[k]
                        if isinstance(kinds[k], JSON) and isinstance(v, str):
                            v = json.loads(v)
                        elif isinstance(kinds[k], Boolean) and v is not None:
                            v = bool(v)
                        row[k] = v
                    rows.append(row)
                for i in range(0, len(rows), 500):
                    c.execute(insert(table), rows[i:i + 500])
    finally:
        src.close()


def _refresh_section_names(eng) -> None:
    """The project was updated and data/seed has better section names for the same passages: a database made earlier takes
    them over, so it matches the vectors in data/index again. Uploaded documents and changed passages are left alone."""
    import sqlite3

    from sqlalchemy import select, update

    from ..config import ROOT
    seed = ROOT / "data" / "seed" / "knowledge.db"
    if IS_PG or not seed.exists():
        return
    with sqlite3.connect(f"file:{seed.as_posix()}?mode=ro", uri=True) as src:
        new = {r[0]: r[1:] for r in src.execute("SELECT chunk_id, section, header, text FROM chunks")}
    with eng.begin() as c:
        for r in c.execute(select(chunks.c.idx, chunks.c.chunk_id, chunks.c.header, chunks.c.text)).all():
            n = new.get(r.chunk_id)
            if n and n[1] != r.header and n[2] == r.text:
                c.execute(update(chunks).where(chunks.c.idx == r.idx).values(section=n[0], header=n[1]))


def _add_new_runs(eng) -> None:
    """The project was updated and data/seed holds newer evaluation runs: a database made earlier gets them too."""
    import json
    import sqlite3
    from contextlib import closing

    from sqlalchemy import insert, select

    from ..config import ROOT
    seed = ROOT / "data" / "seed" / "knowledge.db"
    if IS_PG or not seed.exists():
        return
    with eng.begin() as c, closing(sqlite3.connect(f"file:{seed.as_posix()}?mode=ro", uri=True)) as src:
        have = set(c.execute(select(eval_runs.c.created_at)).scalars())
        names = [col.name for col in eval_runs.columns if col.name != "id"]
        for r in src.execute(f"SELECT {', '.join(names)} FROM eval_runs ORDER BY id"):      # our own column names
            row = dict(zip(names, r))
            if row["created_at"] not in have:
                row.update(metrics=json.loads(row["metrics"]), report=json.loads(row["report"]))
                c.execute(insert(eval_runs).values(**row))


def _migrate(eng) -> None:
    """Older databases get the new columns added (nothing is deleted)."""
    from sqlalchemy import inspect
    insp = inspect(eng)
    for table in metadata.sorted_tables:
        if not insp.has_table(table.name):
            continue
        have = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name not in have and not col.primary_key:
                ddl = col.type.compile(dialect=eng.dialect)
                with eng.begin() as c:
                    c.exec_driver_sql(f'ALTER TABLE {table.name} ADD COLUMN "{col.name}" {ddl}')


def _place_old_chats(eng) -> None:
    """Chats from before they belonged to an organization: the question log knows where each question was asked."""
    with eng.begin() as c:
        c.exec_driver_sql(
            "UPDATE conversations SET workspace_id = (SELECT q.workspace_id FROM messages m JOIN query_log q "
            "ON q.request_id = m.request_id WHERE m.conversation_id = conversations.id AND q.workspace_id IS NOT NULL "
            "ORDER BY m.id LIMIT 1) WHERE workspace_id IS NULL")


def _module1_defaults(eng) -> None:
    """Accounts that existed before Module 1 keep working: they count as verified and active.
    A fresh database gets the 4 plans and the starting list of blocked words."""
    from sqlalchemy import func, insert, select, update
    with eng.begin() as c:
        c.execute(update(users).where(users.c.email_verified.is_(None)).values(email_verified=True))
        c.execute(update(users).where(users.c.is_active.is_(None)).values(is_active=True))
        c.execute(update(users).where(users.c.language.is_(None)).values(language="en"))
        if not c.execute(select(func.count()).select_from(plans)).scalar():
            from ..module1.plans import DEFAULT_PLANS
            c.execute(insert(plans), DEFAULT_PLANS)
        if not c.execute(select(func.count()).select_from(blocked_term)).scalar():
            from ..module1.moderation import SEED_TERMS
            c.execute(insert(blocked_term), [{"term": t, "language": lang, "is_active": True, "created_at": now()}
                                             for t, lang in SEED_TERMS])


def audit(action: str, detail: str = "", user_id: str | None = None, target_type: str | None = None,
          target_id: str | None = None, workspace_id: str | None = None, details: dict | None = None) -> None:
    """Security log. Never stores passwords, keys or full question text."""
    try:
        with engine().begin() as c:
            c.execute(audit_log.insert().values(at=now(), user_id=user_id, action=action, detail=detail[:500],
                                                target_type=target_type, target_id=target_id,
                                                workspace_id=workspace_id, details=details))
    except Exception as e:  # noqa: BLE001
        print("audit log error:", e)


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def usage(event_type: str, workspace_id: str | None, tokens: int | None = None, cost_pkr: float | None = None,
          seconds: float | None = None) -> None:
    """Module 1 usage counter (no names, emails or text). Plan limits count these rows."""
    try:
        with engine().begin() as c:
            c.execute(usage_event.insert().values(workspace_id=workspace_id, event_type=event_type, tokens=tokens,
                                                  cost_pkr=cost_pkr, seconds=seconds, created_at=now()))
    except Exception as e:  # noqa: BLE001
        print("usage log error:", e)
