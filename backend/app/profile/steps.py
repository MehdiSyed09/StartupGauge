"""The 4-step onboarding form and the startup profile per workspace (Module 1, step 12).

    step 1 Business            startup name, one-line idea, sector, stage, city, province, team size
    step 2 Registration        legal form, SECP, NTN, PSEB, sells services abroad
    step 3 Customers and data  customers, where they are, personal data, where it is stored, payments, policies
    step 4 Goals               what they want help with, raising money (amount, by when), marketing budget
    step 5 Investors           optional: amount, stage, investor type, what they want, equity, local or foreign

Every step is saved on its own (table startup_profile, with completed_steps), so a founder who closes the
browser resumes where they stopped. When steps 1 to 4 are done, the answers go through the EXISTING
validation and rules comparison (service.validate and service.derive), so the checklist, the tailored
answers and the recommended questions keep working exactly as before. Every later edit writes the old
and new values to the audit log.
"""
from __future__ import annotations

import datetime as dt

from fastapi import HTTPException
from sqlalchemy import delete, insert, select, update

from ..security import clean_text
from ..store import db
from . import questions as Q
from . import service

FREE_TEXT = ("startup_name", "description", "city")
COLUMNS = {c.name for c in db.startup_profile.columns}
BY_ID = {q["id"]: q for q in Q.QUESTIONS + Q.NEW_QUESTIONS + Q.INVESTOR_QUESTIONS}
OLD_REQUIRED = {"sector", "description", "stage", "legal_form", "team_size", "customers", "goals"}


def steps_for_client() -> list[dict]:
    out = []
    for s in Q.STEPS:
        qs = []
        for f in s["fields"]:
            q = dict(BY_ID[f])
            if f == "description":
                q["title"] = "In one line, what is your idea: what do you sell and to whom?"
            qs.append(q)
        out.append({**s, "questions": qs, "total": 4})
    return out


# ------------------------------------------------------------------ validation of one step
def _single(a: dict, key: str, options: dict, required: bool, label: str, errors: dict):
    v = a.get(key)
    if v in (None, ""):
        if required:
            errors[key] = f"Please choose {label}."
        return None
    if v not in options:
        errors[key] = "Please choose one of the options."
        return None
    return v


def _multi(a: dict, key: str, options: dict, required: bool, errors: dict, max_n: int = 20):
    v = a.get(key) or []
    if not isinstance(v, list) or any(x not in options for x in v):
        errors[key] = "Some choices are not valid."
        return []
    v = list(dict.fromkeys(v))
    if "not_sure" in v and len(v) > 1:
        v = [x for x in v if x != "not_sure"]
    if "none" in v and len(v) > 1:
        errors[key] = "\"No personal data\" cannot be ticked together with other data."
    if required and not v:
        errors[key] = "Please tick at least one option (or \"Not sure\")."
    if len(v) > max_n:
        errors[key] = f"Pick at most {max_n}."
    return v


