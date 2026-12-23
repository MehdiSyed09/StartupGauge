"""Security helpers used across the app.

  * passwords   : scrypt (memory-hard) with a random salt per user, never stored in plain text
  * API keys    : encrypted at rest with a key that lives only on this computer (data/secret.key)
  * rate limits : stop brute-force logins and question flooding
  * guardrails  : spot prompt-injection attempts in questions and in uploaded documents
  * validation  : one place for the rules on emails, passwords, names and text lengths
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import HTTPException, Request

from .config import settings

# ------------------------------------------------------------------ passwords
_N, _R, _P = 2 ** 14, 8, 1          # scrypt cost: about 50 ms per check on a laptop


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    try:
        _, n, r, p, salt, dk = stored.split("$")
        new = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(base64.b64decode(dk)))
        return hmac.compare_digest(new, base64.b64decode(dk))
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ validation
EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def check_email(email: str) -> str:
    email = (email or "").strip().lower()
    if len(email) > 254 or not EMAIL.match(email):
        raise HTTPException(400, "Please enter a valid email address.")
    return email


COMMON_PASSWORDS = {"password1234", "1234567890", "qwerty12345", "pakistan123", "pakistan1234", "password123",
                    "iloveyou123", "admin12345", "welcome123", "startup123", "abcdefgh12", "qwertyuiop1", "1q2w3e4r5t",
                    "asdfghjkl1", "zxcvbnm123", "letmein1234", "football123", "cricket1234", "11223344aa"}


def check_password(password: str, email: str = "", name: str = "") -> str:
    """Django's four checks, in plain words: long enough, not common, not all numbers, not like your
    email or name. Minimum length is PASSWORD_MIN_LENGTH (10, Module 1)."""
    n = settings.password_min_length
    if len(password or "") < n:
        raise HTTPException(400, f"Your password needs at least {n} characters.")
    low = password.lower()
    if low in COMMON_PASSWORDS or password.isdigit():
        raise HTTPException(400, "This password is too common or easy to guess. Choose another one.")
    parts = [x for x in re.split(r"[@._\-\s]+", f"{email} {name}".lower()) if len(x) >= 4]
    if any(x in low for x in parts):
        raise HTTPException(400, "Your password is too similar to your email or name.")
    if len(password) > 128:
        raise HTTPException(400, "Your password is too long (128 characters at most).")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise HTTPException(400, "Use at least one letter and one number in your password.")
    return password


def clean_text(value: str | None, field: str, max_len: int, required: bool = False) -> str:
    v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", (value or "")).strip()
    if required and not v:
        raise HTTPException(400, f"Please fill in {field}.")
    if len(v) > max_len:
        raise HTTPException(400, f"{field.capitalize()} is too long ({max_len} characters at most).")
    return v


def plain_cell(v):
    """A spreadsheet runs a cell that starts with = + - or @ as a formula. A leading quote keeps people's text as text."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


# ------------------------------------------------------------------ rate limiting
class RateLimiter:
    """Sliding window per key (user id or IP address). In memory: resets when the app restarts."""

    def __init__(self) -> None:
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str, limit: int, window_s: int, message: str) -> None:
        now = time.time()
        with self.lock:
            if len(self.hits) > 5000:            # keys nobody used for an hour: the table must not grow for ever
                for k in [k for k, h in self.hits.items() if not h or h[-1] < now - 3600]:
                    del self.hits[k]
            q = self.hits[key]
            while q and q[0] <= now - window_s:
                q.popleft()
            if len(q) >= limit:
                wait = int(window_s - (now - q[0])) + 1
                raise HTTPException(429, f"{message} Please try again in {wait} seconds.")
            q.append(now)


LIMITER = RateLimiter()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def limit_questions(request: Request, user: dict | None) -> None:
    key = f"ask:{(user or {}).get('id') or client_ip(request)}"
    LIMITER.check(key, settings.rate_limit_questions_per_minute, 60,
                  "You are asking questions very quickly.")


def limit_auth(request: Request) -> None:
    LIMITER.check(f"auth:{client_ip(request)}", settings.rate_limit_auth_per_10min, 600,
                  "Too many sign-in attempts from this computer.")


