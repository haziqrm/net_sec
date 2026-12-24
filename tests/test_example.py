"""Tests for the worked example: the level's walkthrough, played on a copy of its own."""

from dataclasses import replace

import pytest

from playground.server.view import build_example
from tests.classic import CLASSIC as LEVEL, classic_client


@pytest.fixture
def client():
    return classic_client()


def test_worked_example_is_there_only_when_the_level_has_one(client):
    assert client.post("/api/example").status_code == 200
    without = classic_client(replace(LEVEL, walkthrough=()))
    assert without.post("/api/example").status_code == 404
    assert without.get("/api/state").json()["snapshot"]["level"]["has_example"] is False


def test_walkthrough_wins():
    r = build_example(LEVEL)
    assert r["goal_met"] is True
    assert [f["line"] for f in r["frames"]] == [s.line for s in LEVEL.walkthrough]
    assert all(f["status"] == "ok" and f["caption"] for f in r["frames"])
    assert r["frames"][-1]["snapshot"]["captured_count"] == 1


def test_walkthrough_discovery_steps_say_what_you_now_know():
    frames = {f["line"]: f for f in build_example(LEVEL)["frames"]}
    assert frames["ip addr"]["result"] == "Now you know your own address."
    assert "gateway" in frames["arp-scan -l"]["result"] and "victim" in frames["arp-scan -l"]["result"]
    assert all("result" in f for f in frames.values())


def test_walkthrough_steps_have_titles_and_spotlights():
    frames = build_example(LEVEL)["frames"]
    assert all(f["title"] and f["spot"] for f in frames)
    assert len({f["title"] for f in frames}) == len(frames)


def test_walkthrough_spoof_step_explains_the_command():
    spoof = next(f for f in build_example(LEVEL)["frames"] if f["line"].startswith("arpspoof"))
    parts = [n["part"] for n in spoof["notes"]]
    assert all(part in spoof["line"] for part in parts) and len(parts) == 3
    assert spoof["packet_label"] == "I am 10.0.0.1, really ..:09"
    assert "arp:victim" in spoof["spot"]
    # The victim's table changes from the gateway's MAC to yours.
    assert any(c["host"] == "victim" and c["ip"] == "10.0.0.1" for c in spoof["changes"])


def test_walkthrough_waits_say_where_the_login_goes():
    waits = [f for f in build_example(LEVEL)["frames"] if f["line"] == "wait"]
    assert [w["packet_label"] for w in waits] == ["login: goes to the gateway", "login: goes to the attacker"]


def test_walkthrough_first_wait_is_delivered_then_intercepted():
    frames = build_example(LEVEL)["frames"]
    waits = [f for f in frames if f["line"] == "wait"]
    assert [a["outcome"] for a in waits[0]["animations"]] == ["delivered"]
    assert [a["outcome"] for a in waits[1]["animations"]] == ["kept"]


def test_example_endpoint_does_not_touch_the_live_game(client):
    client.post("/api/command", json={"line": "ip addr"})
    client.post("/api/hint", json={"step": 1})
    before = client.get("/api/state").json()

    r = client.post("/api/example")
    assert r.status_code == 200
    body = r.json()
    assert body["goal_met"] is True
    assert len(body["frames"]) == len(LEVEL.walkthrough)

    assert client.get("/api/state").json() == before
    assert client.post("/api/command", json={"line": "tcpdump"}).json()["output"] == ["no packets captured"]
