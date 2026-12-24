"""Tests for the browser view layer: snapshot, changes, animation inference, feedback."""

import json

import pytest

from playground.engine.scenarios import (
    ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, VICTIM_IP, VICTIM_MAC,
)
from tests.classic import CLASSIC as LEVEL, LOCKED, LOGIN_PAYLOAD
from playground.server.view import INTERCEPT_LABEL, NOTHING_CHANGED, run_line, snapshot

SPOOF = f"arpspoof -t {VICTIM_IP} --mac {ATTACKER_MAC} {GATEWAY_IP}"


def play(*lines, level=LEVEL):
    """Run lines on a fresh session; return the final session and the last response."""
    s = level.new_session()
    resp = None
    for line in lines:
        s, resp = run_line(level, s, line)
    return s, resp


def links(snap):
    return {l["id"]: l for l in snap["links"]}


def victim_row(snap, ip=GATEWAY_IP):
    victim = next(h for h in snap["hosts"] if h["name"] == "victim")
    return next(r for r in victim["arp"] if r["ip"] == ip)


# ----- animation src/dst inference: one test per case ----------------------

def test_infer_arpspoof_accepted():
    _, r = play(SPOOF)
    assert r["animations"] == [{
        "from": "attacker", "to": "victim", "kind": "arp", "outcome": "accepted",
        "label": f"{GATEWAY_IP} is at {ATTACKER_MAC}", "path": ["attacker", "junction", "victim"],
    }]
    assert [(e["kind"], e["src"], e["dst"]) for e in r["events"]] == [
        ("sent", "attacker", "victim"), ("accepted", "attacker", "victim"),
    ]


def test_infer_arpspoof_rejected():
    _, r = play(SPOOF, level=LOCKED)
    assert r["animations"] == [{
        "from": "attacker", "to": "victim", "kind": "arp", "outcome": "rejected",
        "label": f"{GATEWAY_IP} is at {ATTACKER_MAC}", "path": ["attacker", "junction", "victim"],
    }]
    assert [(e["kind"], e["src"], e["dst"]) for e in r["events"]] == [
        ("sent", "attacker", "victim"), ("rejected", "attacker", "victim"),
    ]
    assert r["events"][1]["trace"][-1] == {"check": "decision", "result": "REJECT"}


def test_infer_wait_normal():
    _, r = play("wait")
    assert r["animations"] == [{
        "from": "victim", "to": "gateway", "kind": "traffic", "outcome": "delivered",
        "label": LOGIN_PAYLOAD, "path": ["victim", "junction", "gateway"],
    }]
    assert [(e["kind"], e["src"], e["dst"]) for e in r["events"]] == [
        ("delivered", "victim", "gateway"),
    ]


def test_infer_wait_intercepted():
    _, r = play(SPOOF, "wait")
    assert r["animations"] == [{
        "from": "victim", "to": "attacker", "kind": "traffic", "outcome": "kept",
        "label": LOGIN_PAYLOAD, "path": ["victim", "junction", "attacker"],
    }]
    assert [(e["kind"], e["src"], e["dst"]) for e in r["events"]] == [
        ("intercepted", "victim", "attacker"),
    ]


def test_infer_spoof_against_gateway_goes_to_gateway():
    _, r = play(f"arpspoof -t {GATEWAY_IP} --mac {ATTACKER_MAC} {VICTIM_IP}")
    assert (r["animations"][0]["from"], r["animations"][0]["to"]) == ("attacker", "gateway")


# ----- snapshot ------------------------------------------------------------

