"""Faults that are hard to see by clicking: damaged copies, oversized files, formulas in exports, lost background work."""
import asyncio
import io
import sqlite3
import zipfile
from contextlib import closing

import numpy as np
import pytest
from sqlalchemy import create_engine

from app import orgkb
from app.background import run_later
from app.config import settings
from app.security import RateLimiter, plain_cell
from app.store import backup, db


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    with closing(sqlite3.connect(tmp_path / "startupgauge.db", isolation_level=None)) as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("CREATE TABLE users (id TEXT)")
        c.execute("INSERT INTO users VALUES ('first')")
    return tmp_path


def names(path):
    with closing(sqlite3.connect(path)) as c:
        return [r[0] for r in c.execute("SELECT id FROM users")]


def test_a_copy_is_made_once_a_day_and_can_be_put_back(home, monkeypatch):
    copy = backup.back_up()
    assert copy and names(copy) == ["first"] and backup.back_up() is None
    assert [f.name for f in (home / "backups").iterdir()] == [copy.name]
    with closing(sqlite3.connect(home / "startupgauge.db", isolation_level=None)) as c:
        c.execute("DELETE FROM users")
    monkeypatch.setattr(backup.db, "engine", lambda: create_engine("sqlite://"))
    kept = backup.put_back(copy)
    assert names(home / "startupgauge.db") == ["first"] and names(kept) == []


def test_old_copies_are_removed_and_a_damaged_one_is_refused(home):
    (home / "backups").mkdir()
    for i in range(backup.KEEP + 3):
        (home / "backups" / f"startupgauge_2026010{i}_000000.db").write_bytes(b"not a database")
    backup.back_up(force=True)
    assert len(backup.copies()) == backup.KEEP
    with pytest.raises(ValueError):
        backup.put_back(backup.copies()[-1])
    assert names(home / "startupgauge.db") == ["first"]


def test_a_damaged_database_never_replaces_a_good_copy(home):
    good = backup.back_up()
    (home / "startupgauge.db").write_bytes(b"x" * 9000)
    try:
        assert backup.back_up(force=True) is None
    except sqlite3.DatabaseError:
        pass
    assert backup.copies() == [good]


def test_formulas_stay_text_in_a_spreadsheet():
    assert plain_cell('=HYPERLINK("http://x")').startswith("'=") and plain_cell("-5+2").startswith("'")
    assert plain_cell("What is GST?") == "What is GST?" and plain_cell(-0.4) == -0.4


def test_a_word_file_that_unpacks_to_too_much_is_refused(monkeypatch):
    monkeypatch.setattr(orgkb, "MOST_WORD_TEXT", 1000)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "<w:p>" + " " * 5000 + "</w:p>")
    with pytest.raises(ValueError, match="too large"):
        orgkb._docx_pages(buf.getvalue())


def test_a_file_deleted_during_a_search_does_not_come_back(monkeypatch):
    class Row:
        id = chunk_no = page_start = page_end = 1
        file_id, title, section, header, text = "f", "t", "", "h", "secret"
        embedding = np.zeros(384, dtype=np.float32).tobytes()

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, *_):
            orgkb.invalidate("ws-test")              # the file is deleted while its passages are being read
            return self

        def all(self):
            return [Row()]
    monkeypatch.setattr(db, "engine", lambda: type("E", (), {"connect": lambda self: Connection()})())
    orgkb._load("ws-test")
    assert "ws-test" not in orgkb._cache


def test_background_work_is_kept_and_its_error_is_shown(capsys):
    async def main():
        async def fails():
            raise RuntimeError("no disk")
        run_later(fails(), "demo")
        await asyncio.sleep(0.05)
    asyncio.run(main())
    assert "'demo' failed: RuntimeError: no disk" in capsys.readouterr().out


def test_the_rate_limiter_forgets_people_who_left():
    lim = RateLimiter()
    for i in range(5001):
        lim.hits[f"old{i}"].append(1.0)
    lim.check("new", 5, 60, "slow down")
    assert len(lim.hits) == 1


def test_chats_from_before_get_their_organization(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    db.metadata.create_all(eng)
    with eng.begin() as c:
        for q in ("INSERT INTO conversations (id, user_id) VALUES ('a', 'u'), ('b', 'u')",
                  "INSERT INTO messages (conversation_id, role, request_id) VALUES ('a', 'user', 'r1'), ('b', 'user', 'r2')",
                  "INSERT INTO query_log (request_id, workspace_id) VALUES ('r1', 'org1'), ('r2', NULL)"):
            c.exec_driver_sql(q)
    db._place_old_chats(eng)
    with eng.connect() as c:
        assert c.exec_driver_sql("SELECT id, workspace_id FROM conversations ORDER BY id").all() == [("a", "org1"), ("b", None)]


def test_only_so_many_heavy_jobs_run_at_once():
    import threading
    import time

    from app.background import AT_ONCE, heavy
    now, most, lock = [0], [0], threading.Lock()

    def job(i):
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
        time.sleep(0.01)
        with lock:
            now[0] -= 1
        return i

    async def main():
        return await asyncio.gather(*(heavy(job, i) for i in range(12)))
    assert asyncio.run(main()) == list(range(12)) and most[0] <= AT_ONCE


def test_an_earlier_question_finishes_before_a_later_one():
    import time

    from app.background import arrived, heavy
    finished = []

    async def question(i):
        arrived.set(float(i))
        for _ in range(3):
            await heavy(time.sleep, 0.005)
        finished.append(i)

    async def main():
        cancelled = asyncio.create_task(question(99))
        rest = [asyncio.create_task(question(i)) for i in range(8)]
        await asyncio.sleep(0.002)
        cancelled.cancel()                                # someone who gives up must not block the line
        await asyncio.wait_for(asyncio.gather(*rest), 5)
    asyncio.run(main())
    assert sorted(finished) == list(range(8)) and set(finished[:3]) <= {0, 1, 2, 3} and set(finished[-2:]) <= {5, 6, 7}
