"""Accounts: sign up, sign in, Google, demo accounts, sessions and account options.

Three ways in
  1. Email + password   sign up with name, email, occupation and a password (scrypt-hashed).
  2. Google             "Sign in with Google" (Google Identity Services). The ID token Google gives
                        the browser is verified here: signature, audience (our client ID), issuer,
                        expiry and a verified email. Needs GOOGLE_CLIENT_ID (see docs/GOOGLE_SIGN_IN.md).
  3. Demo account       for trying StartupGauge without an email. It still asks for a name,
                        occupation and organisation, so the profile and answers make sense.

Sessions: an HttpOnly cookie with a random token; only its SHA-256 hash is stored, so a copied
database cannot be used to sign in. Five wrong passwords lock the account for 15 minutes, and
sign-in attempts are rate-limited per computer.

Account options: edit details, change password, answer preferences (language, answer length),
sign out of all devices, download my data, clear my question history, delete my account.

Module 1 additions (docs/decisions.md): email accounts confirm their email before the first sign-in
(link valid 3 days, "Resend email"), "Forgot password?" sends a reset link valid 1 hour and usable once,
"Remember me", page language (English or Urdu), deactivated accounts, sign-up through an invite link,
and usage events for sign-ups and sign-ins.

Files: sessions (cookie, who is signed in), signin, recovery (confirm email, reset password), twofactor, account, admin.
"""
from fastapi import APIRouter

from . import account, admin, recovery, signin, twofactor
from .sessions import current_user, require_admin, require_user

router = APIRouter()
for part in (signin, recovery, account, twofactor, admin):
    router.include_router(part.router)

__all__ = ["current_user", "require_admin", "require_user", "router"]