def test_start_snapshot():
    snap = snapshot(LEVEL.new_session(), LEVEL)
    json.dumps(snap)  # must be plain JSON
    assert {h["name"] for h in snap["hosts"]} == {"victim", "gateway", "attacker"}
    assert victim_row(snap) == {
        "ip": GATEWAY_IP, "mac": GATEWAY_MAC, "owner": "gateway", "wrong": False, "locked": False, "changed": False,
    }
    assert {k: l["state"] for k, l in links(snap).items()} == {
        "victim-junction": "normal", "junction-gateway": "normal", "junction-attacker": "idle",
    }
    assert snap["goal"] == {
        "text": LEVEL.goal_text, "met": False,
        "steps": [{"text": s.text, "met": False} for s in LEVEL.goal_steps],
    }
    assert snap["teaching_view"] is True and snap["captured_count"] == 0


def test_topology_describes_the_map():
    snap = snapshot(LEVEL.new_session(), LEVEL)
    topo = snap["topology"]
    assert [h["id"] for h in topo["hosts"]] == ["victim", "gateway", "attacker"]
    assert set(topo["hosts"][0]) == {"id", "name", "role", "ip", "mac", "icon", "x", "y", "show_table"}
    assert {h["id"]: (h["x"], h["y"]) for h in topo["hosts"]} == dict(LEVEL.layout)
    assert {h["id"] for h in topo["hosts"] if h["show_table"]} == {"victim", "gateway"}
    # Every cable ends at a host or a junction, and has a state.
    points = {h["id"] for h in topo["hosts"]} | {j["id"] for j in topo["junctions"]}
    assert all({l["a"], l["b"]} <= points for l in topo["links"])
    assert [l["id"] for l in topo["links"]] == [l["id"] for l in snap["links"]]
    assert snap["player"] == "attacker"


def test_spoof_marks_changed_row_and_poisoned_link():
    _, r = play(SPOOF)
    snap = r["snapshot"]
    assert victim_row(snap) == {
        "ip": GATEWAY_IP, "mac": ATTACKER_MAC, "owner": "attacker", "wrong": True, "locked": False, "changed": True,
    }
    assert r["changes"] == [
        {"host": "victim", "ip": GATEWAY_IP, "from": GATEWAY_MAC, "to": ATTACKER_MAC},
    ]
    assert {k: l["state"] for k, l in links(snap).items()} == {
        "victim-junction": "poisoned", "junction-gateway": "bypassed", "junction-attacker": "poisoned",
    }
    assert snap["status"] == {"state": "poisoned", "text": "Victim poisoned, its gateway traffic now comes to you"}
    assert [s["met"] for s in snap["goal"]["steps"]] == [True, False]


def test_changed_flag_only_lasts_one_command():
    _, r = play(SPOOF, "ip addr")
    assert victim_row(r["snapshot"])["changed"] is False


def test_intercept_snapshot():
    _, r = play(SPOOF, "wait")
    snap = r["snapshot"]
    assert links(snap) == {
        "victim-junction": {"id": "victim-junction", "state": "intercepted", "label": None},
        "junction-gateway": {"id": "junction-gateway", "state": "bypassed", "label": "bypassed"},
        "junction-attacker": {"id": "junction-attacker", "state": "intercepted", "label": INTERCEPT_LABEL},
    }
    assert snap["status"] == {"state": "goal", "text": "Goal reached, victim's traffic captured, not forwarded"}
    assert snap["captured_count"] == 1 and snap["goal"]["met"] is True
    assert r["feedback"]["level"] == "success" and "Goal complete" in r["feedback"]["message"]


def test_the_defence_is_shown_from_the_level_data():
    snap = snapshot(LOCKED.new_session(), LOCKED)
    assert victim_row(snap)["locked"] is True
    assert snap["status"] == {"state": "defended", "text": LOCKED.defence.status}
    assert snap["level"]["defence"] == {
        "name": LOCKED.defence.name, "line": LOCKED.defence.line, "label": "prevent"}
    assert snapshot(LEVEL.new_session(), LEVEL)["level"]["defence"] is None


# ----- feedback ------------------------------------------------------------

