"""Instructor Mode on the server: off by default, never with the study, and it shares nothing with students."""

import json

import pytest

from playground.levels.registry import MODULES, PROFILES, levels_json, offered, playable
from playground.server.app import create_app
from playground.server.instructor import SETTING
from playground.server.sessions import MAX_SESSIONS
from tests.client import new_client
from tests.lecturer import BASE, ROUTES, Lecturer, play_everything

LEVELS = playable()
TOKEN = "session-token-for-tests"

STUDENT_ROUTES = {
    ("GET", "/"), ("GET", "/api/levels"), ("GET", "/api/state"), ("POST", "/api/command"), ("POST", "/api/event"),
    ("POST", "/api/example"), ("POST", "/api/hint"), ("POST", "/api/reset"), ("POST", "/api/session"),
}


def routes(app):
    """Every route that takes a request, as (method, path); the static files are a mount."""
    return {(m, r.path) for r in all_routes(app) for m in getattr(r, "methods", None) or () if m != "HEAD"}


def all_routes(app):
    """The app's routes, those of an included router one by one."""
    for r in app.routes:
        inner = getattr(r, "original_router", None)
        yield from (inner.routes if inner is not None else (r,))


# ----- the flag ----------------------------------------------------------------------

@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("setting", [None, "", "0"])
def test_it_is_off_unless_asked_for(monkeypatch, setting, profile):
    monkeypatch.delenv(SETTING, raising=False)
    if setting is not None:
        monkeypatch.setenv(SETTING, setting)
    app = create_app(profile=profile)
    client = new_client(app)
    assert routes(app) == STUDENT_ROUTES
    assert client.get("/api/levels").content == json.dumps(
        levels_json(offered(profile)), ensure_ascii=False, separators=(",", ":")).encode()
    for method, path in ROUTES:
        refused, unknown = client.request(method, BASE + path, json={}), client.request(method, "/api/no-such-thing", json={})
        assert refused.status_code == unknown.status_code == 404 and refused.content == unknown.content


def test_the_setting_adds_the_routes_and_one_key(monkeypatch):
    monkeypatch.setenv(SETTING, "1")
    app = create_app(profile="full")
    assert routes(app) == STUDENT_ROUTES | {(m, BASE + path) for m, path in ROUTES}
    assert new_client(app).get("/api/levels").json() == {**levels_json(), "instructor": True}


def test_it_stops_a_study_server_from_starting(monkeypatch):
    with pytest.raises(ValueError, match="cannot be used with the study profile"):
        create_app(profile="study", instructor=True)
    monkeypatch.setenv(SETTING, "1")
    monkeypatch.setenv("PLAYGROUND_PROFILE", "study")
    with pytest.raises(ValueError, match="cannot be used with the study profile"):
        create_app()


@pytest.mark.parametrize("setting", ["yes", "true", "1 "])
def test_a_misspelt_setting_stops_the_server_from_starting(monkeypatch, setting):
    monkeypatch.setenv(SETTING, setting)
    with pytest.raises(ValueError, match="unknown PLAYGROUND_INSTRUCTOR"):
        create_app()


# ----- the levels and a game -----------------------------------------------------------

def test_it_lists_every_level_that_is_built_and_no_other():
    listed = [lv for m in Lecturer().get("/levels")["modules"] for lv in m["levels"]]
    assert [lv["id"] for lv in listed] == list(LEVELS) and {lv["status"] for lv in listed} == {"available"}
    assert len(listed) == sum(e.level is not None for m in MODULES for e in m.levels)


@pytest.mark.parametrize("level_id", LEVELS)
def test_a_level_plays_as_it_does_for_a_student(level_id):
    teacher, student = Lecturer(), new_client(create_app(profile="full"))
    student.post("/api/reset", json={"level": level_id})
    mine = teacher.open(level_id)
    assert mine["snapshot"] == student.get("/api/state").json()["snapshot"] == teacher.get("/state")["snapshot"]
    assert (mine["level"], mine["edited"], mine["edits"], mine["notice"]) == (level_id, False, [], None)
    for line in (*LEVELS[level_id].solution, "explain", "nonsense"):
        r, theirs = teacher.run(line), student.post("/api/command", json={"line": line}).json()
        assert {k: r[k] for k in theirs} == theirs
    assert r["snapshot"]["goal"]["met"]


def test_a_reset_starts_the_same_level_again_and_the_old_page_is_told():
    t = Lecturer()
    first = t.open("arp-2")
    t.run("traceroute 203.0.113.7")
    again = t.post("/reset")
    assert again["level"] == "arp-2" and again["snapshot"] == first["snapshot"]
    assert again["game"] != first["game"]
    t.post("/command", 409, line="help", game=first["game"])
    t.post("/command", line="help", game=again["game"])


def test_bad_requests_are_refused():
    t = Lecturer()
    t.post("/reset", 422, level="tcp-4")
    t.post("/reset", 422, level="arp-99")
    t.post("/command", 422, line="x" * 201)
    assert t.client.get(f"{BASE}/state", headers={"X-Session": "short"}).status_code == 400


@pytest.mark.parametrize("level_id", LEVELS)
def test_addresses_are_hidden_until_they_are_asked_for(level_id):
    t = Lecturer()
    hidden = t.open(level_id)["snapshot"]
    shown = t.get("/state", reveal=True)["snapshot"]
    hosts = t.game.session.network.hosts
    unknown = {name for name in hosts if name not in t.game.session.discovered}
    assert {h["name"] for h in hidden["hosts"] if h["ip"] == "?"} == unknown & {h["name"] for h in hidden["hosts"]}
    assert "?" not in [h["ip"] for h in shown["hosts"]] and all(h["known"] for h in shown["hosts"])
    assert t.get("/state")["snapshot"] == hidden  # asking changes nothing


# ----- nothing is shared with the students ------------------------------------------------

def test_the_same_token_has_two_games():
    app = create_app(instructor=True, profile="full")
    student, t = new_client(app, TOKEN), Lecturer(app, token=TOKEN)
    student.post("/api/reset", json={"level": "arp-1"})
    before = student.get("/api/state").content
    play_everything(t, "arp-6")
    t.open("tcp-1")
    assert student.get("/api/state").content == before
    student.post("/api/command", json={"line": "ping 10.0.0.1"})
    assert t.get("/state")["level"] == "tcp-1" and t.game.session.history == ()


def test_lecturers_push_no_student_out():
    app = create_app(instructor=True, profile="full")
    new_client(app, TOKEN).get("/api/state")
    for n in range(MAX_SESSIONS + 1):
        app.state.instructor_sessions.get(f"lecturer-token-{n:04}")
    assert TOKEN in app.state.sessions and len(app.state.sessions) == 1
    assert len(app.state.instructor_sessions) == MAX_SESSIONS
