"""A fault nobody foresaw: the reader gets a plain message and a reference, never a stack trace."""
from fastapi.testclient import TestClient

from app.main import app


@app.get("/api/_boom_for_the_test")
async def boom():
    raise RuntimeError("secret detail")


app.router.routes.insert(0, app.router.routes.pop())          # before the catch-all route of the web page
client = TestClient(app, raise_server_exceptions=False)       # not started: no models, no index


def test_a_crash_is_a_plain_message():
    r = client.get("/api/_boom_for_the_test")
    assert r.status_code == 500 and "Reference:" in r.json()["detail"] and "secret" not in r.text


def test_an_unknown_api_address_is_a_404():
    r = client.get("/api/no-such-thing")
    assert r.status_code == 404 and r.json()["detail"]
