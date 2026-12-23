// Shapes of the data returned by the FastAPI backend.

export interface Source {
  n: number;
  used: boolean;
  doc_id: string;
  title: string;
  domain: string;
  section: string;
  page_start: number;
  page_end: number;
  text: string;
  rerank: number;
  dense_rank: number | null;
  bm25_rank: number | null;
  file_id?: string;               // set for the organization's own files: a link to download it
  dense_sim: number;
  kind?: string;                  // law, policy, regulator, standard, report, guide, org
  kind_label?: string;
  year?: number;                  // reports and guides only: how old their facts are
  weight?: number | null;         // share of the evidence this cited source carries (relevance x authority)
  spans?: number[][];             // where in the text the answer comes from
  context_pages?: number[];       // the AI writer also read the text around the passage, on these pages
}

export interface SentenceCheck {
  sentence: string;
  citations: number[];
  supported: boolean;
  score: number | null;
  numbers_ok: boolean;
  unverified_numbers?: string[];
  meta?: boolean;
  llm_supported?: boolean;
  llm_note?: string;
  best_passage?: number | null;
}

export interface LLMEvent {
  provider: string;
  model?: string;
  status: string;
  error?: string;
  reason?: string;
  ms?: number;
  role?: string;
}

export interface AgentScore { intent: number; evidence: number; combined: number }

export interface AnswerResult {
  request_id: string;
  log_id?: number;
  question: string;
  language: string;
  answer: string;
  not_found: boolean;
  withheld?: number;              // sentences taken out because a number was not in the cited source
  confidence: number;
  confidence_label: string;
  degraded: boolean;
  provider: string;
  model: string | null;
  agents: { key: string; name: string }[];
  route?: "in_scope" | "greeting" | "out_of_scope" | "live_data" | "unsafe" | "blocked" | "library";
  suggestions?: string[];
  calculations?: { expression: string; result: string }[];     // worked out by the program, not by the AI model
  clarify?: { question: string; options: string[] } | null;    // one missing fact that would change the answer
  closest?: Pick<Source, "doc_id" | "title" | "section" | "page_start" | "page_end" | "file_id">[];   // not found: where to start reading
  broad?: boolean;                // too wide for one answer: the page offers deep research
  partial?: boolean;              // part of the question is not in the documents
  repaired?: boolean;             // sentences that failed the fact check were corrected
  related?: string[];             // what to ask next (only questions the documents are known to answer)
  steps?: string[];               // knowledge escalation: specialists, then reworded or keywords
  parts?: string[];               // a message with several questions was searched part by part
  research?: { plan: string[]; planned_by: "ai" | "rules"; gaps: string[];
    sections: { question: string; confidence: number; label: string; agents: string[] }[] };
  why: {
    summary: string;
    routing: { agents: string[]; scores: Record<string, AgentScore>; reason: string; fallback?: string;
      query_route?: { route: string; label: string; scores: Record<string, number>; kb_similarity: number; lead: number; reason: string } };
    drafts: { agent: string; provider: string; not_found: boolean }[];
    verification: {
      method?: string;
      sentences?: SentenceCheck[];
      support_ratio?: number;
      citation_coverage?: number;
      numbers_ok?: boolean;
    };
    judge: string | null;
    llm_events: LLMEvent[];
  };
  sources: Source[];
  timings: Record<string, number>;
  test_set_match: { gold_id: string; gold_question: string; key_fact_score: number } | null;
  cached: { from_id: number; similarity: number } | null;
  conversation_id?: string;
  personalised?: boolean;
}

export interface StageEvent { type: "stage"; stage: string; detail: string; ms: number }

export interface Agent {
  key: string; name: string; covers: string; examples: string[]; passages: number; documents: number;
}

export interface DocumentRow {
  doc_id: string; title: string; domain: string; url: string | null;
  pages: number; n_chunks: number; added_at: string; version?: number; status?: string; flags?: string | null;
}

