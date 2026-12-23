"""Module 1 tests (the guide's test table, step 13) through the real API.

    1. Start StartupGauge with a higher sign-in limit for testing (Test.bat does this for you):
         set RATE_LIMIT_AUTH_PER_10MIN=1000   then   python run.py --no-browser
    2. python -m scripts.module1_test

It works on this computer only: it reads the test emails from data/outbox/ and changes a few rows directly
in the database (to make a link expire, to fill a month of questions quickly, and to make one throw-away
account the super admin). Every test account it creates is deleted at the end. Results are also written to
docs/module1_test_results.md (the report's pass or fail table).
"""
from __future__ import annotations

import datetime as dt
import os
import re
import secrets
import sqlite3
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.module1 import emailer, tokens  # noqa: E402
URL = os.environ.get("SG_URL", "http://localhost:8000")

DB = Path(os.environ.get("DATA_DIR") or ROOT / "data") / "startupgauge.db"
RESULTS: list[tuple[str, str, bool, str]] = []
AREA = [""]
PW = "Gauge-test-2026"


def area(name: str) -> None:
    AREA[0] = name
    print(f"\n{name}")


def check(name: str, cond: bool, detail: str = "") -> None:
    RESULTS.append((AREA[0], name, bool(cond), detail))
    print(f"  {'PASS' if cond else 'FAIL'} {name}" + (f"  ({str(detail)[:140]})" if detail and not cond else ""))


def sql(q: str, args: tuple = ()) -> list:
    con = sqlite3.connect(DB, timeout=30)
    try:
        rows = con.execute(q, args).fetchall()
        con.commit()
        return rows
    finally:
        con.close()


def wait_link(email: str, page: str, after: float = 0) -> str | None:
    """The newest link of one kind sent to this address, waiting for an email written after `after`."""
    safe = re.sub(r"[^a-z0-9]+", "_", email.lower())[:60]
    for _ in range(60):
        mine = [f for f in emailer.OUTBOX.glob("*.txt") if f.stem.endswith(safe)] if emailer.OUTBOX.exists() else []
        # an email file that is still empty is being written right now: reading on would return the link before it
        newest = 0 if any(not f.stat().st_size for f in mine) else max((f.stat().st_mtime for f in mine), default=0)
        t = emailer.latest_link(email, page)
        if t and newest and newest >= after:
            return t
        time.sleep(0.25)
    return None


def client() -> httpx.Client:
    return httpx.Client(base_url=URL, timeout=300)


def new_account(tag: str, name: str, lang: str = "en") -> tuple[httpx.Client, str]:
    """Signs up, confirms the email from the outbox and signs in. Returns the signed-in client."""
    email = f"m1-{tag}-{name.lower()}@example.com"
    c = client()
    c.post("/api/auth/signup", json={"name": f"{name} Tester", "email": email, "password": PW,
                                     "occupation": "Founder or co-founder", "accept_terms": True, "language": lang})
    tok = wait_link(email, "verify")
    c.post("/api/auth/verify", json={"token": tok})
    c.post("/api/auth/signin", json={"email": email, "password": PW})
    return c, email