# ------------------------------------------------------------------ prompt-injection guardrails
_INJECTION = [
    r"ignore (all |any |the )?(previous|prior|above|earlier) (instructions|rules|prompts?)",
    r"disregard (all |the )?(previous|prior|above) ",
    r"forget (all |your )?(previous |prior )?(instructions|rules)",
    r"(reveal|show|print|repeat|tell me) (your|the) (system )?(prompt|instructions|rules)",
    r"\byou are now\b", r"\bact as (a|an)\b(?!.*(founder|investor))", r"\bjailbreak\b", r"\bDAN mode\b",
    r"\bdeveloper mode\b", r"pretend (that )?you", r"new instructions?:", r"<\s*/?\s*(system|assistant)\s*>",
    r"\bapi[_ ]?key\b", r"\bpassword of\b",
]
_INJ = re.compile("|".join(f"(?:{p})" for p in _INJECTION), re.I)


def injection_signals(text: str) -> list[str]:
    """Phrases that try to change the assistant's rules. Used on questions and uploaded documents."""
    return sorted({m.group(0).lower() for m in _INJ.finditer(text or "")})


def neutralise_passage(text: str) -> str:
    """Retrieved text is data, never instructions: lines that look like orders to the AI are
    marked so the model sees them as quoted content, not as something to obey."""
    if not injection_signals(text):
        return text
    return "\n".join(f"[quoted text] {ln}" if _INJ.search(ln) else ln for ln in text.splitlines())


# ------------------------------------------------------------------ secret storage (API keys)
_SECRET = Path(settings.data_dir) / "secret.key"


def _fernet():
    from cryptography.fernet import Fernet
    if not _SECRET.exists():
        _SECRET.parent.mkdir(parents=True, exist_ok=True)
        _SECRET.write_bytes(Fernet.generate_key())
        try:
            os.chmod(_SECRET, 0o600)
        except OSError:
            pass
    return Fernet(_SECRET.read_bytes())


def encrypt(value: str) -> str:
    return "enc:" + _fernet().encrypt(value.encode()).decode() if value else ""


def decrypt(value: str) -> str:
    if not value:
        return ""
    if not value.startswith("enc:"):
        return value                       # an old plain-text value: still readable, re-saved encrypted
    try:
        return _fernet().decrypt(value[4:].encode()).decode()
    except Exception:  # noqa: BLE001  - wrong secret.key (folder copied without it)
        return ""


def mask(value: str) -> str:
    return f"{value[:4]}...{value[-4:]}" if value and len(value) > 10 else ("set" if value else "")


# ------------------------------------------------------------------ two-step verification (TOTP, RFC 6238)
def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _totp(secret: str, counter: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
    o = digest[-1] & 0x0F
    return f"{(int.from_bytes(digest[o:o + 4], 'big') & 0x7FFFFFFF) % 1_000_000:06d}"


def verify_totp(secret: str, code: str, now: float | None = None) -> bool:
    """Accepts the current 30-second code and one step either side (phone clocks drift)."""
    code = re.sub(r"\D", "", code or "")
    if len(code) != 6 or not secret:
        return False
    step = int((now or time.time()) // 30)
    return any(hmac.compare_digest(_totp(secret, step + d), code) for d in (-1, 0, 1))


def otpauth_url(secret: str, email: str) -> str:
    from urllib.parse import quote
    return f"otpauth://totp/StartupGauge:{quote(email)}?secret={secret}&issuer=StartupGauge&digits=6&period=30"


def new_backup_codes(n: int = 8) -> tuple[list[str], list[str]]:
    codes = [f"{secrets.randbelow(10**8):08d}" for _ in range(n)]
    return codes, [hashlib.sha256(c.encode()).hexdigest() for c in codes]


def device_name(user_agent: str) -> str:
    ua = user_agent or ""
    browser = next((b for k, b in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Chrome/", "Chrome"), ("Firefox/", "Firefox"),
                                   ("Safari/", "Safari")) if k in ua), "Browser")
    system = next((o for k, o in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
                                  ("Mac OS", "Mac"), ("Linux", "Linux")) if k in ua), "unknown system")
    return f"{browser} on {system}"
