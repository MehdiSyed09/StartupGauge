import type { AnswerResult, StageEvent } from "./types";

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, {
    ...init,
    headers: init?.body instanceof FormData ? init?.headers : { "Content-Type": "application/json", ...init?.headers },
  });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    let detail: unknown = null;
    try {
      const j = await r.json();
      detail = j.detail;
      msg = j.detail ? (typeof j.detail === "string" ? j.detail
        : (j.detail as { message?: string }).message ?? JSON.stringify(j.detail)) : msg;
    } catch { /* not JSON */ }
    const e = new Error(msg) as Error & { status?: number; detail?: unknown };
    e.status = r.status; e.detail = detail;          // field errors of the onboarding form (Module 1)
    throw e;
  }
  return r.json() as Promise<T>;
}

export const api = {
  get: <T,>(p: string) => http<T>(p),
  post: <T,>(p: string, body?: unknown) =>
    http<T>(p, { method: "POST", body: body instanceof FormData ? body : JSON.stringify(body ?? {}) }),
  put: <T,>(p: string, body?: unknown) => http<T>(p, { method: "PUT", body: JSON.stringify(body ?? {}) }),
  del: <T,>(p: string, body?: unknown) => http<T>(p, { method: "DELETE", body: JSON.stringify(body ?? {}) }),
};

export function newRequestId(): string {
  return (crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`).replace(/-/g, "");
}

/**
 * Ask a question with live progress (Server-Sent Events).
 * Robustness: if the stream breaks half-way (Wi-Fi drop, laptop sleep), the server keeps working;
 * we then poll GET /api/ask/{request_id} until the finished answer is available, instead of asking again.
 */
export async function askStream(
  body: Record<string, unknown>,
  onStage: (e: StageEvent) => void,
  signal?: AbortSignal,
  onConversation?: (id: string) => void,
): Promise<AnswerResult> {
  const request_id = (body.request_id as string) || newRequestId();
  const payload = { ...body, request_id };
  try {
    const res = await fetch("/api/ask/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal,
    });
    if (res.status >= 400 && res.status < 500) {            // refused (limit reached, not allowed): waiting would not help
      const d = await res.json().catch(() => null);
      throw Object.assign(new Error(typeof d?.detail === "string" ? d.detail : `${res.status} ${res.statusText}`), { final: true });
    }
    if (!res.ok || !res.body) throw new Error(`${res.status} ${res.statusText}`);
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i: number;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const line = buf.slice(0, i).trim();
        buf = buf.slice(i + 2);
        if (!line.startsWith("data:")) continue;
        const msg = JSON.parse(line.slice(5));
        if (msg.type === "stage") onStage(msg);
        else if (msg.type === "conversation") onConversation?.(msg.conversation_id);
        else if (msg.type === "result") return msg.result as AnswerResult;
        else if (msg.type === "error") throw Object.assign(new Error(msg.error), { final: true });
      }
    }
    throw new Error("stream ended early");
  } catch (err) {
    if (signal?.aborted || (err as { final?: boolean }).final) throw err;
    // reconnect path: the answer may still be finishing on the server
    onStage({ type: "stage", stage: "reconnect", detail: "The connection dropped. Fetching the finished answer from the server.", ms: 0 });
    for (let attempt = 0; attempt < 45; attempt++) {
      await new Promise((r) => setTimeout(r, 2000));
      if (signal?.aborted) throw err;
      try {
        return await api.get<AnswerResult>(`/api/ask/${request_id}`);
      } catch { /* not ready yet */ }
    }
    throw err;
  }
}
