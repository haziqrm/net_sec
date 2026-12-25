"""TCP Level 1, The Half-Open Door, played through the page's own calls."""

import json
import re
from dataclasses import replace

import pytest

from playground.levels.level import GoalStep
from playground.levels.tcp_level1 import TCP_LEVEL_1 as LEVEL
from playground.logging.store import EventLog
from playground.server.app import create_app
from playground.server.view import run_line, snapshot
from tests.client import new_client

SERVER = "203.0.113.7"
FLOOD, WAIT = LEVEL.solution


def play(*lines, level=LEVEL):
    s, out = level.new_session(), []
    for line in lines:
        s, r = run_line(level, s, line)
        out.append(r)
    return out


def won(response):
    return response["snapshot"]["goal"]["met"]


# ----- winning, and not winning ------------------------------------------------------

def test_the_recorded_solution_wins_on_the_wait():
    assert LEVEL.solution == (f"send-syn --to {SERVER} --port 80 --count 12", "wait")
    flood, wait = play(*LEVEL.solution)
    assert not won(flood) and won(wait)
    assert wait["feedback"] == {
        "level": "success", "hint": None, "changed": False,
        "message": "The customer was refused: the server had no room for another half-open connection, so it did "
                   "not answer. Goal complete!"}


@pytest.mark.parametrize("lines", [
    ("wait",) * 6,
    (f"send-syn --to {SERVER} --port 80 --count 3", *("wait",) * 4),
    (f"send-syn --to {SERVER} --port 80 --count 7", "wait"),
    (f"send-syn --to {SERVER} --port 443 --count 12", "wait"),
    ("send-syn --to 203.0.113.30 --port 80 --count 12", "wait"),
    (FLOOD, f"connect --to {SERVER} --port 80"),              # you are refused, not the customer
    (f"connect --to {SERVER} --port 80", "wait"),
])
def test_anything_less_does_not(lines):
    out = play(*lines)
    assert not any(won(r) for r in out)
    if lines[-1] == "wait":
        assert out[-1]["snapshot"]["flows"][0]["state"] == "connected"


def test_eight_are_enough():
    assert won(play(f"send-syn --to {SERVER} --port 80 --count 8", "wait")[-1])


@pytest.mark.parametrize("reason, met", [("queue", True), ("closed", False), ("no_host", False)])
def test_only_a_full_queue_counts(reason, met):
    s = LEVEL.new_session()
    s = replace(s, network=s.network.with_timeout("customer").with_refusal("customer", reason))
    assert snapshot(s, LEVEL)["goal"]["met"] is met


def test_the_goal_stays_met_when_the_queue_empties_and_the_customer_gets_in():
    out = play(*LEVEL.solution, *("wait",) * 3)
    last = out[-1]["snapshot"]
    assert last["tcp"][0]["half_open"] == [] and last["tcp"][0]["connections"] == 1
    assert last["flows"] == [{"src": "customer", "dst": "server", "state": "connected", "reason": None}]
    assert [won(r) for r in out] == [False, True, True, True, True]
    assert {r["snapshot"]["status"]["text"] for r in out[1:]} == {"Goal reached: the server refused the customer"}
    assert ["Goal complete" in r["feedback"]["message"] for r in out] == [False, True, False, False, False]


def test_completion_is_logged_once_when_it_is_first_met(tmp_path):
    log = EventLog(tmp_path / "data" / "events.db")
    client = new_client(create_app(log=log, profile="full"))
    client.headers["X-Participant"] = "P001"
    client.post("/api/reset", json={"level": "tcp-1"})
    client.post("/api/hint", json={"step": 1})
    for line in (*LEVEL.solution, *("wait",) * 4):
        client.post("/api/command", json={"line": line})
    rows = [(row[4], row[3], json.loads(row[5])) for row in log.rows()]
    assert [e for e, _, _ in rows] == ["session_start", "level_start", "hint_open", "command", "command", "goal_step_met",
                                       "level_complete", *("command",) * 4]
    event, level_id, fields = rows[6]
    assert level_id == "tcp-1" and set(fields) == {"seconds", "commands", "hints"}
    assert (fields["commands"], fields["hints"]) == (2, 1)
    assert set(rows[3][2]) == {"line", "status", "outcome"}
    logged = re.sub(r"\d+(\.\d+){3}", "", json.dumps([f for e, _, f in rows if e != "level_complete"]))
    assert not re.search(r"\d{4}", logged)