export interface ProviderHealth {
  provider: string; configured: boolean; models: string[]; status: string;
  consecutive_failures: number; last_error: string; last_ok: number;
}

export interface Health {
  status: string;
  index: { documents: number; chunks: number; by_domain: Record<string, number>; version: string; vector_store: string;
    vector_index?: string; separate_agent_indexes?: number };
  providers: ProviderHealth[];
  next_weekly_eval: string | null;
  eval_running: { active: boolean; progress: number; total: number; started: string | null };
}

export interface EvalRunSummary {
  id: number; created_at: string; trigger: string; n_questions: number; judge: string;
  metrics: {
    retriever: Record<string, number | null>;
    generator?: Record<string, number | null | Record<string, number>>;
    dataset: Record<string, number>;
  };
}

export interface GoldItem {
  id: string; question: string; domain?: string; answerable?: boolean; gold_docs?: string[];
  gold_pages?: number[]; key_facts?: (string | string[])[]; reference?: string; source?: string;
}

export interface Candidate {
  id: number; created_at: string; source: string; question: string; answer: string;
  doc_ids: string[]; key_facts: (string | string[])[]; status: string; query_log_id: number | null;
}

export interface UserSettings { language: "auto" | "en" | "ur"; answer_length: "short" | "normal" | "detailed"; email_updates: boolean }

export interface User {
  id: string; email: string; name: string; picture?: string | null; provider: "email" | "google" | "demo";
  role: "admin" | "founder"; occupation?: string | null; organisation?: string | null; city?: string | null;
  settings: UserSettings; created_at: string; onboarded?: boolean; two_step?: boolean;
  email_verified?: boolean; language?: "en" | "ur"; verify_needed?: boolean;
  workspace?: WorkspaceInfo | null; workspaces?: WorkspaceInfo[];
}

// Module 1
export interface WorkspaceInfo { id: string; name: string; plan: string; role: "admin" | "member" | "super"; created_at?: string; is_active?: boolean;
  members_can_upload?: boolean }
export interface Plan { key: string; name: string; price_pkr: number; max_members: number; max_questions_per_month: number;
  max_uploads: number; max_upload_mb: number; note: string }
export interface Usage { plan: Plan; questions_used: number; members: number; open_invites: number; uploads: number; resets_on: string }
export interface StepQuestion extends OnboardingQuestion { show_if?: Record<string, string> }
export interface Step { n: number; key: string; title: string; optional?: boolean; fields: string[]; questions: StepQuestion[] }
export interface ProfileCard { step: number; key: string; title: string; rows: { field: string; question: string; answer: string; parts?: string[] | null }[] }
export interface StepState { answers: Answers; investors: Record<string, unknown> | null; completed_steps: number[];
  next_step: number | null; finished: boolean; completeness: number; cards: ProfileCard[]; updated_at: string | null }

export interface OnboardingQuestion {
  id: string; type: "text" | "textarea" | "single" | "multi" | "stage" | "location" | "number" | "date"; title: string; help: string;
  required: boolean; max?: number; max_choices?: number; options?: Record<string, string>;
  funding_options?: Record<string, string>; raise_options?: Record<string, string>;
}

export type Answers = Record<string, string | string[] | null | undefined>;

export interface Derived {
  segment: string; summary: string; agents: string[]; agent_names: string[]; rules: string[];
  documents: { doc_id: string; title: string }[]; profile_hash: string;
}

export interface ProfileResponse {
  completed: boolean; answers: Answers; derived: Derived | null;
  recommended: { question: string; why: string }[];
}

export interface ChecklistItem {
  id: string; title: string; why: string; kind: "Required" | "Check" | "Opportunity"; agent: string; agent_name: string;
  question: string | null; found: boolean; note?: string | null;
  source: { doc_id: string; title: string; section: string; page_start: number; page_end: number; quote: string; score: number } | null;
}

export interface ConversationRow { id: string; title: string; updated_at: string }
