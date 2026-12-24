"""One game per browser session: tokens are independent, and old sessions are dropped."""

import pytest
from fastapi.testclient import TestClient

from playground.server.app import create_app
from playground.server.sessions import IDLE_SECONDS, Sessions, valid_token
from tests.classic import CLASSIC
from tests.client import new_client


@pytest.fixture
def two():
    app = create_app(CLASSIC)
    return new_client(app), new_client(app)


def run(client, line, **extra):
    return client.post("/api/command", json={"line": line, **extra})


WIN = ("arpspoof -t 10.0.0.5 --mac aa:aa:aa:aa:aa:09 10.0.0.1", "wait")


def test_two_sessions_play_independently(two):
    a, b = two
    fresh = b.get("/api/state").json()
    for line in WIN:
        assert run(a, line).json()["status"] == "ok"
    assert a.get("/api/state").json()["snapshot"]["goal"]["met"] is True
    assert b.get("/api/state").json() == fresh


def test_resetting_one_session_leaves_the_other(two):
    a, b = two
    mine = b.post("/api/reset").json()["game"]
    run(b, "ip addr", game=mine)
    before = b.get("/api/state").json()
    for _ in range(3):
        a.post("/api/reset")
    assert b.get("/api/state").json() == before
    assert run(b, "ip addr", game=mine).status_code == 200


def test_a_stale_page_of_the_same_session_gets_409():
    app = create_app(CLASSIC)
    page, copy = new_client(app, "t" * 20), new_client(app, "t" * 20)
    old = page.post("/api/reset").json()["game"]
    copy.post("/api/reset")
    assert run(page, "ip addr", game=old).status_code == 409


@pytest.mark.parametrize("token", [None, "", "short", "x" * 65, "has spaces in the token", "semi;colon-in-the-token"])
def test_a_request_without_a_proper_token_is_refused(token):
    client = TestClient(create_app(CLASSIC), headers={} if token is None else {"X-Session": token})
    assert client.get("/api/state").status_code == 400
    assert run(client, "ip addr").status_code == 400
    assert client.get("/api/levels").status_code == 200  # the menus need no session


def test_token_must_match_as_a_whole():
    assert valid_token("a" * 16) and not valid_token("a" * 16 + "\n")


def test_idle_sessions_are_dropped():
    clock = [0.0]
    s = Sessions(lambda token: [token], now=lambda: clock[0])
    a, b = s.get("a"), s.get("b")
    clock[0] = IDLE_SECONDS
    assert s.get("a") is a  # used just in time
    clock[0] += 1
    s.get("c")
    assert "a" in s and "b" not in s
    assert s.get("b") is not b  # coming back starts a new game


def test_the_number_of_sessions_is_capped():
    s = Sessions(lambda token: [token], limit=2)
    a = s.get("a")
    s.get("b")
    s.get("a")
    s.get("c")  # b was used longest ago
    assert len(s) == 2 and "b" not in s and s.get("a") is a


def test_a_page_whose_session_was_dropped_is_told():
    app = create_app(CLASSIC)
    client = new_client(app)
    mine = client.post("/api/reset").json()["game"]
    app.state.sessions._games.clear()
    assert run(client, "ip addr", game=mine).status_code == 409
