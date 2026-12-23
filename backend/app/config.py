"""
Central configuration.

Every value can be overridden with an environment variable of the same name
(or a line in the `.env` file in the project root), e.g.  TOP_K_FINAL=8

The "SCALING PARAMETERS" block is the answer to "which parameters change as the
number of documents grows" - see docs/ARCHITECTURE.md for how to tune each one.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # project root (sg_rag/)


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


@dataclass
class Settings:
    # ---------- paths ----------
    corpus_dir: str = str(ROOT / "corpus")
    data_dir: str = str(ROOT / "data")
    eval_dir: str = str(ROOT / "eval")
    models_dir: str = str(ROOT / "models")

    # ---------- storage ----------
    # "local"    = SQLite + numpy vectors (zero setup, default for laptops)
    # "postgres" = PostgreSQL + pgvector with an HNSW index (production / proposal stack)
    vector_store: str = "local"
    database_url: str = "postgresql://startupgauge:startupgauge@localhost:5432/startupgauge"

    # ---------- local models (run offline, no API errors) ----------
    embed_model: str = "intfloat/multilingual-e5-small"   # 384-dim, multilingual (Urdu + English), int8, 118 MB
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"   # cross-encoder, 80 MB

    # ---------- LLM providers (tried in this order) ----------
    gemini_api_key: str = ""
    groq_api_key: str = ""
    gemini_models: str = "gemini-3.5-flash-lite,gemini-flash-lite-latest,gemini-2.5-flash"   # 2.5 is closed to new keys (Dec 2026)
    groq_models: str = "openai/gpt-oss-120b,openai/gpt-oss-20b"   # Groq retired the Llama models (Dec 2026)
    ollama_enabled: bool = True           # local fallback model, used only if Ollama is running
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_models: str = "qwen2.5:3b,llama3.2:3b"
    ollama_timeout: float = 300.0         # local models are slow on a laptop CPU; a long prompt can take minutes
    llm_connect_timeout: float = 8.0      # seconds to open a connection
    llm_read_timeout: float = 30.0        # seconds to wait for the answer, then the next provider takes over
    llm_retries: int = 1                  # extra attempts per model before moving on
    circuit_breaker_failures: int = 3     # failures in a row before a provider is skipped...
    circuit_breaker_cooldown: int = 60    # ...for this many seconds
    circuit_breaker_timeout_cooldown: int = 300   # a provider that timed out is skipped for 5 minutes
    temperature: float = 0.0              # 0 = same question -> same answer (consistency)

    # ---------- SCALING PARAMETERS (tune as the corpus grows) ----------
    chunk_words: int = 220                # target chunk size in words
    chunk_overlap_words: int = 40         # overlap between neighbouring chunks
    chunking: str = "semantic"            # semantic (cut where the meaning changes) | fixed (every chunk_words words)
    semantic_min_words: int = 80          # semantic: a passage is at least this long before a topic cut
    semantic_max_words: int = 300         # semantic: a passage is never longer than this
    semantic_breakpoint_percentile: int = 85   # semantic: cut at the biggest 15% meaning changes in a document
    top_k_dense: int = 40                 # candidates from vector search
    # search_mode: "semantic" = meaning-based search only (embeddings + cross-encoder reranker, no keyword index)
    #              "hybrid"   = meaning-based search + keyword (BM25) search, merged with RRF
    # advanced RAG (docs/ADVANCED_RAG.md has the measurements behind every one of these)
    route_bonus: float = 2.0              # all documents are searched; the router's agents get this many extra points
    split_questions: bool = True          # two questions in one message: search each part on its own (retrieval/multiquery.py)
    max_subquestions: int = 3             # at most this many parts
    parent_context: bool = True           # give the AI writer the text around the best passages (small-to-big)
    parent_passages: int = 2              # for this many of the best passages
    parent_chars: int = 1200              # at most this much extra text on each side
    escalation: bool = True               # weak evidence: search again with other wordings before giving up
    escalate_below_logit: float = 1.0     # best passage below this = weak evidence
    follow_references: bool = True        # the best passage points to another section that helps: read that one too
    reference_min_logit: float = 1.0      # ...only if it is this relevant to the question
    repair: bool = True                   # sentences that fail the fact check go back to the writer once
    repair_above: float = 0.34            # ...if a number is wrong, or more than this share of the sentences failed
    extra_steps_within_s: float = 25.0    # second look, second judge and repair start only this soon after the question
    research_questions: int = 5           # deep research: at most this many sub-questions
    cache_expiry_days: int = 20           # a saved answer nobody asked for in this many days is not reused any more
    search_mode: str = "semantic"
    # multi-route query routing (agents/query_router.py): send greetings, off-topic, live-data and unlawful
    # requests down their own route instead of searching the documents
    query_routing: bool = True
    qroute_margin: float = 0.015         # a non-startup route must beat the startup route by this much
    qroute_strong: float = 0.05          # ...a clear lead sends it away unless the documents are very close
    qroute_history_extra: float = 0.02   # stricter inside a conversation (follow-ups are usually in scope)
    qroute_kb_max: float = 0.87          # ...and the closest passage must be less similar than this
    qroute_kb_far: float = 0.83          # below this the documents have nothing close: a smaller lead is enough
    qroute_kb_strong: float = 0.89       # documents this close keep the question in scope whatever the lead
    top_k_bm25: int = 40                  # candidates from keyword search (hybrid mode only)
    rrf_k: int = 60                       # Reciprocal Rank Fusion constant
    top_k_rerank: int = 30                # candidates sent to the cross-encoder
    top_k_final: int = 6                  # passages given to an agent
    max_chunks_per_doc: int = 3           # diversity: cap passages from one document
    bm25_k1: float = 1.4
    bm25_b: float = 0.75
    router_max_agents: int = 2            # consult at most this many specialists
    router_margin: float = 0.035          # 2nd agent consulted if within this score of the 1st
    abstain_rerank_logit: float = -2.0    # best passage below this -> "not in documents" (calibrated on the test set)
    support_threshold: float = 0.0        # verifier: sentence supported if CE logit above this
    cache_similarity: float = 0.95        # reuse a previous answer above this similarity
    gold_match_similarity: float = 0.90   # compare live questions with the test set above this
    vector_index: str = "faiss_flat"      # faiss_flat (exact, default) | hnsw (FAISS HNSW) | ivf (FAISS IVF-Flat) | flat (numpy); see docs/BENCHMARKS.md
    ivf_nprobe: int = 8                   # IVF: how many clusters to search
    urdu_dense_floor: float = 0.80        # Urdu without an AI translator: meaning-only search gate (calibrated)
    hnsw_m: int = 16                      # HNSW graph degree (FAISS and pgvector)
    hnsw_ef_construction: int = 64
    hnsw_ef_search: int = 80

    # ---------- organizations (each workspace's own knowledge base) and quality monitoring ----------
    org_knowledge_base: bool = True       # index uploaded files and search them for that organization only
    org_top_k_dense: int = 30             # candidates from an organization's own documents
    qroute_learned: bool = True           # use the example questions the super admin added to the router
    quality_slow_ms: int = 20000          # an answer slower than this counts as a problem
    quality_low_confidence: float = 0.4   # an answer below this confidence counts as a problem

    # ---------- evaluation ----------
    eval_schedule_cron: str = "0 2 * * 0"   # every Sunday 02:00 (server must be running)
    eval_use_llm_judge: bool = True         # use Gemini/Groq as judge when a key is set

    # ---------- accounts (login) ----------
    google_client_id: str = ""            # OAuth client ID from Google Cloud Console (Web application)
    require_login: bool = True            # founders must sign in before asking
    allow_demo_login: bool = True         # demo accounts (asks name, occupation, organisation) next to Google and email
    rate_limit_questions_per_minute: int = 20
    rate_limit_auth_per_10min: int = 20   # sign-in / sign-up attempts per computer
    max_failed_logins: int = 5            # then the account is locked for 15 minutes
    max_question_chars: int = 1000
    max_upload_mb: int = 25
    history_turns: int = 6                # recent chat turns sent with a question (memory)
    summary_after_turns: int = 8          # older turns are folded into a running summary
    session_days: int = 14
    admin_emails: str = ""                # comma-separated; the first account created is also admin

    # ---- Module 1: email, verification, workspaces, plans, uploads (see docs/decisions.md)
    email_host: str = "smtp.gmail.com"
    email_port: int = 587
    email_host_user: str = ""             # a Gmail address; empty = emails go to data/outbox and the Start window
    email_host_password: str = ""         # a Gmail app password (not the normal password)
    email_from_name: str = "StartupGauge"
    email_verification: str = "mandatory"  # mandatory | optional (email accounts must click the link before signing in)
    verify_link_days: int = 3
    reset_link_minutes: int = 60
    invite_days: int = 7
    invites_per_day: int = 20             # per workspace
    password_min_length: int = 10         # new passwords; older accounts keep signing in with their password
    remember_me_off_hours: int = 12       # session length when "Remember me" is not ticked
    private_media_dir: str = str(ROOT / "private_media")
    cost_pkr_per_1k_tokens: float = 0.0   # display only; free tiers cost nothing

    # ---------- server ----------
    host: str = "127.0.0.1"
    public_host: str = "localhost"        # the address opened in the browser; Google sign-in needs "localhost"
    port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    def __post_init__(self) -> None:
        for f in fields(self):
            env = os.getenv(f.name.upper())
            if env is None:
                continue
            cur = getattr(self, f.name)
            if isinstance(cur, bool):
                val = env.lower() in ("1", "true", "yes", "on")
            elif isinstance(cur, int):
                val = int(env)
            elif isinstance(cur, float):
                val = float(env)
            else:
                val = env
            setattr(self, f.name, val)
        Path(self.data_dir).mkdir(parents=True, exist_ok=True)

    def scaling_params(self) -> dict:
        names = ["chunk_words", "chunk_overlap_words", "top_k_dense", "top_k_bm25", "rrf_k",
                 "top_k_rerank", "top_k_final", "max_chunks_per_doc", "bm25_k1", "bm25_b",
                 "router_max_agents", "router_margin", "route_bonus", "escalate_below_logit", "parent_passages", "parent_chars", "max_subquestions",
                 "cache_expiry_days", "abstain_rerank_logit", "support_threshold",
                 "cache_similarity", "hnsw_m", "hnsw_ef_construction", "hnsw_ef_search"]
        return {n: getattr(self, n) for n in names}


settings = Settings()
