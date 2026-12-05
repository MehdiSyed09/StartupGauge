"""Copy the knowledge base into PostgreSQL + pgvector (no re-embedding needed).

1. Start Postgres with pgvector, e.g.  docker compose up -d   (see docker-compose.yml)
2. python -m scripts.load_postgres
3. In .env set  VECTOR_STORE=postgres  and restart the server.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["VECTOR_STORE"] = "postgres"           # must be set before the app modules load

from sqlalchemy import create_engine, func, insert, select, text  # noqa: E402

from app.config import settings  # noqa: E402
from app.store import db  # noqa: E402

if __name__ == "__main__":
    data = Path(settings.data_dir)
    sqlite = create_engine(f"sqlite:///{data / 'startupgauge.db'}")
    vecs = np.load(data / "index" / "embeddings.npy")
    with sqlite.connect() as s:
        docs = [dict(r._mapping) for r in s.execute(text("SELECT * FROM documents"))]
        rows = [dict(r._mapping) for r in s.execute(text("SELECT * FROM chunks ORDER BY idx"))]
    for r in docs + rows:
        if isinstance(r.get("domains"), str):
            r["domains"] = json.loads(r["domains"])
    db.init_db()
    with db.engine().begin() as c:
        c.execute(db.chunks.delete())
        c.execute(db.documents.delete())
        c.execute(insert(db.documents), docs)
        for i in range(0, len(rows), 500):
            batch = [{**r, "embedding": vecs[r["idx"]].tolist()} for r in rows[i:i + 500]]
            c.execute(insert(db.chunks), batch)
            print(f"  {min(i + 500, len(rows))}/{len(rows)} passages")
    with db.engine().connect() as c:
        n = c.execute(select(func.count()).select_from(db.chunks)).scalar()
    print(f"Loaded {len(docs)} documents and {n} passages into Postgres (HNSW index built).")
    print("Now set VECTOR_STORE=postgres in .env and restart the server.")
