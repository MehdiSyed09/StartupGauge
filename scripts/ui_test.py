"""Browser test of every page in English and Urdu (Module 1, step 10 and step 13 "Language").

    python -m scripts.ui_test                 checks every page (needs the app running, like module1_test)
    python -m scripts.ui_test --screenshots   also saves docs/screenshots/<page>_en.png and <page>_ur.png for the report

Needs Playwright (pip install playwright, then python -m playwright install chromium). Without it the test
is skipped, so Test.bat still runs on a laptop that does not have it.

For each page in Urdu it checks: the page is right to left, the Urdu font is used, and no menu, button,
heading, label or table header is left in English. Text people typed (names, emails, the startup's own
description) and answers from the documents are allowed to stay in English.
"""
from __future__ import annotations

import os
import secrets
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("Playwright is not installed, so the browser test is skipped (the other tests still ran).")
    sys.exit(0)
from scripts import module1_test as T  # noqa: E402

URL = os.environ.get("SG_URL", "http://localhost:8000")
SHOTS = ROOT / "docs" / "screenshots"
# words that are the same in Urdu pages (names of things), so they do not count as untranslated
KEEP = {"StartupGauge", "Startup", "Gauge", "PKR", "SaaS", "PDF", "CSV", "DOCX", "TXT", "AI", "SECP", "NTN", "PSEB", "FBR",
        "GDPR", "JSON", "DELETE", "Gemini", "Groq", "Qwen", "Google", "Microsoft", "Authenticator", "MB", "KB", "ID", "LLP"}
DATA_WORDS = ["Screens", "Newcomer", "Tester", "Saffron", "Health"]
UI = os.environ.get("UI_SCAN", "nav button, .topnav button, .btn, h1, h2, h3, th, label, .tab, .stepper button, .dropdown-menu button, .seg-tabs button")
SCAN = """([sel, extra]) => {
  const keep = new Set(%s.concat(extra));
  const skip = "[data-no-translate],[dir='auto'],code,pre,input,textarea,select,.md,.answer-body,.q-bubble,.chat-item,.summary-card .sector,.profile-card dd,.ws-name,.who";
  const out = [];
  document.querySelectorAll(sel).forEach((el) => {
    if (el.closest(skip) || !el.offsetParent) return;
    const words = (el.innerText || "").match(/[A-Za-z]{3,}/g) || [];
    const left = words.filter((w) => !keep.has(w));
    if (left.length) out.push((el.innerText || "").trim().slice(0, 80));
  });
  return [...new Set(out)];
}""" % repr(sorted(KEEP)).replace("'", '"')