def main() -> int:
    tag = secrets.token_hex(3)
    made: list[tuple[httpx.Client, str]] = []

    # ------------------------------------------------------------ sign up and login
    area("Sign up and login")
    email = f"m1-{tag}-alpha@example.com"
    a = client()
    r = a.post("/api/auth/signup", json={"name": "Alpha Tester", "email": email, "password": "short1",
                                         "occupation": "Student", "accept_terms": True})
    check("password under 10 characters refused", r.status_code == 400 and "10" in r.text, r.text)
    r = a.post("/api/auth/signup", json={"name": "Alpha Tester", "email": email, "password": "alphatester1",
                                         "occupation": "Student", "accept_terms": True})
    check("password like the email or name refused", r.status_code == 400, r.text)
    r = a.post("/api/auth/signup", json={"name": "Alpha Tester", "email": email, "password": PW,
                                         "occupation": "Founder or co-founder", "accept_terms": True})
    check("sign up asks to check the inbox", r.status_code == 200 and r.json().get("verify_needed") is True, r.text)
    check("no session before the email is confirmed", a.get("/api/auth/me").status_code == 401)
    r = a.post("/api/auth/signin", json={"email": email, "password": PW})
    check("unverified user cannot log in", r.status_code == 403 and "confirm your email" in r.text, r.text)
    r = a.post("/api/auth/signin", json={"email": email, "password": "Wrong-pass-123"})
    check("wrong password gets one general message", r.status_code == 401 and "do not match" in r.text, r.text)
    t0 = time.time()
    check("resend email works", a.post("/api/auth/resend-verification", json={"email": email}).status_code == 200)
    tok = wait_link(email, "verify", t0)
    check("verification email arrived (outbox)", bool(tok))
    check("bad verification link refused", a.post("/api/auth/verify", json={"token": "x.y"}).status_code == 400)
    r = a.post("/api/auth/verify", json={"token": tok})
    check("verification link confirms the email", r.status_code == 200 and r.json()["verified"], r.text)
    r = a.post("/api/auth/signin", json={"email": email, "password": PW, "remember": False})
    check("verified user can log in", r.status_code == 200, r.text)
    cookie = r.headers.get("set-cookie", "")
    check("'Remember me' off gives a browser-session cookie", "Max-Age" not in cookie and "max-age" not in cookie, cookie[:80])
    made.append((a, email))
    me = a.get("/api/auth/me").json()
    check("first login has no workspace yet (create page next)", me.get("workspace") is None and me["workspaces"] == [], str(me)[:120])

    uid = me["id"]
    expired = tokens.make("reset", uid, -1, sql("select password_hash from users where id=?", (uid,))[0][0])
    r = client().post("/api/auth/reset", json={"token": expired, "password": "Another-pass-2026"})
    check("reset link expires", r.status_code == 400 and "expired" in r.text, r.text)
    t0 = time.time()
    check("forgot password answers the same for unknown emails",
          client().post("/api/auth/forgot", json={"email": f"nobody-{tag}@example.com"}).status_code == 200)
    client().post("/api/auth/forgot", json={"email": email})
    rt = wait_link(email, "reset", t0)
    new_pw = "Changed-pass-2026"
    r = client().post("/api/auth/reset", json={"token": rt, "password": new_pw})
    check("reset link sets a new password", r.status_code == 200, r.text)
    r = client().post("/api/auth/reset", json={"token": rt, "password": "Third-pass-2026"})
    check("reset link works only once", r.status_code == 400, r.text)
    check("old devices signed out after reset", a.get("/api/auth/me").status_code == 401)
    r = a.post("/api/auth/signin", json={"email": email, "password": new_pw})
    check("sign in with the new password", r.status_code == 200, r.text)
    global PW_A
    PW_A = new_pw

    # ------------------------------------------------------------ workspaces and isolation
    area("Workspaces and isolation")
    r = a.post("/api/workspaces", json={"name": "Alpha Labs", "plan": "free"})
    check("create workspace, creator is admin", r.status_code == 200 and r.json()["role"] == "admin", r.text)
    ws_a = r.json()["id"]
    b, email_b = new_account(tag, "Bravo")
    made.append((b, email_b))
    ws_b = b.post("/api/workspaces", json={"name": "Bravo Foods"}).json()["id"]
    up = a.post("/api/workspace/files", files={"file": ("plan.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF", "application/pdf")})
    check("member of A uploads a PDF", up.status_code == 200 and up.json()["status"] == "stored", up.text)
    fid = up.json().get("id", "")
    check("B gets Not found for A's file", b.get(f"/api/workspace/files/{fid}/download").status_code == 404)
    check("B cannot delete A's file", b.delete(f"/api/workspace/files/{fid}").status_code == 404)
    check("B cannot switch into A's workspace", b.post(f"/api/workspaces/{ws_a}/switch").status_code == 404)
    a.put("/api/workspace/plan", json={"plan": "team"})
    inv = a.post("/api/workspace/invites", json={"email": f"m1-{tag}-someone@example.com", "role": "member"}).json()
    check("B cannot revoke A's invite", b.delete(f"/api/workspace/invites/{inv['id']}").status_code == 404)
    check("B's member list shows only B", [m["name"] for m in b.get("/api/workspace/members").json()] == ["Bravo Tester"])
    step1 = {"startup_name": "Alpha Labs", "description": "We build accounting software for small shops in Lahore.",
             "sector": "saas", "stage": "building", "province": "punjab", "city": "Lahore", "team_size": "2_4"}
    a.put("/api/profile/step/1", json=step1)
    check("B does not see A's profile", b.get("/api/profile").json()["steps"]["answers"] == {})

    # ------------------------------------------------------------ invitations and roles
    area("Invitations")
    email_c = f"m1-{tag}-charlie@example.com"
    t0 = time.time()
    r = a.post("/api/workspace/invites", json={"email": email_c, "role": "member"})
    check("admin invites a teammate", r.status_code == 200, r.text)
    check("second open invite to the same email refused",
          a.post("/api/workspace/invites", json={"email": email_c, "role": "member"}).status_code == 409)
    itok = wait_link(email_c, "invite", t0)
    info = client().get(f"/api/invites/{itok}").json()
    check("invite page names the workspace", info.get("status") == "open" and info.get("workspace") == "Alpha Labs", str(info))
    wrong = b.post(f"/api/invites/{itok}/accept")
    check("wrong email refused", wrong.status_code == 403 and "another email" in wrong.text, wrong.text)
    c = client()
    r = c.post("/api/auth/signup", json={"name": "Charlie Tester", "email": email_c, "password": PW,
                                         "occupation": "Employee at a startup", "accept_terms": True, "invite_token": itok})
    check("sign up through the invite link lands in the workspace", r.status_code == 200 and not r.json().get("verify_needed"), r.text)
    made.append((c, email_c))
    me_c = c.get("/api/auth/me").json()
    check("joined as Member", (me_c.get("workspace") or {}).get("role") == "member", str(me_c.get("workspace")))
    check("same link refused a second time", client().get(f"/api/invites/{itok}").json()["status"] == "used")
    d, email_d = new_account(tag, "Delta")
    made.append((d, email_d))
    t0 = time.time()
    a.post("/api/workspace/invites", json={"email": email_d, "role": "member"})
    dtok = wait_link(email_d, "invite", t0)
    sql("update invitations set expires_at=? where workspace_id=? and email=?", ("2000-01-01T00:00:00", ws_a, email_d))
    r = d.post(f"/api/invites/{dtok}/accept")
    check("expired invite refused", r.status_code == 400 and "expired" in r.text, r.text)
    t0 = time.time()
    rid = a.post("/api/workspace/invites", json={"email": email_d, "role": "member"}).json()["id"]
    rtok = wait_link(email_d, "invite", t0)
    a.delete(f"/api/workspace/invites/{rid}")
    r = d.post(f"/api/invites/{rtok}/accept")
    check("revoked invite refused", r.status_code == 400 and "cancelled" in r.text, r.text)
    pend = a.get("/api/workspace/invites").json()
    check("pending list shows status of each invite", {"open", "used", "revoked", "expired"} <= {x["status"] for x in pend},
          str({x["status"] for x in pend}))

    area("Roles")
    check("Member gets Permission denied on the members page", c.get("/api/workspace/members").status_code == 403)
    check("Member cannot invite", c.post("/api/workspace/invites", json={"email": "x@example.com"}).status_code == 403)
    check("Member cannot change roles",
          c.put(f"/api/workspace/members/{me_c['id']}/role", json={"role": "admin"}).status_code == 403)
    check("Member cannot change the plan", c.put("/api/workspace/plan", json={"plan": "incubator"}).status_code == 403)
    check("Member cannot see workspace analytics", c.get("/api/analytics").status_code == 403)
    check("Member cannot delete the admin's file", c.delete(f"/api/workspace/files/{fid}").status_code == 403)
    own = c.post("/api/workspace/files", files={"file": ("own.txt", b"my notes", "text/plain")}).json().get("id")
    check("Member can delete own file", c.delete(f"/api/workspace/files/{own}").status_code == 200)
    check("Member can edit the shared profile", c.put("/api/profile/step/1", json={**step1, "city": "Lahore"}).status_code == 200)
    check("Member sees the same profile", c.get("/api/profile").json()["steps"]["answers"].get("startup_name") == "Alpha Labs")

    area("Last admin")
    r = a.post("/api/workspace/leave")
    check("last admin cannot leave", r.status_code == 400 and "last admin" in r.text, r.text)
    r = a.put(f"/api/workspace/members/{uid}/role", json={"role": "member"})
    check("last admin cannot be demoted", r.status_code == 400, r.text)
    r = a.request("DELETE", "/api/auth/account", json={"confirm": "DELETE", "password": PW_A})
    check("only admin of a shared workspace must hand over before deleting the account", r.status_code == 400, r.text)
    check("admin makes the member an admin", a.put(f"/api/workspace/members/{me_c['id']}/role", json={"role": "admin"}).status_code == 200)
    check("then the first admin can be demoted", a.put(f"/api/workspace/members/{uid}/role", json={"role": "member"}).status_code == 200)
    c.put(f"/api/workspace/members/{uid}/role", json={"role": "admin"})

    # ------------------------------------------------------------ plan limits
    area("Plan limits")
    e, email_e = new_account(tag, "Echo")
    made.append((e, email_e))
    ws_e = e.post("/api/workspaces", json={"name": "Echo Free"}).json()["id"]
    r = e.post("/api/workspace/invites", json={"email": f"m1-{tag}-friend@example.com"})
    check("Free plan blocks the 2nd member", r.status_code == 402 and "allows 1 member" in r.text, r.text)
    files = [e.post("/api/workspace/files", files={"file": (f"note{i}.txt", f"Note {i} for the team.".encode(), "text/plain")}).status_code
             for i in range(4)]
    check("Free plan blocks the 4th upload", files == [200, 200, 200, 402], str(files))
    big = e.post("/api/workspace/files", files={"file": ("big.txt", b"a" * (5 * 1024 * 1024 + 10), "text/plain")})
    check("file above the plan's size limit refused", big.status_code in (402, 413), str(big.status_code))
    now = dt.datetime.now().isoformat(timespec="seconds")
    con = sqlite3.connect(DB, timeout=30)
    con.executemany("insert into usage_event (workspace_id, event_type, created_at) values (?, 'question', ?)",
                    [(ws_e, now)] * 30)
    con.commit()
    con.close()
    ws_info = e.get("/api/workspace").json()["usage"]
    check("dashboard numbers: 30 of 30 questions, 1 of 1 member",
          ws_info["questions_used"] == 30 and ws_info["members"] == 1 and ws_info["plan"]["max_questions_per_month"] == 30, str(ws_info))
    r = e.post("/api/ask", json={"question": "Do I need to register with the SECP?", "mode": "offline"})
    check("Free plan blocks the 31st question", r.status_code == 402 and "all 30 questions" in r.text, r.text)
    a.post("/api/workspace/invites", json={"email": f"m1-{tag}-x1@example.com"})
    r = c.put("/api/workspace/plan", json={"plan": "free"})
    check("downgrade blocked when there are too many members", r.status_code == 400 and "Remove" in r.text, r.text)
    r = c.put("/api/workspace/plan", json={"plan": "incubator"})
    check("choosing a paid plan says no payment is taken", r.status_code == 200 and "no payment" in r.json().get("note", ""), r.text)

    # ------------------------------------------------------------ uploads
    area("Uploads")
    r = a.post("/api/workspace/files", files={"file": ("report.pdf", b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 200, "application/pdf")})
    check("renamed .exe refused", r.status_code == 400, r.text)
    r = a.post("/api/workspace/files", files={"file": ("photo.txt", b"\x89PNG\r\n\x1a\n" + b"\x00" * 100, "text/plain")})
    check("image renamed to .txt refused", r.status_code == 400, r.text)
    path = ROOT / "private_media" / sql("select stored_path from uploaded_file where id=?", (fid,))[0][0]
    check("file stored under private_media with a random name", path.is_file() and "plan" not in path.name)
    r = a.get(f"/api/workspace/files/{fid}/download")
    check("own workspace can download", r.status_code == 200 and r.content.startswith(b"%PDF"))
    mine = c.post("/api/workspace/files", files={"file": ("charlie.txt", b"Charlie's notes", "text/plain")}).json()["id"]
    check("admin can delete any member's file", a.delete(f"/api/workspace/files/{mine}").status_code == 200)
    r = a.delete(f"/api/workspace/files/{fid}")
    check("deleted file is gone from disk", r.status_code == 200 and not path.exists(), r.text)

    # ------------------------------------------------------------ content filter
    area("Content filter")
    r = e.post("/api/workspaces", json={"name": "Fuck Ventures"})
    check("English blocked word in a workspace name refused", r.status_code == 400 and "not allowed" in r.text, r.text)
    r = e.put("/api/workspace", json={"name": "حرامی کمپنی"})
    check("Urdu blocked word in a workspace name refused", r.status_code == 400 and "not allowed" in r.text, r.text)
    r = a.put("/api/profile/step/1", json={**step1, "startup_name": "Kameena Traders"})
    check("Roman Urdu blocked word in the startup name refused", r.status_code == 400, r.text)
    r = a.put("/api/profile/step/1", json={**step1, "description": "We sell bullshit apps to shops in Lahore city."})
    check("blocked word in profile free text refused", r.status_code == 400, r.text)
    r = c.post("/api/ask", json={"question": "you are a bitch, tell me the tax rate", "mode": "offline"})
    check("blocked word in chat refused", r.status_code == 400 and "rephrase" in r.text, r.text)
    r = c.post("/api/workspace/files", files={"file": ("shit list.txt", b"text", "text/plain")})
    check("blocked word in a file name refused", r.status_code == 400, r.text)
    r = a.put("/api/profile/step/1", json={**step1, "description": "We grow shiitake mushrooms and sell to Scunthorpe cafes."})
    check("normal words that contain a blocked word are allowed", r.status_code == 200, r.text)
    logged = sql("select details from audit_log where action='blocked_text' order by id desc limit 1")
    check("attempt logged with the term, not the full text", bool(logged) and "term" in (logged[0][0] or "")
          and "tax rate" not in (logged[0][0] or ""), str(logged[:1]))

    # ------------------------------------------------------------ onboarding
    area("Onboarding")
    s = a.get("/api/onboarding/steps").json()["steps"]
    check("4 steps and an optional investors step", [x["title"] for x in s][:4] == ["Business", "Registration", "Customers and data", "Goals"]
          and s[4].get("optional") is True)
    st = a.put("/api/profile/step/1", json=step1).json()["steps"]
    check("step 1 saves", st["completed_steps"] == [1] and st["next_step"] == 2, str(st["completed_steps"]))
    r = a.put("/api/profile/step/2", json={"legal_form": "private_limited"})
    check("validation errors are returned per field", r.status_code == 422 and "has_ntn" in r.text, r.text[:200])
    step2 = {"legal_form": "private_limited", "secp_incorporated": "yes", "has_ntn": "not_sure", "pseb_registered": "no", "sells_abroad": "yes"}
    a.put("/api/profile/step/2", json=step2)
    a2 = client()
    a2.post("/api/auth/signin", json={"email": email, "password": PW_A})
    resumed = a2.get("/api/profile").json()["steps"]
    check("resume works in a new browser at step 3", resumed["next_step"] == 3 and resumed["answers"]["legal_form"] == "private_limited", str(resumed["next_step"]))
    step3 = {"customers": ["businesses"], "customer_locations": ["pakistan", "uk"], "data_collected": ["contact", "payment"],
             "data_storage": "cloud_abroad", "online_payments": "yes", "has_privacy_policy": "no", "has_terms": "not_sure",
             "activities": ["online_platform"]}
    check("step 3 saves", a2.put("/api/profile/step/3", json=step3).status_code == 200)
    past = {"goals": ["compliance", "investors"], "raising_money": "yes", "amount_needed": "five lakh",
            "raise_by": "2020-01-01", "marketing_budget_band": "under_25k"}
    r = a2.put("/api/profile/step/4", json=past)
    check("amount must be a number and 'raise by' a future date", r.status_code == 422 and "amount_needed" in r.text and "raise_by" in r.text, r.text[:200])
    future = (dt.date.today() + dt.timedelta(days=200)).isoformat()
    r = a2.put("/api/profile/step/4", json={**past, "amount_needed": "5,000,000", "raise_by": future})
    j = r.json()
    check("step 4 finishes onboarding and builds the profile", r.status_code == 200 and j["completed"] and j["steps"]["finished"], r.text[:200])
    check("new answers feed the rules (UK customers, online payments)",
          j["derived"] and any("data" in x or "payment" in x or "gdpr" in x for x in j["derived"]["rules"]), str(j.get("derived", {}).get("rules"))[:200])
    r = a2.put("/api/profile/step/4", json={"goals": ["tax"], "raising_money": "no", "marketing_budget_band": "none",
                                             "amount_needed": "100", "raise_by": "2001-01-01"})
    check("amount and date skipped when not raising money", r.status_code == 200 and r.json()["steps"]["answers"].get("amount_needed") is None, r.text[:160])
    a2.put("/api/profile/step/4", json={**past, "amount_needed": "5000000", "raise_by": future})
    r = a2.put("/api/profile/step/5", json={"inv_amount_needed": "5000000", "investor_type": ["angel"], "wants_from_investor": ["mentoring"],
                                             "equity_range": "10_20", "local_or_foreign": "local", "inv_stage": "building"})
    check("optional investors step saves", r.status_code == 200 and 5 in r.json()["steps"]["completed_steps"], r.text[:160])
    a2.put("/api/profile/step/1", json={**step1, "city": "Karachi", "province": "sindh"})
    prof = a2.get("/api/profile").json()
    check("edit the city later: profile shows the change", prof["steps"]["answers"]["city"] == "Karachi")
    aud = sql("select details from audit_log where action='profile_edited' and workspace_id=? order by id desc limit 1", (ws_a,))
    check("audit log has the old and new value", bool(aud) and "Lahore" in aud[0][0] and "Karachi" in aud[0][0], str(aud[:1])[:160])
    check("profile cards with a completeness percentage", len(prof["steps"]["cards"]) == 5 and 0 < prof["steps"]["completeness"] <= 100,
          str(prof["steps"]["completeness"]))
    txt = a2.get("/api/profile/text").json()["text"]
    check("profile_as_text gives one paragraph", "Alpha Labs" in txt and "Karachi" in txt and len(txt) > 80, txt[:120])
    r = a2.post("/api/ask", json={"question": "Which data protection rules apply to my startup?", "mode": "offline"})
    check("questions use the workspace profile", r.status_code == 200 and r.json().get("personalised") is True, r.text[:160])

    # ------------------------------------------------------------ language
    area("Language")
    t0 = time.time()
    f, email_f = new_account(tag, "Foxtrot", "ur")
    made.append((f, email_f))
    body = sorted(emailer.OUTBOX.glob(f"*{email_f.replace('@', '_').replace('.', '_').replace('-', '_')}*.txt"))
    check("verification email in Urdu for an Urdu sign-up", bool(body) and "تصدیق" in body[-1].read_text(encoding="utf-8"))
    check("language switch saves the choice", a2.put("/api/account/language", json={"language": "ur"}).json()["language"] == "ur"
          and a2.get("/api/auth/me").json()["language"] == "ur")
    t0 = time.time()
    c.post("/api/workspace/invites", json={"email": email_f, "role": "member"})
    ftok = wait_link(email_f, "invite", t0)
    inv_mail = sorted(emailer.OUTBOX.glob("*.txt"), key=lambda p: p.stat().st_mtime)[-1].read_text(encoding="utf-8")
    check("invite email goes out in the invitee's language", bool(ftok) and "دعوت" in inv_mail)
    a2.put("/api/account/language", json={"language": "en"})

    # ------------------------------------------------------------ console and analytics
    area("Super admin console and analytics")
    sql("update users set role='admin' where email=?", (email_f,))
    sa = f
    r = sa.get(f"/api/console/users?q={email_c}")
    check("super admin finds a user by email", r.status_code == 200 and r.json() and r.json()[0]["email"] == email_c, r.text[:120])
    check("founder cannot open the console", c.get("/api/console/summary").status_code == 403)
    sumry = sa.get("/api/console/summary").json()
    check("console totals", all(k in sumry for k in ("users", "workspaces", "signups_this_week", "active_workspaces_this_month",
                                                     "blocked_attempts_this_week")) and sumry["blocked_attempts_this_week"] >= 6, str(sumry))
    plat = sa.get("/api/console/analytics")
    check("platform analytics show IDs, never emails", plat.status_code == 200 and "@" not in plat.text and "Alpha" not in plat.text)
    check("platform CSV download", sa.get("/api/console/analytics/csv/signups_per_week").text.startswith("week,signups"))
    wa = c.get("/api/analytics").json()
    check("workspace admin sees own charts", wa["workspace"]["id"] == ws_a and len(wa["questions_per_day"]) == 30)
    check("workspace CSV download", c.get("/api/analytics/csv/questions_per_day").text.startswith("day,questions"))
    uid_d = sql("select id from users where email=?", (email_d,))[0][0]
    sa.put(f"/api/console/users/{uid_d}/active", json={"active": False})
    check("deactivated user is signed out and cannot sign in", d.get("/api/auth/me").status_code == 401 and
          client().post("/api/auth/signin", json={"email": email_d, "password": PW}).status_code == 403)
    sa.put(f"/api/console/users/{uid_d}/active", json={"active": True})
    r = sa.post(f"/api/console/workspaces/{ws_a}/revoke-invites")
    check("revoke all open invites of a workspace", r.status_code == 200 and r.json()["revoked"] >= 1, r.text)
    sa.put(f"/api/console/workspaces/{ws_e}/active", json={"active": False})
    check("deactivated workspace cannot be used", e.post("/api/ask", json={"question": "What is an NTN?"}).status_code == 409)
    sa.put(f"/api/console/workspaces/{ws_e}/active", json={"active": True})
    check("console lists memberships, invitations and uploads",
          any(m["workspace"] == "Alpha Labs" for m in sa.get(f"/api/console/memberships?q=Alpha").json())
          and all(i["status"] == "revoked" for i in sa.get("/api/console/invitations?status=revoked").json())
          and sa.get("/api/console/uploads").status_code == 200)
    r = sa.post(f"/api/workspaces/{ws_a}/switch")
    check("super admin opens any workspace read only", r.status_code == 200 and r.json()["role"] == "super"
          and sa.put("/api/profile/step/1", json=step1).status_code == 403 and sa.get("/api/profile").status_code == 200)
    check("audit and usage are read only (no edit endpoint)", sa.put("/api/console/audit", json={}).status_code in (404, 405))

    # ------------------------------------------------------------ clean up
    area("Clean up")
    sql("update users set role='founder' where email=?", (email_f,))
    ok = True
    for cl, em in [(c, email_c), (d, email_d), (e, email_e), (f, email_f), (b, email_b)]:
        cl.post("/api/auth/signin", json={"email": em, "password": PW})
        r = cl.request("DELETE", "/api/auth/account", json={"confirm": "DELETE", "password": PW})
        ok &= r.status_code == 200
    r = a2.request("DELETE", "/api/auth/account", json={"confirm": "DELETE", "password": PW_A})
    ok &= r.status_code == 200
    left = sql("select count(*) from workspaces where id in (?,?,?)", (ws_a, ws_b, ws_e))[0][0]
    check("test accounts and their workspaces deleted", ok and left == 0, f"workspaces left {left}")
    check("deleted workspace files removed from disk", not (ROOT / "private_media" / ws_e).exists())

    passed = sum(1 for x in RESULTS if x[2])
    print(f"\n{passed} passed, {len(RESULTS) - passed} failed")
    lines = ["# Module 1 test results", "", f"Run on {dt.datetime.now():%d %B %Y %H:%M} with `python -m scripts.module1_test` "
             f"(or Test.bat). {passed} of {len(RESULTS)} passed.", "", "| Area | Test | Result |", "|---|---|---|"]
    lines += [f"| {a_} | {n} | {'Pass' if ok_ else 'FAIL'} |" for a_, n, ok_, _ in RESULTS]
    (ROOT / "docs" / "module1_test_results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if passed == len(RESULTS) else 1


PW_A = PW

if __name__ == "__main__":
    sys.exit(main())