def validate_step(n: int, a: dict) -> dict:
    """Checks one step. Errors are returned per field, so the page shows them next to the question."""
    errors: dict[str, str] = {}
    out: dict = {}
    if n == 1:
        out["startup_name"] = clean_text(a.get("startup_name"), "the startup name", 80)
        out["description"] = clean_text(a.get("description"), "the idea", 400)
        if len(out["description"].split()) < 4:
            errors["description"] = "Please describe your idea in a full sentence, at least a few words."
        out["sector"] = _single(a, "sector", Q.SECTORS, True, "a sector", errors)
        out["stage"] = _single(a, "stage", Q.STAGES, True, "a stage", errors)
        out["funding_now"] = _single(a, "funding_now", Q.FUNDING_NOW, False, "", errors)
        out["raise_plan"] = _single(a, "raise_plan", Q.RAISE_PLAN, False, "", errors)
        out["province"] = _single(a, "province", Q.PROVINCES, True, "a province", errors)
        out["city"] = clean_text(a.get("city"), "the city", 60)
        out["team_size"] = _single(a, "team_size", Q.TEAM_SIZES, True, "the team size", errors)
    elif n == 2:
        out["legal_form"] = _single(a, "legal_form", Q.LEGAL_FORMS, True, "a legal form", errors)
        for k in ("secp_incorporated", "has_ntn", "pseb_registered", "sells_abroad"):
            out[k] = _single(a, k, Q.YES_NO, True, "an answer", errors)
    elif n == 3:
        out["customers"] = _multi(a, "customers", Q.CUSTOMERS, True, errors)
        out["customer_locations"] = _multi(a, "customer_locations", Q.CUSTOMER_LOCATIONS, True, errors)
        out["data_collected"] = _multi(a, "data_collected", Q.DATA_COLLECTED, True, errors)
        out["data_storage"] = _single(a, "data_storage", Q.DATA_STORAGE, True, "where data is stored", errors)
        for k in ("online_payments", "has_privacy_policy", "has_terms"):
            out[k] = _single(a, k, Q.YES_NO, True, "an answer", errors)
        out["activities"] = _multi(a, "activities", Q.ACTIVITIES, False, errors)
    elif n == 4:
        out["goals"] = _multi(a, "goals", Q.GOALS, True, errors, 3)
        out["raising_money"] = _single(a, "raising_money", Q.YES_NO, True, "an answer", errors)
        out["marketing_budget_band"] = _single(a, "marketing_budget_band", Q.MARKETING_BUDGET, True, "a budget band", errors)
        if out["raising_money"] == "yes":           # amount and date only when raising money
            out["amount_needed"] = _amount(a.get("amount_needed"), True, "amount_needed", errors)
            out["raise_by"] = _future_date(a.get("raise_by"), errors)
        else:
            out["amount_needed"], out["raise_by"] = None, None
    elif n == 5:
        out["inv_amount_needed"] = _amount(a.get("inv_amount_needed"), False, "inv_amount_needed", errors)
        out["inv_stage"] = _single(a, "inv_stage", Q.STAGES, False, "", errors)
        out["investor_type"] = _multi(a, "investor_type", Q.INVESTOR_TYPES, False, errors)
        out["wants_from_investor"] = _multi(a, "wants_from_investor", Q.INVESTOR_WANTS, False, errors)
        out["equity_range"] = _single(a, "equity_range", Q.EQUITY_RANGES, False, "", errors)
        out["local_or_foreign"] = _single(a, "local_or_foreign", Q.INVESTOR_ORIGIN, False, "", errors)
    else:
        raise HTTPException(404, "There are 4 steps, and an optional 5th.")
    if errors:
        raise HTTPException(422, {"message": "Please fix the highlighted answers.", "errors": errors})
    return out


def _amount(v, required: bool, key: str, errors: dict):
    if v in (None, ""):
        if required:
            errors[key] = "Please enter the amount as a number."
        return None
    try:
        x = float(str(v).replace(",", "").strip())
    except ValueError:
        errors[key] = "The amount must be a number, for example 5000000."
        return None
    if x <= 0 or x > 1e12:
        errors[key] = "The amount must be more than zero."
        return None
    return x


def _future_date(v, errors: dict):
    try:
        d = dt.date.fromisoformat(str(v or ""))
    except ValueError:
        errors["raise_by"] = "Please choose a date."
        return None
    if d <= dt.date.today():
        errors["raise_by"] = "\"Raise by\" must be a date in the future."
        return None
    return d.isoformat()


# ------------------------------------------------------------------ storage
def load(ws_id: str) -> dict | None:
    with db.engine().connect() as c:
        r = c.execute(select(db.startup_profile).where(db.startup_profile.c.workspace_id == ws_id)).first()
    return dict(r._mapping) if r else None


def load_investors(ws_id: str) -> dict | None:
    with db.engine().connect() as c:
        r = c.execute(select(db.investor_preferences).where(db.investor_preferences.c.workspace_id == ws_id)).first()
    return dict(r._mapping) if r else None


def _customer_type(customers: list) -> str | None:
    b2b = bool(set(customers or []) & {"businesses", "government"})
    b2c = "consumers" in (customers or [])
    return "both" if b2b and b2c else "b2b" if b2b else "b2c" if b2c else ("not_sure" if customers else None)