# ----- what the player is told --------------------------------------------------------------

def test_the_start():
    snap = snapshot(LEVEL.new_session(), LEVEL)
    assert snap["level"]["title"] == "TCP Level 1: The Half-Open Door"
    assert snap["level"]["intro"]["text"].startswith(
        "The shop's web server (203.0.113.7) serves customers. Make it refuse the next customer.")
    assert [c["name"] for c in snap["level"]["commands"]] == ["help", "connect", "send-syn", "wait", "explain"]
    assert snap["level"]["briefing"] is None and snap["level"]["defence"] is None
    assert not snap["level"]["has_example"] and snap["monitor"] is None
    assert {h["name"]: (h["ip"], h["mac"], h["known"]) for h in snap["hosts"]} == {
        "customer": ("203.0.113.30", None, True), "server": (SERVER, None, True), "attacker": ("192.0.2.9", None, True)}
    assert snap["status"]["text"] == "The customer has not connected to the server yet"
    assert snap["tcp"][0]["half_open"] == [] and "?" not in json.dumps(snap["hosts"])


def test_commands_of_other_steps_are_not_there():
    for line, status in ((f"send-ack --to {SERVER} --port 80 --ack 1", "unknown"), ("ping 203.0.113.7", "not_allowed")):
        assert play(line)[0]["status"] == status


@pytest.mark.parametrize("source", ["random", "203.0.113.30"])
def test_claiming_a_source_is_neither_shown_nor_taken(source):
    template = "send-syn --to <ip> --port <n> [--count <n>]"
    shown = {c["name"]: c["template"] for c in snapshot(LEVEL.new_session(), LEVEL)["level"]["commands"]}
    assert shown["send-syn"] == template
    helped, tried = play("help send-syn", f"{FLOOD} --from {source}")
    assert helped["output"][0] == f"usage: {template}"
    assert (tried["status"], tried["output"]) == ("usage", [f"usage: {template}. There is no --from here."])
    assert tried["feedback"]["message"] == f"send-syn is written like this: {template}"
    assert tried["snapshot"]["tcp"][0]["half_open"] == [] and tried["snapshot"]["frames"] == []


def test_the_source_is_kept_but_not_sent():
    assert (LEVEL.tier, LEVEL.source) == ("course", "Textbook p258")
    assert "p258" not in json.dumps(play(*LEVEL.solution))


def test_the_hints_are_three_steps_and_give_no_number_or_address_away():
    (step,) = LEVEL.goal_steps
    assert len(step.hints) == 3 and step.hints[2] == "`send-syn --to <server-ip> --port 80 --count 12`, then `wait`"
    assert not re.search(r"\d{4}|\d+\.\d+", " ".join(step.hints))


def test_no_text_names_a_defence_or_weakness_not_met_yet():
    s = LEVEL.summary
    assert (s.defence, s.weakness, s.cost) == ("none", "none", "none")
    said = " ".join((LEVEL.intro.text, LEVEL.goal_text, *LEVEL.goal_steps[0].hints, s.attack, s.practice, s.next)).lower()
    for word in ("cookie", "blocklist", "firewall", "spoof", "random", "weakness", "queue"):
        assert word not in said, word


def test_the_summary_comes_with_the_win():
    flood, wait = play(*LEVEL.solution)
    assert flood["snapshot"]["summary"] is None
    assert [r["label"] for r in wait["snapshot"]["summary"]["rows"]] == [
        "Attack", "Defence", "Weakness type", "Cost", "In practice"]
    assert wait["snapshot"]["summary"]["next"] == "What if the server blocked any address that sends too many?"


# ----- the captured count ---------------------------------------------------------------------

def test_the_captured_count_is_sent_only_where_capturing_is_part_of_the_goal():
    assert "captured_count" not in snapshot(LEVEL.new_session(), LEVEL)
    capture = {"type": "traffic_captured", "attacker": "attacker"}
    for spec in (capture, {"type": "all_of", "goals": [LEVEL.goal_steps[0].spec, capture]}):
        level = replace(LEVEL, goal_steps=(GoalStep("Capture", spec),))
        assert snapshot(level.new_session(), level)["captured_count"] == 0