@pytest.mark.parametrize("line", ["ip addr", "arp-scan -l", "tcpdump", "show-arp victim", "help"])
def test_read_only_commands_say_nothing_changed(line):
    _, r = play(line)
    assert r["status"] == "ok" and r["changes"] == [] and r["animations"] == []
    assert r["feedback"]["changed"] is False
    assert NOTHING_CHANGED in r["feedback"]["hint"]


@pytest.mark.parametrize(
    "line, status, hint_part",
    [
        ("nmap 10.0.0.1", "unknown", "Nothing changed"),
        ("ip", "usage", "Nothing changed"),
        (f"arpspoof -t {VICTIM_IP} --mac zz:zz {GATEWAY_IP}", "error", "six pairs"),
        (f"arpspoof -t 10.0.0.77 --mac {ATTACKER_MAC} {GATEWAY_IP}", "error", "arp-scan -l"),
        ("show-arp bob", "error", "victim, gateway, attacker"),
        ('ip "addr', "parse", "Nothing changed"),
    ],
)
def test_error_feedback(line, status, hint_part):
    _, r = play(line)
    assert r["status"] == status
    assert r["feedback"]["level"] == "error"
    assert hint_part in r["feedback"]["hint"]
    assert r["changes"] == [] and r["animations"] == [] and r["events"] == []


def test_a_refused_command_names_the_ones_there_are_and_a_wrong_shape_shows_the_template():
    for line in ("nmap", "arp-reply --to a --claim b"):
        message = play(line)[1]["feedback"]["message"]
        assert "You can use: help, " in message and "arpspoof" in message and "tcpdump" in message
    assert play("ip")[1]["feedback"]["message"] == "ip is written like this: ip addr"


def test_empty_line():
    _, r = play("   ")
    assert r["status"] == "empty" and r["output"] == []


def test_exit_is_explained_and_marker_hidden():
    _, r = play("exit")
    assert r["output"] == [] and "Reset" in r["feedback"]["message"]


@pytest.mark.parametrize(
    "line, hint_part",
    [
        (f"arpspoof -t {VICTIM_IP} --mac {VICTIM_MAC} {GATEWAY_IP}", "not yours"),
        (f"arpspoof -t {VICTIM_IP} --mac aa:aa:aa:aa:aa:99 {GATEWAY_IP}", "dropped"),
        (f"arpspoof -t {GATEWAY_IP} --mac {ATTACKER_MAC} {VICTIM_IP}", "poison the victim"),
    ],
)
def test_spoof_mistakes_get_hints(line, hint_part):
    _, r = play(line)
    assert r["feedback"]["level"] == "warn"
    assert hint_part in r["feedback"]["hint"]


def test_spoof_with_real_mac_changes_nothing():
    _, r = play(f"arpspoof -t {VICTIM_IP} --mac {GATEWAY_MAC} {GATEWAY_IP}")
    assert r["changes"] == [] and NOTHING_CHANGED in r["feedback"]["hint"]


def test_rejected_spoof_feedback():
    _, r = play(SPOOF, level=LOCKED)
    assert r["feedback"]["level"] == "warn" and "locked" in r["feedback"]["message"]
    assert r["changes"] == []


def test_wait_before_poisoning_explains_why():
    _, r = play("wait")
    assert r["feedback"]["message"] == (
        "The victim's traffic went to the real gateway. You captured nothing. Redirect it first.")


def test_wait_to_unowned_mac_is_dropped_with_no_animation():
    _, r = play(f"arpspoof -t {VICTIM_IP} --mac aa:aa:aa:aa:aa:99 {GATEWAY_IP}", "wait")
    assert r["events"][0]["kind"] == "dropped" and r["animations"] == []
    assert r["feedback"]["level"] == "warn"


def test_every_response_is_json():
    s = LEVEL.new_session()
    for line in [*LEVEL.solution, "nmap", "", "exit", "explain"]:
        s, r = run_line(LEVEL, s, line)
        json.dumps(r)