def _top_needs(goals: list) -> list:
    m = {"register": "legal", "tax": "legal", "compliance": "legal", "investors": "investors", "pitch": "investors",
         "market": "research", "not_sure": "not_sure"}
    needs = list(dict.fromkeys(m[g] for g in goals or [] if g in m))
    if "market" in (goals or []):
        needs.append("marketing")
    return list(dict.fromkeys(needs))


def _columns(ans: dict) -> dict:
    """The guide's named columns, filled from the answers (the full answers stay in `answers`)."""
    cols = {k: ans.get(k) for k in COLUMNS if k in ans and k not in ("answers", "completed_steps", "workspace_id")}
    cols["one_line_idea"] = ans.get("description")
    cols["customer_type"] = _customer_type(ans.get("customers"))
    cols["top_needs"] = _top_needs(ans.get("goals"))
    return cols


def save_step(ws_id: str, n: int, raw: dict, user_id: str) -> dict:
    from ..module1.moderation import require_clean
    clean = validate_step(n, raw)
    for k in FREE_TEXT:
        require_clean(clean.get(k), f"profile_{k}", user_id, ws_id)
    if n == 5:
        return _save_investors(ws_id, clean, user_id)
    row = load(ws_id)
    old = dict((row or {}).get("answers") or {})
    done = sorted(set((row or {}).get("completed_steps") or []) | {n})
    ans = {**old, **clean}
    vals = {**_columns(ans), "answers": ans, "completed_steps": done, "updated_at": db.now()}
    with db.engine().begin() as c:
        if row:
            c.execute(update(db.startup_profile).where(db.startup_profile.c.workspace_id == ws_id).values(**vals))
        else:
            c.execute(insert(db.startup_profile).values(workspace_id=ws_id, **vals))
    _audit_changes(ws_id, user_id, old, clean, n)
    if {1, 2, 3, 4} <= set(done):
        finalise(ws_id, ans, user_id)
    return state(ws_id)


def _save_investors(ws_id: str, clean: dict, user_id: str) -> dict:
    old = load_investors(ws_id) or {}
    vals = {"amount_needed": clean["inv_amount_needed"], "stage": clean["inv_stage"],
            "investor_type": clean["investor_type"], "wants_from_investor": clean["wants_from_investor"],
            "equity_range": clean["equity_range"], "local_or_foreign": clean["local_or_foreign"], "updated_at": db.now()}
    with db.engine().begin() as c:
        c.execute(delete(db.investor_preferences).where(db.investor_preferences.c.workspace_id == ws_id))
        c.execute(insert(db.investor_preferences).values(workspace_id=ws_id, **vals))
        row = load(ws_id)
        if row:
            done = sorted(set(row.get("completed_steps") or []) | {5})
            c.execute(update(db.startup_profile).where(db.startup_profile.c.workspace_id == ws_id)
                      .values(completed_steps=done, updated_at=db.now()))
    changes = {k: {"old": old.get(k), "new": v} for k, v in vals.items() if k != "updated_at" and old and old.get(k) != v}
    if changes:
        db.audit("profile_edited", "investors: " + ", ".join(changes), user_id, "profile", ws_id, ws_id, changes)
    return state(ws_id)


def _audit_changes(ws_id: str, user_id: str, old: dict, new: dict, n: int) -> None:
    """Edits (not first answers) are logged with their old and new values."""
    changes = {k: {"old": old.get(k), "new": v} for k, v in new.items() if k in old and old.get(k) != v}
    if changes:
        short = "; ".join(f"{k}: {old.get(k)!s:.40} -> {v!s:.40}" for k, v in new.items() if k in changes)
        db.audit("profile_edited", f"step {n}: {short}", user_id, "profile", ws_id, ws_id, changes)


