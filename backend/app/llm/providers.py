"""LLM providers with automatic fallback: Gemini -> Groq -> Ollama (local) -> offline extractive answer.

Why the old chatbot failed: one Gemini call with a 60 s timeout on slow Wi-Fi ("ReadTimeout").
What this module does instead:
  * short connect timeout (fail fast when there is no internet), bounded read timeout
  * one retry with back-off for temporary errors (429 rate limit, 5xx, dropped connection)
  * model fallback inside a provider (404 / model retired -> next model name)
  * provider fallback (Gemini down -> Groq)
  * circuit breaker: a provider that failed 3 times in a row is skipped for 60 s,
    so users do not wait for timeouts again and again
  * every attempt is recorded in `events` and shown in the answer's "Why" panel

This file has four clearly separated sections:
  1. SHARED  - errors, circuit breaker, result object, time-outs (used by online and offline)
  2. ONLINE  - Gemini and Groq (cloud AI: needs internet and an API key) + API key storage
  3. OFFLINE - Ollama (local model on the laptop: no internet, no key); the last fallback, the
               extractive answer built from the passages, is in app/agents/extractive.py
  4. CHAIN   - tries ONLINE first, then OFFLINE, automatically (same app, same Start file)
"""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from ..config import settings

# ================================================================================================
# 1. SHARED
# Used by both online and offline providers.
# ================================================================================================

class ProviderError(Exception):
    def __init__(self, msg: str, retryable: bool = True, next_model: bool = False):
        super().__init__(msg)
        self.retryable, self.next_model = retryable, next_model


@dataclass
class Breaker:
    failures: int = 0
    open_until: float = 0.0
    last_error: str = ""
    last_ok: float = 0.0

    def available(self) -> bool:
        return time.time() >= self.open_until

    def ok(self):
        self.failures, self.open_until, self.last_ok = 0, 0.0, time.time()
        self.last_error = ""          # a success clears the old error from the System page

    def trip(self, err: str):
        """Skip the provider straight away (after a timeout): later questions go to the next one
        without waiting again."""
        self.last_error = err[:300]
        self.open_until = time.time() + settings.circuit_breaker_timeout_cooldown

    def fail(self, err: str):
        self.failures += 1
        self.last_error = err[:300]
        if self.failures >= settings.circuit_breaker_failures:
            self.open_until = time.time() + settings.circuit_breaker_cooldown


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    events: list = field(default_factory=list)
    latency_ms: int = 0


def _timeout() -> httpx.Timeout:
    return httpx.Timeout(settings.llm_read_timeout, connect=settings.llm_connect_timeout)


def _classify(r: httpx.Response) -> ProviderError:
    try:
        msg = r.json().get("error", {})
        msg = msg.get("message", str(msg)) if isinstance(msg, dict) else str(msg)
    except Exception:
        msg = r.text[:200]
    code = r.status_code
    if code == 404:
        return ProviderError(f"404 model not found: {msg}", retryable=False, next_model=True)
    if code in (400, 401, 403):
        return ProviderError(f"{code} {msg}", retryable=False)          # bad key / bad request
    if code == 429:
        return ProviderError(f"429 rate limit: {msg}", retryable=True, next_model=True)
    return ProviderError(f"{code} {msg}", retryable=True)


# ================================================================================================
# 2. ONLINE AI
# Gemini and Groq: cloud models, need internet and an API key.
# ================================================================================================

KEYS_FILE = Path(settings.data_dir) / "keys.json"


def load_keys() -> dict:
    """Keys come from .env or from data/keys.json, where they are stored ENCRYPTED
    (see security.py). A copy of the folder without data/secret.key cannot read them."""
    from ..security import decrypt
    keys = {"gemini": settings.gemini_api_key, "groq": settings.groq_api_key}
    if KEYS_FILE.exists():
        try:
            saved = json.loads(KEYS_FILE.read_text())
            keys.update({k: decrypt(v) for k, v in saved.items() if v and decrypt(v)})
        except Exception:
            pass
    return keys


