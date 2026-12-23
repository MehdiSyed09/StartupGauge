"""Reads the section names of every law again (retrieval/statutes.py) and updates the knowledge base in place.

    python -m scripts.relabel_sections            # show what would change
    python -m scripts.relabel_sections --write    # update the database, data/seed/knowledge.db and data/index together

The passages themselves stay exactly the same, only their section names and search headers change, and only the changed
passages are embedded again (about 5 minutes). A new upload or a full rebuild gets the same names from the chunker.
"""
import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.ingest.pipeline import _embed_rows  # noqa: E402
from app.retrieval.index import INDEX, INDEX_DIR  # noqa: E402
from app.retrieval.statutes import relabel  # noqa: E402
from app.store import db  # noqa: E402


def main(write: bool) -> None:
    db.init_db()
    INDEX.load()
    before = {r["idx"]: (r["section"], r["header"]) for r in INDEX.rows}
    by_doc: dict[str, list[dict]] = {}
    for r in INDEX.rows:
        if r.get("active") is not False:
            by_doc.setdefault(r["doc_id"], []).append(dict(r))
    changed = [r for rows in by_doc.values() for r in relabel(rows[0]["title"], rows) if (r["section"] or "", r["header"]) !=
               (before[r["idx"]][0] or "", before[r["idx"]][1])]
    renamed = [r for r in changed if (r["section"] or "") != (before[r["idx"]][0] or "")]
    print(f"{len(INDEX.rows)} passages: {len(renamed)} get another section name, {len(changed)} another search header")
    for r in renamed[:: max(1, len(renamed) // 12)]:
        print(f"  {r['chunk_id']}: {before[r['idx']][0][:50]!r} -> {r['section'][:60]!r}")
    if not write or not changed:
        return
    vecs = np.load(INDEX_DIR / "embeddings.npy").copy()
    vecs[[r["idx"] for r in changed]] = _embed_rows(changed, print)
    with db.engine().begin() as c:
        for r in changed:
            c.execute(db.chunks.update().where(db.chunks.c.idx == r["idx"]).values(section=r["section"], header=r["header"]))
    seed = sqlite3.connect(ROOT / "data" / "seed" / "knowledge.db")
    with seed:
        seed.executemany("UPDATE chunks SET section = ?, header = ? WHERE chunk_id = ?", [(r["section"], r["header"], r["chunk_id"]) for r in changed])
    seed.close()
    np.save(INDEX_DIR / "embeddings.npy", vecs.astype(np.float32))
    meta = json.loads((INDEX_DIR / "meta.json").read_text())
    names = "\n".join(r["header"] for r in changed)
    meta.update(version=hashlib.sha1(f"{meta['version']}{names}".encode()).hexdigest()[:10], built_at=db.now())
    (INDEX_DIR / "meta.json").write_text(json.dumps(meta))
    print("written: database, data/seed/knowledge.db, data/index")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    main(ap.parse_args().write)