def finalise(ws_id: str, ans: dict, user_id: str) -> None:
    """Steps 1 to 4 done: the existing pipeline (validate, compare with the rules and documents) runs on
    the answers, and the result is what the assistant, checklist and recommendations read."""
    p = service.validate(ans)
    for k in ("secp_incorporated", "has_ntn", "pseb_registered", "sells_abroad", "customer_locations", "data_collected",
              "data_storage", "online_payments", "has_privacy_policy", "has_terms", "raising_money", "amount_needed",
              "raise_by", "marketing_budget_band"):
        if ans.get(k) not in (None, "", []):
            p[k] = ans[k]
    d = service.derive(p)
    with db.engine().begin() as c:
        c.execute(delete(db.profiles).where(db.profiles.c.user_id == ws_id))
        c.execute(insert(db.profiles).values(user_id=ws_id, profile=p, derived=d, completed=True, updated_at=db.now()))
    db.audit("profile_saved", d["segment"], user_id, "profile", ws_id, ws_id)


def save_full(ws_id: str, answers: dict, user_id: str) -> None:
    """The older one-page save (PUT /api/profile with all ten answers) also fills startup_profile."""
    row = load(ws_id)
    ans = {**((row or {}).get("answers") or {}), **{k: v for k, v in answers.items() if k in BY_ID or k in
                                                     ("funding_now", "raise_plan", "province", "city")}}
    done = sorted(set((row or {}).get("completed_steps") or []) | _steps_with_answers(ans))
    vals = {**_columns(ans), "answers": ans, "completed_steps": done, "updated_at": db.now()}
    with db.engine().begin() as c:
        c.execute(delete(db.startup_profile).where(db.startup_profile.c.workspace_id == ws_id))
        c.execute(insert(db.startup_profile).values(workspace_id=ws_id, **vals))


def _steps_with_answers(ans: dict) -> set:
    done = set()
    for n in (1, 2, 3, 4):
        try:
            validate_step(n, ans)
            done.add(n)
        except HTTPException:
            pass
    return done


def adopt_legacy(ws_id: str) -> None:
    """A profile made before Module 1 (ten questions) becomes this workspace's startup_profile, with the
    steps it already answers marked done. The new questions are then asked as edits."""
    with db.engine().connect() as c:
        r = c.execute(select(db.profiles).where(db.profiles.c.user_id == ws_id)).first()
    if r and r.profile and not load(ws_id):
        save_full(ws_id, dict(r.profile), "")


# ------------------------------------------------------------------ reading the profile
SECTION_FIELDS = {s["key"]: s["fields"] for s in Q.STEPS}


def _filled(v) -> bool:
    return v not in (None, "", [], "not_sure") and v != ["not_sure"]


def completeness(ans: dict, inv: dict | None) -> int:
    """Share of questions answered (a "Not sure" counts as not yet answered). Investor questions count
    only when the startup is raising money."""
    fields = [f for s in Q.STEPS[:4] for f in s["fields"] if f != "activities"]
    fields = [f for f in fields if not (f in ("amount_needed", "raise_by") and ans.get("raising_money") != "yes")]
    got = sum(_filled(ans.get("province") if f == "location" else ans.get(f)) for f in fields)
    total = len(fields)
    if ans.get("raising_money") == "yes":
        inv = inv or {}
        keys = ["amount_needed", "stage", "investor_type", "wants_from_investor", "equity_range", "local_or_foreign"]
        got += sum(_filled(inv.get(k)) for k in keys)
        total += len(keys)
    return round(100 * got / total) if total else 0


def _show(field: str, v) -> str:
    if v in (None, "", []):
        return ""
    if isinstance(v, list):
        return ", ".join(Q.label(field, x) for x in v)
    if field in ("amount_needed", "inv_amount_needed") and isinstance(v, (int, float)):
        return f"PKR {v:,.0f}"
    return Q.label(field, v) if isinstance(v, str) else str(v)


