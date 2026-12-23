"""Account tool for the person running StartupGauge on this laptop (used by Account_Tool.bat).

Lists every account in THIS folder's database, then lets you:
  1. set a new password (when the reset email does not arrive), or
  2. make an account the super admin (the StartupGauge team's role: Console, Question quality, technical pages).
Works offline and does not need the app to be running. Only someone with access to this laptop's
StartupGauge folder can use it, the same as anyone who can open the database itself.
"""
from __future__ import annotations

import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
try:
    sys.stdout.reconfigure(errors="replace")
except Exception:  # noqa: BLE001
    pass

from fastapi import HTTPException  # noqa: E402
from sqlalchemy import delete, select, update  # noqa: E402

from app.config import settings  # noqa: E402
from app.security import check_password, hash_password  # noqa: E402
from app.store import backup, db  # noqa: E402

ADMIN_MIN = 14


def accounts() -> list:
    with db.engine().connect() as c:
        return c.execute(select(db.users.c.id, db.users.c.email, db.users.c.name, db.users.c.role, db.users.c.provider,
                                db.users.c.email_verified, db.users.c.is_active)
                         .order_by(db.users.c.created_at)).fetchall()


def show(rows) -> None:
    print(f"\n  Database: {Path(settings.data_dir).resolve() / 'startupgauge.db'}")
    if not rows:
        print("\n  This StartupGauge folder has NO accounts yet. Create one in the app (Create account);")
        print("  the first account becomes the admin.\n")
        return
    print(f"\n  {len(rows)} account(s) in this folder:\n")
    for i, r in enumerate(rows, 1):
        kind = {"email": "email + password", "google": "Google sign-in", "demo": "demo"}.get(r.provider, r.provider)
        flags = [r.role or "founder", kind]
        if r.email_verified is False:
            flags.append("email not verified yet")
        if r.is_active is False:
            flags.append("deactivated")
        print(f"   {i}. {r.email}   ({', '.join(flags)})")
    print()


def pick(rows):
    email = input("  Type the email of the account: ").strip().lower()
    for r in rows:
        if (r.email or "").lower() == email:
            return r
    print(f"\n  No account with the email '{email}' in this folder. Check the spelling in the list above.")
    return None


def set_password(rows) -> None:
    r = pick(rows)
    if not r:
        return
    if r.provider not in ("email", None):
        print("\n  This account signs in with Google or is a demo account, so it has no password to reset.")
        return
    need = ADMIN_MIN if r.role == "admin" else settings.password_min_length
    print(f"\n  New password: at least {need} characters, with a letter and a number. (Typing is hidden.)")
    for _ in range(3):
        p1 = getpass.getpass("  New password: ")
        p2 = getpass.getpass("  Type it again: ")
        if p1 != p2:
            print("  The two passwords are different. Try again.\n")
            continue
        try:
            check_password(p1, r.email or "", r.name or "")
            if len(p1) < need:
                raise HTTPException(400, f"Admin passwords need at least {need} characters.")
        except HTTPException as e:
            print(f"  {e.detail}\n")
            continue
        with db.engine().begin() as c:
            c.execute(update(db.users).where(db.users.c.id == r.id).values(
                password_hash=hash_password(p1), failed_logins=0, locked_until=None, email_verified=True))
            c.execute(delete(db.sessions).where(db.sessions.c.user_id == r.id))   # sign out everywhere
        db.audit("password_reset_local_tool", "", r.id)
        print(f"\n  Done. Sign in as {r.email} with the new password.")
        return
    print("\n  Password not changed.")


def make_admin(rows) -> None:
    r = pick(rows)
    if not r:
        return
    with db.engine().begin() as c:
        c.execute(update(db.users).where(db.users.c.id == r.id).values(role="admin"))
    db.audit("role_changed_local_tool", "admin", r.id)
    print(f"\n  Done. {r.email} is now the super admin. Sign out and sign in again to see the Super admin menu.")


def restore() -> None:
    found = backup.copies()
    if not found:
        print("  There are no copies yet. StartupGauge makes one a day when it starts.")
        return
    print("\n  Close the StartupGauge window first. Everything after the chosen copy is lost.")
    for i, f in enumerate(found, start=1):
        print(f"  {i} = {f.stem[13:17]}-{f.stem[17:19]}-{f.stem[19:21]} {f.stem[22:24]}:{f.stem[24:26]}")
    n = input("  Number of the copy (Enter = cancel): ").strip()
    if not n.isdigit() or not 1 <= int(n) <= len(found):
        print("  Nothing changed.")
        return
    try:
        backup.put_back(found[int(n) - 1])
        print("  Done. The database from before is kept as data\\backups\\before_restore.db.")
    except PermissionError:
        print("  Nothing changed: StartupGauge is still open. Close its window and try again.")
    except ValueError as e:
        print(f"  Nothing changed: {e}")


def main() -> None:
    db.init_db()
    while True:
        rows = accounts()
        show(rows)
        if not rows:
            return
        choice = input("  1 = set a new password   2 = make an account super admin   3 = put back a copy of the database   4 = exit\n  Choose 1, 2, 3 or 4: ").strip()
        if choice == "1":
            set_password(rows)
        elif choice == "2":
            make_admin(rows)
        elif choice == "3":
            restore()
        else:
            return
        input("\n  Press Enter to continue...")


if __name__ == "__main__":
    main()
