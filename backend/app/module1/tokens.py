"""Signed, expiring links for email verification and password reset (no extra table needed).

A token is  base64(purpose|user_id|expiry|check) + "." + HMAC-SHA256 signature, signed with a key that
lives only on this computer (derived from data/secret.key). The "check" part ties a token to the
account's current state: a reset token stops working once the password has changed (so it works only
once), and a verify token stops working if the email address changes.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac

from .. import security as sec


def _key() -> bytes:
    sec._fernet()                                   # creates data/secret.key on a fresh install
    return hashlib.sha256(b"startupgauge-links|" + sec._SECRET.read_bytes()).digest()


def _check(value: str) -> str:
    return hashlib.sha256((value or "").encode()).hexdigest()[:16]


def make(purpose: str, user_id: str, minutes: int, state: str) -> str:
    exp = int((dt.datetime.now() + dt.timedelta(minutes=minutes)).timestamp())
    payload = f"{purpose}|{user_id}|{exp}|{_check(state)}".encode()
    sig = hmac.new(_key(), payload, hashlib.sha256).hexdigest()[:32]
    return base64.urlsafe_b64encode(payload).decode().rstrip("=") + "." + sig


def read(token: str, purpose: str) -> tuple[str | None, str]:
    """Returns (user_id, "") when valid, or (user_id or None, reason) with reason expired | invalid."""
    try:
        body, sig = (token or "").split(".", 1)
        payload = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        good = hmac.new(_key(), payload, hashlib.sha256).hexdigest()[:32]
        if not hmac.compare_digest(good, sig):
            return None, "invalid"
        p, uid, exp, check = payload.decode().split("|")
        if p != purpose:
            return None, "invalid"
        if int(exp) < dt.datetime.now().timestamp():
            return uid, "expired"
        return uid, "check:" + check
    except Exception:  # noqa: BLE001
        return None, "invalid"


def state_ok(reason: str, state: str) -> bool:
    return reason == "check:" + _check(state)
