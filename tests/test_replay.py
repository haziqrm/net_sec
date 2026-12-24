"""Tests for the defended replay: the student's winning lines re-run with a static ARP entry."""

from dataclasses import replace

import pytest

from playground.engine.scenarios import ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, VICTIM_IP
from playground.levels.arp_level1 import ARP_LEVEL_1 as LEVEL
from playground.server.app import create_app
from playground.server.view import build_replay, winning_lines
from tests.client import new_client

SPOOF = f"arpspoof -t {VICTIM_IP} --mac {ATTACKER_MAC} {GATEWAY_IP}"
BAD_SPOOF = f"arpspoof -t {VICTIM_IP} --mac zz {GATEWAY_IP}"


def victim_row(snap):
    victim = next(h for h in snap["hosts"] if h["name"] == "victim")
    return next(r for r in victim["arp"] if r["ip"] == GATEWAY_IP)


# ----- choosing the lines --------------------------------------------------

def test_winning_lines_keep_only_clean_state_changes_until_the_goal():
    history = ("ip addr", "nmap", BAD_SPOOF, "wait", SPOOF, "show-arp victim", "wait", "wait", "tcpdump")
    assert winning_lines(LEVEL, history) == ["wait", SPOOF, "wait"]


def test_winning_lines_empty_when_history_never_wins():
    assert winning_lines(LEVEL, ("ip addr", SPOOF)) == []
    assert winning_lines(LEVEL, ()) == []


def test_replay_uses_students_lines_when_they_won():
    r = build_replay(LEVEL, ("ip addr", SPOOF, "wait"))
    assert r["source"] == "yours"
    assert r["lines"] == [SPOOF, "wait", "tcpdump"]


def test_replay_falls_back_to_recorded_solution():
    r = build_replay(LEVEL, ("ip addr",))
    assert r["source"] == "recorded"
    assert r["lines"] == [SPOOF, "wait", "tcpdump"]


# ----- what the replay shows -----------------------------------------------

def test_replay_shows_the_defence_blocking_the_attack():
    r = build_replay(LEVEL, (SPOOF, "wait"))
    assert r["goal_met"] is False
    assert r["start"]["defence"] is True
    assert victim_row(r["start"]) == {
        "ip": GATEWAY_IP, "mac": GATEWAY_MAC, "owner": "gateway", "locked": True, "changed": False,
    }

    spoof, wait, tcpdump = r["frames"]
    assert spoof["line"] == SPOOF
    assert spoof["animations"][0]["outcome"] == "rejected"
    assert spoof["changes"] == []
    assert [s["check"] for s in spoof["events"][1]["trace"]] == [
        "packet is an ARP reply (op=2)",
        f"{GATEWAY_IP} has a static (locked) entry",
        f"claimed MAC {ATTACKER_MAC} equals locked MAC {GATEWAY_MAC}",
        "decision",
    ]
    assert spoof["events"][1]["trace"][-1]["result"] == "REJECT"

    assert wait["animations"][0]["to"] == "gateway"
    assert wait["animations"][0]["outcome"] == "delivered"
    assert tcpdump["output"] == ["no packets captured"]
    assert all(f["snapshot"]["defence"] is True for f in r["frames"])
    assert "static" in r["summary"] and "rejected" in r["summary"]


# ----- through the API -----------------------------------------------------

@pytest.fixture
def client():
    return new_client()


def test_replay_endpoint_does_not_touch_the_live_game(client):
    client.post("/api/command", json={"line": SPOOF})
    client.post("/api/command", json={"line": "wait"})
    before = client.get("/api/state").json()["snapshot"]

    r = client.post("/api/replay")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "yours" and body["goal_met"] is False

    after = client.get("/api/state").json()["snapshot"]
    assert after == before
    assert after["goal"]["met"] is True
    assert client.post("/api/command", json={"line": "tcpdump"}).json()["output"] != [
        "no packets captured"
    ]


def test_replay_is_refused_until_the_level_is_won(client):
    for body in (None, {"mode": "defended"}):
        r = client.post("/api/replay", json=body) if body else client.post("/api/replay")
        assert r.status_code == 403 and "arpspoof" not in r.text
    client.post("/api/command", json={"line": SPOOF})
    assert client.post("/api/replay").status_code == 403  # poisoned, but nothing captured yet
    client.post("/api/command", json={"line": "wait"})
    assert client.post("/api/replay").status_code == 200
    client.post("/api/reset")
    assert client.post("/api/replay").status_code == 403


