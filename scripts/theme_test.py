"""Light and dark mode: the toggle in the top bar switches the theme, it is remembered after a reload, and pages
render in both. --screenshots saves docs/screenshots/dark_<page>.png. Needs the app running and Playwright."""
from __future__ import annotations
import secrets, sqlite3, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import module1_test as T  # noqa: E402
from scripts.ui_test import URL  # noqa: E402

fails = 0
def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name); fails += 0 if ok else 1

def main() -> int:
    shots = "--screenshots" in sys.argv
    tag = secrets.token_hex(3)
    a, email = T.new_account(tag, "Theme")
    a.post("/api/workspaces", json={"name": "Saffron Health", "plan": "team"})
    a.post("/api/ask", json={"question": "Within how many days must a company notify the registrar of its registered office?", "mode": "offline"})
    con = sqlite3.connect(T.DB, timeout=30); con.execute("update users set role='admin' where email=?", (email,)); con.commit(); con.close()
    out = ROOT / "docs" / "screenshots"
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1280, "height": 860}, color_scheme="light")
        pg = ctx.new_page()
        pg.goto(URL); pg.wait_for_selector(".auth-card")
        theme = lambda: pg.evaluate("document.documentElement.dataset.theme")  # noqa: E731
        bg = lambda: pg.evaluate("getComputedStyle(document.body).backgroundColor")  # noqa: E731
        check("first visit follows the computer setting (light)", theme() == "light")
        pg.click(".theme-btn"); time.sleep(0.3)
        check("toggle on the sign-in page switches to dark", theme() == "dark")
        pg.fill("input[type=email]", email); pg.fill("input[type=password]", T.PW)
        pg.click("form.auth-card button.btn.block"); pg.wait_for_selector(".topbar")
        pg.reload(); pg.wait_for_selector(".topbar")
        check("dark mode is remembered after a reload", theme() == "dark")
        dark_card = pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--card').trim()")
        check("dark palette applied (cards are dark)", dark_card.lower() == "#0f2236")
        pg.evaluate("sessionStorage.setItem('sg_skip_onboarding', '1')")
        for name, h in (("ask", "#/ask"), ("my_startup", "#/startup"), ("files", "#/files"), ("guides", "#/guides"),
                        ("account", "#/account"), ("analytics", "#/analytics"), ("knowledge", "#/docs"), ("users", "#/users"), ("team", "#/team"), ("plans", "#/plans"), ("console", "#/console"),
                        ("system", "#/system"), ("experiments", "#/experiments"), ("evaluation", "#/eval"), ("profile", "#/profile")):
            pg.goto(f"{URL}/{h}"); pg.wait_for_load_state("networkidle"); time.sleep(1.0)
            if shots:
                out.mkdir(parents=True, exist_ok=True); pg.screenshot(path=str(out / f"dark_{name}.png"), full_page=False)
        pg.click(".topbar .theme-btn"); time.sleep(0.3)
        check("toggle in the top bar switches back to light", theme() == "light")
        check("light background restored", bg() != "rgb(14, 22, 38)")
        b.close()
    print(f"\n{fails} failed")
    return 1 if fails else 0

if __name__ == "__main__":
    sys.exit(main())
