"""Checks the "What applies to me" rules against the documents for five very different startups.

    python -m scripts.check_rules

For every rule that applies to each test startup it reports whether a supporting passage was found and
from which document, so a rule whose search finds nothing (or the wrong law) is caught before a demo.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.profile import service  # noqa: E402
from app.retrieval import models  # noqa: E402
from app.retrieval.index import INDEX  # noqa: E402
from app.store import db  # noqa: E402

BASE = {"startup_name": "", "funding_now": "self", "raise_plan": "6m", "city": ""}
PROFILES = {
    "Wearables, Lahore": dict(BASE, sector="hardware", stage="building", legal_form="not_registered", province="punjab",
        team_size="2_4", customers=["consumers"], goals=["compliance", "investors", "pitch"],
        description="We sell a fitness band like Whoop that tracks heart rate and sleep, with a mobile app.",
        activities=["personal_data", "health_data", "physical_products", "imports", "wireless", "online_platform", "online_payments"]),
    "Software exporter, Islamabad": dict(BASE, sector="software", stage="growing", legal_form="private_limited",
        province="ict", team_size="10_49", customers=["abroad", "businesses"], goals=["tax", "investors", "market"],
        description="We build custom web and mobile apps for clients in the United States and the Gulf.",
        activities=["exports_services", "employees", "uses_ai", "personal_data"]),
    "Fintech app, Karachi": dict(BASE, sector="fintech", stage="launched", legal_form="private_limited", province="sindh",
        team_size="5_9", customers=["consumers"], goals=["compliance", "register", "investors"],
        description="A mobile wallet that lets students split bills and pay small merchants by QR code.",
        activities=["online_payments", "personal_data", "online_platform", "employees"]),
    "Food brand, Peshawar": dict(BASE, sector="food", stage="idea", legal_form="sole_proprietor", province="kp",
        team_size="1", customers=["consumers", "businesses"], goals=["register", "tax", "compliance"],
        description="Packaged organic honey and dry fruit sold online and to local shops.",
        activities=["food_medicine", "physical_products", "manufactures", "online_platform"]),
    "Edtech, Quetta": dict(BASE, sector="education", stage="building", legal_form="llp", province="balochistan",
        team_size="2_4", customers=["consumers", "government"], goals=["pitch", "market", "investors"],
        description="Online coding courses in Urdu for school students, sold to parents and schools.",
        activities=["personal_data", "online_platform", "online_payments", "uses_ai"]),
}


def main() -> int:
    db.init_db(); INDEX.load(); models.embedder(); models.reranker()
    missing = 0
    for name, answers in PROFILES.items():
        p = service.validate(answers)
        d = service.derive(p)
        items = service.build_checklist(p, d)
        found = sum(1 for i in items if i["found"])
        print(f"\n{name}: {len(items)} rules apply, {found} backed by a passage")
        for i in items:
            src = i["source"]
            print(f"  [{'ok' if i['found'] else '--'}] {i['title']}  <-  {src['title'] + ', p.' + str(src['page_start']) if src else 'no passage'}")
            missing += not i["found"]
    print(f"\nRules without a passage: {missing}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