def save_keys(gemini: str | None, groq: str | None) -> None:
    from ..security import encrypt
    cur = {}
    if KEYS_FILE.exists():
        try:
            cur = json.loads(KEYS_FILE.read_text())
        except Exception:
            cur = {}
    if gemini is not None:
        cur["gemini"] = encrypt(gemini.strip())
    if groq is not None:
        cur["groq"] = encrypt(groq.strip())
    KEYS_FILE.write_text(json.dumps(cur))


class Gemini:
    name = "gemini"

    def __init__(self):
        self.breaker = Breaker()

    def models(self):
        return [m.strip() for m in settings.gemini_models.split(",") if m.strip()]

    async def call(self, client, model, system, user, json_mode):
        key = load_keys()["gemini"]
        body = {"system_instruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {"temperature": settings.temperature, "maxOutputTokens": 1500}}
        if "flash" in model and "lite" not in model:
            # Gemini 2.5 Flash "thinks" before answering by default, which can take longer than the read
            # timeout on slow internet. Our answers come from the passages, so thinking is switched off.
            body["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        r = await client.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              headers={"x-goog-api-key": key}, json=body)
        if r.status_code != 200:
            raise _classify(r)
        data = r.json()
        try:
            return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"]).strip()
        except (KeyError, IndexError):
            reason = data.get("promptFeedback", {}).get("blockReason") or data.get("candidates", [{}])[0].get("finishReason")
            raise ProviderError(f"empty response ({reason})", retryable=False, next_model=True)


class Groq:
    name = "groq"

    def __init__(self):
        self.breaker = Breaker()

    def models(self):
        return [m.strip() for m in settings.groq_models.split(",") if m.strip()]

    async def call(self, client, model, system, user, json_mode):
        key = load_keys()["groq"]
        body = {"model": model, "temperature": settings.temperature, "max_tokens": 1500,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        r = await client.post("https://api.groq.com/openai/v1/chat/completions",
                              headers={"Authorization": f"Bearer {key}"}, json=body)
        if r.status_code != 200:
            raise _classify(r)
        return (r.json()["choices"][0]["message"]["content"] or "").strip()


# ================================================================================================
# 3. OFFLINE AI
# Ollama: local model on this laptop, no internet and no key. Skipped instantly if not running.
# ================================================================================================

class Ollama:
    """Local model on the laptop (https://ollama.com). No internet and no key needed.
    Used only when Ollama is installed and running; otherwise it is skipped instantly."""
    name = "ollama"

    def __init__(self):
        self.breaker = Breaker()
        self._seen, self._up = 0.0, False

    def models(self):
        return [m.strip() for m in settings.ollama_models.split(",") if m.strip()]

    def available_locally(self) -> bool:
        if not settings.ollama_enabled:
            return False
        if time.time() - self._seen > 30:              # check at most every 30 s
            try:
                self._up = httpx.get(f"{settings.ollama_url}/api/tags", timeout=0.6).status_code == 200
            except Exception:
                self._up = False
            self._seen = time.time()
        return self._up

    async def call(self, client, model, system, user, json_mode):
        body = {"model": model, "stream": False, "options": {"temperature": settings.temperature},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if json_mode:
            body["format"] = "json"
        r = await client.post(f"{settings.ollama_url}/api/chat", json=body,
                              timeout=httpx.Timeout(settings.ollama_timeout, connect=2.0))
        if r.status_code != 200:
            raise _classify(r)
        return (r.json().get("message", {}).get("content") or "").strip()


# ================================================================================================
# 4. CHAIN
# Tries the ONLINE providers first, then OFFLINE; if none answers, the orchestrator uses the extractive answer.
# ================================================================================================

class AllProvidersFailed(Exception):
    def __init__(self, events):
        super().__init__("All LLM providers failed")
        self.events = events


class LLMChain:
    def __init__(self):
        self.providers = [Gemini(), Groq(), Ollama()]

    def _ready(self, p, keys) -> bool:
        return p.available_locally() if p.name == "ollama" else bool(keys.get(p.name))

    def configured(self) -> list[str]:
        keys = load_keys()
        return [p.name for p in self.providers if self._ready(p, keys)]

    async def generate(self, system: str, user: str, json_mode: bool = True,
                       prefer: str | None = None, avoid: str | None = None) -> LLMResult:
        """Try providers in order. `prefer`/`avoid` let the verifier use a *different* model
        from the one that wrote the answer (cross-model check and balance)."""
        keys = load_keys()
        order = sorted(self.providers, key=lambda p: (p.name == avoid, p.name != prefer))
        events, t0 = [], time.time()
        async with httpx.AsyncClient(timeout=_timeout()) as client:
            for p in order:
                if not self._ready(p, keys):
                    events.append({"provider": p.name, "status": "skipped",
                                   "reason": "not running on this laptop" if p.name == "ollama" else "no API key"})
                    continue
                if not p.breaker.available():
                    events.append({"provider": p.name, "status": "skipped",
                                   "reason": f"circuit open after repeated failures: {p.breaker.last_error}"})
                    continue
                for model in p.models():
                    attempt = 0
                    while True:
                        ts = time.time()
                        try:
                            text = await p.call(client, model, system, user, json_mode)
                            p.breaker.ok()
                            events.append({"provider": p.name, "model": model, "status": "ok",
                                           "ms": int((time.time() - ts) * 1000)})
                            return LLMResult(text, p.name, model, events, int((time.time() - t0) * 1000))
                        except ProviderError as e:
                            events.append({"provider": p.name, "model": model, "status": "error", "error": str(e)[:200],
                                           "ms": int((time.time() - ts) * 1000)})
                            if e.next_model:
                                break                      # same provider, next model
                            if e.retryable and attempt < settings.llm_retries:
                                attempt += 1
                                await asyncio.sleep(1.5 * attempt)
                                continue
                            p.breaker.fail(str(e))
                            break
                        except (httpx.TimeoutException, httpx.TransportError) as e:
                            kind = type(e).__name__
                            events.append({"provider": p.name, "model": model, "status": "error",
                                           "error": f"network: {kind}", "ms": int((time.time() - ts) * 1000)})
                            # a timeout already cost the full wait: never wait again, move to the next provider
                            if attempt < settings.llm_retries and not isinstance(e, (httpx.ConnectError, httpx.TimeoutException)):
                                attempt += 1
                                await asyncio.sleep(1.5 * attempt)
                                continue
                            p.breaker.fail(f"network: {kind}")
                            if isinstance(e, httpx.TimeoutException):
                                p.breaker.trip(f"network: {kind}")   # skip this slow provider for a few minutes
                            break
                    if not p.breaker.available():
                        break
                    # a network error usually means the provider is unreachable: don't try its other models
                    if events and str(events[-1].get("error", "")).startswith("network"):
                        break
        raise AllProvidersFailed(events)

    def health(self) -> list[dict]:
        keys = load_keys()
        out = []
        for p in self.providers:
            b = p.breaker
            ready = self._ready(p, keys)
            missing = "not running" if p.name == "ollama" else "no key"
            out.append({"provider": p.name, "configured": ready, "models": p.models(),
                        "status": missing if not ready else ("cooling down" if not b.available() else "ready"),
                        "consecutive_failures": b.failures, "last_error": b.last_error,
                        "last_ok": b.last_ok})
        out.append({"provider": "offline", "configured": True, "models": ["extractive (local reranker)"],
                    "status": "ready", "consecutive_failures": 0, "last_error": "", "last_ok": 0})
        return out


CHAIN = LLMChain()


def parse_json(text: str) -> dict:
    """LLMs sometimes wrap JSON in ```json fences or add text around it."""
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`")
        t = t[4:] if t.lower().startswith("json") else t
    s, e = t.find("{"), t.rfind("}")
    if s >= 0 and e > s:
        t = t[s:e + 1]
    return json.loads(t)