def main() -> int:
    shots = "--screenshots" in sys.argv
    if shots:
        SHOTS.mkdir(parents=True, exist_ok=True)
    tag = secrets.token_hex(3)
    # a complete startup: profile, a file, an invite, so every page has something to show
    a, email = T.new_account(tag, "Screens")
    r = a.post("/api/workspaces", json={"name": "Saffron Health", "plan": "team"})
    if r.status_code != 200:
        print(f"  FAIL could not set up the test account ({r.text[:120]}). Run this before api_test, which uses up the sign-in limit.")
        return 1
    future = time.strftime("%Y-%m-%d", time.localtime(time.time() + 200 * 86400))
    steps = [
        {"startup_name": "Saffron Health", "description": "We sell a fitness band with a mobile app to young professionals in Lahore.",
         "sector": "hardware", "stage": "building", "province": "punjab", "city": "Lahore", "team_size": "2_4"},
        {"legal_form": "private_limited", "secp_incorporated": "yes", "has_ntn": "yes", "pseb_registered": "no", "sells_abroad": "no"},
        {"customers": ["consumers"], "customer_locations": ["pakistan"], "data_collected": ["contact", "health"], "data_storage": "cloud_abroad",
         "online_payments": "yes", "has_privacy_policy": "no", "has_terms": "no", "activities": ["wireless", "imports"]},
        {"goals": ["compliance", "investors"], "raising_money": "yes", "amount_needed": "5000000", "raise_by": future,
         "marketing_budget_band": "25k_100k"},
    ]
    for i, s in enumerate(steps, 1):
        a.put(f"/api/profile/step/{i}", json=s)
    a.post("/api/workspace/files", files={"file": ("pitch-notes.txt", b"Notes for the pitch.", "text/plain")})
    a.post("/api/workspace/invites", json={"email": f"m1-{tag}-cofounder@example.com", "role": "member"})
    a.post("/api/ask", json={"question": "Do I need PTA approval before selling my fitness band?", "mode": "offline"})
    con = sqlite3.connect(T.DB, timeout=30)
    con.execute("update users set role='admin' where email=?", (email,))
    con.commit()
    con.close()
    new, email_new = T.new_account(tag, "Newcomer")           # no workspace yet: the create page

    pages = [("ask", "#/ask"), ("my_startup", "#/startup"), ("files", "#/files"), ("guides", "#/guides"),
             ("team", "#/team"), ("plans", "#/plans"), ("workspace_settings", "#/wsettings"), ("analytics", "#/analytics"),
             ("profile", "#/profile"), ("account", "#/account"), ("console", "#/console"), ("quality", "#/quality"), ("lab", "#/lab"), ("health", "#/health"), ("terms", "#/terms"),
             ("privacy", "#/privacy")]
    ok, problems = True, []
    with sync_playwright() as p:
        b = p.chromium.launch()
        for lang in ("en", "ur"):
            ctx = b.new_context(viewport={"width": 1280, "height": 860})
            ctx.add_init_script(f"try {{ localStorage.setItem('sg_lang', '{lang}'); }} catch (e) {{}}")
            pg = ctx.new_page()
            pg.goto(URL)
            pg.wait_for_selector(".auth-card")
            time.sleep(0.6)
            check_page(pg, lang, "sign_in", shots, problems)
            pg.fill("input[type=email]", email)
            pg.fill("input[type=password]", T.PW)
            pg.click("form.auth-card button.btn.block")
            pg.wait_for_selector(".topbar")
            for name, h in pages:
                pg.goto(f"{URL}/{h}")
                pg.wait_for_load_state("networkidle")
                time.sleep(0.8)
                if name == "profile":
                    pg.wait_for_selector(".profile-card")
                check_page(pg, lang, name, shots, problems)
            pg.goto(f"{URL}/#/profile")
            pg.wait_for_selector(".profile-card")
            pg.locator(".profile-card .btn").first.click()
            pg.wait_for_selector(".stepper")
            time.sleep(0.5)
            check_page(pg, lang, "onboarding_step_1", shots, problems)
            ctx.close()
            ctx = b.new_context(viewport={"width": 1280, "height": 860})
            ctx.add_init_script(f"try {{ localStorage.setItem('sg_lang', '{lang}'); }} catch (e) {{}}")
            pg = ctx.new_page()
            pg.goto(URL)
            pg.wait_for_selector(".auth-card")
            pg.fill("input[type=email]", email_new)
            pg.fill("input[type=password]", T.PW)
            pg.click("form.auth-card button.btn.block")
            pg.wait_for_selector(".plan-grid")
            time.sleep(0.6)
            check_page(pg, lang, "create_workspace", shots, problems)
            ctx.close()
        b.close()
    for name, msg in problems:
        ok = False
        print(f"  FAIL {name}: {msg}")
    con = sqlite3.connect(T.DB, timeout=30)
    con.execute("update users set role='founder' where email=?", (email,))
    con.commit()
    con.close()
    for cl in (a, new):
        cl.request("DELETE", "/api/auth/account", json={"confirm": "DELETE", "password": T.PW})
    print(f"\n{'All pages passed' if ok else 'Some pages failed'} ({len(pages) + 3} pages, English and Urdu)"
          + (f"; screenshots in {SHOTS}" if shots else ""))
    return 0 if ok else 1


def check_page(pg, lang: str, name: str, shots: bool, problems: list) -> None:
    if shots:
        pg.screenshot(path=str(SHOTS / f"{name}_{lang}.png"), full_page=True)
    d = pg.evaluate("document.documentElement.dir")
    if lang == "ur":
        if d != "rtl":
            problems.append((f"{name} (Urdu)", f"page is {d}, not right to left"))
        font = pg.evaluate("getComputedStyle(document.body).fontFamily")
        if "Nastaliq" not in font:
            problems.append((f"{name} (Urdu)", "Urdu font not used"))
        left = pg.evaluate(SCAN, [UI, DATA_WORDS])   # the test account's own name and startup name are data
        if left:
            problems.append((f"{name} (Urdu)", "still in English: " + " | ".join(left[:8])))
        else:
            print(f"  PASS {name} (Urdu, right to left, no English labels)")
    else:
        if d == "rtl":
            problems.append((f"{name} (English)", "page is right to left"))
        else:
            print(f"  PASS {name} (English)")


if __name__ == "__main__":
    sys.exit(main())
