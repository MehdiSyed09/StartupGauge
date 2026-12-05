"""Build the knowledge base from corpus/manifest.json.

    python -m scripts.ingest --rebuild
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.ingest.pipeline import build  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true", help="rebuild everything from the manifest")
    ap.parse_args()
    t = time.time()
    stats = build(rebuild=True)
    print(f"\nDone in {time.time() - t:.0f}s: {stats}")