def cards(ans: dict, inv: dict | None) -> list[dict]:
    """The profile as the guide's cards: Business, Registration, Customers and data, Goals, Investors."""
    out = []
    for s in Q.STEPS:
        rows = []
        for f in s["fields"]:
            q = dict(BY_ID[f])
            if f == "description":
                q["title"] = "In one line, what is your idea: what do you sell and to whom?"
            parts = None
            if f == "location":
                parts = [x for x in (ans.get("city"), Q.label("province", ans.get("province") or "")) if x]
                v = ", ".join(parts)
            elif s["key"] == "investors":
                key = {"inv_amount_needed": "amount_needed", "inv_stage": "stage"}.get(f, f)
                v = _show(f, (inv or {}).get(key))
            else:
                if q.get("show_if") and ans.get("raising_money") != "yes":
                    continue
                v = _show(f, ans.get(f))
                if isinstance(ans.get(f), list) and ans.get(f):
                    parts = [Q.label(f, x) for x in ans[f]]       # separate labels, so each one can be shown in Urdu
            if s["key"] == "investors" and isinstance((inv or {}).get(f), list) and (inv or {}).get(f):
                parts = [Q.label(f, x) for x in inv[f]]
            rows.append({"field": f, "question": q["title"], "answer": v or "Not answered", "parts": parts})
        out.append({"step": s["n"], "key": s["key"], "title": s["title"], "rows": rows})
    return out


def state(ws_id: str) -> dict:
    row = load(ws_id) or {}
    inv = load_investors(ws_id)
    ans = row.get("answers") or {}
    done = row.get("completed_steps") or []
    nxt = next((n for n in (1, 2, 3, 4) if n not in done), None)
    return {"answers": ans, "investors": inv, "completed_steps": done, "next_step": nxt,
            "finished": nxt is None and bool(done), "completeness": completeness(ans, inv),
            "cards": cards(ans, inv), "updated_at": row.get("updated_at")}


def profile_as_text(ws_id: str) -> str:
    """The profile as one short paragraph. Module 2 (recommendations) and Module 3 (the assistant) read
    the profile through this one function."""
    row = load(ws_id) or {}
    a = row.get("answers") or {}
    if not a:
        return ""
    inv = load_investors(ws_id) or {}
    L = Q.label
    parts = [f"{a.get('startup_name') or 'The startup'} is a {L('sector', a.get('sector') or 'not_sure').lower()} startup"
             f" at the {L('stage', a.get('stage') or 'not_sure').lower()} stage"
             f"{', based in ' + ', '.join(x for x in (a.get('city'), L('province', a.get('province') or '')) if x and x != 'Not sure') if a.get('province') else ''}"
             f", with a team of {L('team_size', a.get('team_size') or 'not_sure').lower()}."]
    if a.get("description"):
        parts.append(f"Idea: {a['description'].rstrip('.')}.")
    if a.get("legal_form"):
        reg = [f"Set up as {L('legal_form', a['legal_form']).lower()}"]
        for k, name in (("secp_incorporated", "SECP incorporation"), ("has_ntn", "an NTN"), ("pseb_registered", "PSEB registration")):
            if a.get(k) in ("yes", "no"):
                reg.append(f"{'has' if a[k] == 'yes' else 'no'} {name}")
        parts.append(", ".join(reg) + ".")
    if a.get("customers"):
        locs = ", ".join(L("customer_locations", x) for x in a.get("customer_locations") or [])
        parts.append(f"Customers: {', '.join(L('customers', x) for x in a['customers']).lower()}{' in ' + locs if locs else ''}.")
    if a.get("data_collected"):
        parts.append(f"Personal data collected: {', '.join(L('data_collected', x) for x in a['data_collected']).lower()}, "
                     f"stored {L('data_storage', a.get('data_storage') or 'not_sure').lower()}; online payments: "
                     f"{L('online_payments', a.get('online_payments') or 'not_sure').lower()}; privacy policy: "
                     f"{L('has_privacy_policy', a.get('has_privacy_policy') or 'not_sure').lower()}; terms of service: "
                     f"{L('has_terms', a.get('has_terms') or 'not_sure').lower()}.")
    if a.get("goals"):
        parts.append(f"Wants help with: {', '.join(L('goals', g) for g in a['goals']).lower()}.")
    if a.get("raising_money") == "yes" and a.get("amount_needed"):
        parts.append(f"Raising PKR {a['amount_needed']:,.0f} by {a.get('raise_by')}.")
    if inv.get("investor_type"):
        parts.append(f"Prefers {', '.join(L('investor_type', x) for x in inv['investor_type']).lower()} investors"
                     f"{', ' + L('local_or_foreign', inv['local_or_foreign']).lower() if inv.get('local_or_foreign') else ''}.")
    return " ".join(parts)