def test_worked_example_is_there_only_when_the_level_has_one(client):
    assert client.post("/api/replay", json={"mode": "example"}).status_code == 200
    without = new_client(create_app(replace(LEVEL, walkthrough=())))
    assert without.post("/api/replay", json={"mode": "example"}).status_code == 404
    assert without.get("/api/state").json()["snapshot"]["level"]["has_example"] is False


# ----- the worked example ----------------------------------------------------

def test_walkthrough_wins_on_an_undefended_copy():
    from playground.server.view import build_example
    r = build_example(LEVEL)
    assert r["mode"] == "example" and r["source"] == "walkthrough"
    assert r["goal_met"] is True
    assert [f["line"] for f in r["frames"]] == [s.line for s in LEVEL.walkthrough]
    assert all(f["status"] == "ok" and f["caption"] for f in r["frames"])
    assert r["frames"][-1]["snapshot"]["captured_count"] == 1
    assert r["start"]["defence"] is False


def test_walkthrough_discovery_steps_say_what_you_now_know():
    from playground.server.view import build_example
    frames = {f["line"]: f for f in build_example(LEVEL)["frames"]}
    assert frames["ip addr"]["result"] == "Now you know your own address."
    assert "gateway" in frames["arp-scan -l"]["result"] and "victim" in frames["arp-scan -l"]["result"]
    assert all("result" in f for f in frames.values())


def test_walkthrough_steps_have_titles_and_spotlights():
    from playground.server.view import build_example
    frames = build_example(LEVEL)["frames"]
    assert all(f["title"] and f["spot"] for f in frames)
    assert len({f["title"] for f in frames}) == len(frames)


def test_walkthrough_spoof_step_explains_the_command():
    from playground.server.view import build_example
    spoof = next(f for f in build_example(LEVEL)["frames"] if f["line"].startswith("arpspoof"))
    parts = [n["part"] for n in spoof["notes"]]
    assert all(part in spoof["line"] for part in parts) and len(parts) == 3
    assert spoof["packet_label"] == "I am 10.0.0.1, really ..:09"
    assert "arp:victim" in spoof["spot"]
    # The victim's table changes from the gateway's MAC to yours.
    assert any(c["host"] == "victim" and c["ip"] == "10.0.0.1" for c in spoof["changes"])


def test_walkthrough_waits_say_where_the_login_goes():
    from playground.server.view import build_example
    waits = [f for f in build_example(LEVEL)["frames"] if f["line"] == "wait"]
    assert [w["packet_label"] for w in waits] == ["login: goes to the gateway", "login: goes to the attacker"]


def test_walkthrough_first_wait_is_delivered_then_intercepted():
    from playground.server.view import build_example
    frames = build_example(LEVEL)["frames"]
    waits = [f for f in frames if f["line"] == "wait"]
    assert [a["outcome"] for a in waits[0]["animations"]] == ["delivered"]
    assert [a["outcome"] for a in waits[1]["animations"]] == ["intercepted"]


def test_default_replay_reports_its_mode():
    assert build_replay(LEVEL, ())["mode"] == "defended"


def test_example_endpoint_does_not_touch_the_live_game(client):
    client.post("/api/command", json={"line": "ip addr"})
    client.post("/api/hint", json={"step": 1})
    before = client.get("/api/state").json()

    r = client.post("/api/replay", json={"mode": "example"})
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "example" and body["goal_met"] is True
    assert len(body["frames"]) == len(LEVEL.walkthrough)

    assert client.get("/api/state").json() == before
    assert client.post("/api/command", json={"line": "tcpdump"}).json()["output"] == ["no packets captured"]


def test_replay_with_no_body_or_defended_mode_is_unchanged(client):
    client.post("/api/command", json={"line": SPOOF})
    client.post("/api/command", json={"line": "wait"})
    plain = client.post("/api/replay").json()
    assert plain["mode"] == "defended" and plain["source"] == "yours"
    assert client.post("/api/replay", json={"mode": "defended"}).json() == plain


@pytest.mark.parametrize("body", [{"mode": "attack"}, {"mode": 1}])
def test_replay_rejects_an_unknown_mode(client, body):
    assert client.post("/api/replay", json=body).status_code == 422
