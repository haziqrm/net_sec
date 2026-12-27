"""What a lecturer can do in a level: read the guide, switch a defence, undo the attack, replay the solution."""

import json
import re

import pytest

from playground.engine.edits import STAND_IN, LockEntry, SetEncryption, edit_from_json
from playground.levels import arp_level5, arp_level6
from playground.levels.registry import playable
from playground.levels.tcp_level3 import OLD_FLOOD
from playground.server.instructor import EDITED, RECORDED
from tests.lecturer import Lecturer

LEVELS = playable()
DEFENDED = [i for i, level in LEVELS.items() if level.defences]


def opened(level_id):
    t = Lecturer()
    t.open(level_id)
    return t


def met(response):
    return [s["met"] for s in response["snapshot"]["goal"]["steps"]]


def make(t, *edits):
    """Edits the routes do not offer yet, in the live game."""
    t.game._edit(list(edits))


# ----- the guide ---------------------------------------------------------------------

@pytest.mark.parametrize("level_id", LEVELS)
def test_the_guide_has_the_goal_every_hint_and_the_solution(level_id):
    level, guide = LEVELS[level_id], opened(level_id).get("/guide")
    assert guide["goal"]["text"] == level.goal_text and guide["goal"]["met"] is False
    assert [(s["text"], s["hints"]) for s in guide["goal"]["steps"]] == [(s.text, list(s.hints)) for s in level.goal_steps]
    assert guide["solution"] == list(level.solution) and guide["next"] == 1
    assert guide["warning"] is guide["notice"] is None


# ----- the switch --------------------------------------------------------------------

@pytest.mark.parametrize("level_id", DEFENDED)
def test_the_defences_go_off_and_on_in_the_live_game(level_id):
    t, level = opened(level_id), LEVELS[level_id]
    start = t.run(level.solution[0])
    off = t.post("/defence", on=False)
    assert off["game"] == start["game"]  # nothing was restarted
    assert t.game.session.history == (level.solution[0],)
    assert off["edited"] is True and off["notice"] == EDITED
    assert [d["on"] for d in off["defences"]] == [False] * len(level.defences)
    assert off["snapshot"]["level"]["defence"] is None and "more_defences" not in off["snapshot"]["level"]
    assert [edit_from_json({k: v for k, v in e.items() if k != "text"}) for e in off["edits"]] == [
        e for d in level.defences for e in d.off]
    assert all(e["text"] for e in off["edits"])
    for r in (t.get("/state"), t.run("explain"), t.get("/guide"), t.get("/replay", step=1)):
        assert (r["edited"], r["edits"]) == (True, off["edits"])
    on = t.post("/defence", on=True)
    assert (on["edited"], on["edits"], on["notice"]) == (False, [], None)
    assert all(d["on"] for d in on["defences"])
    assert on["snapshot"]["level"] == start["snapshot"]["level"]


def test_one_of_two_defences_can_be_switched():
    t = opened("arp-6")
    r = t.post("/defence", on=False, defence=2)
    assert [(d["name"], d["on"]) for d in r["defences"]] == [("Static ARP entries", True), ("Encryption (HTTPS)", False)]
    assert [e["text"] for e in r["edits"]] == ["Accounts' traffic is not encrypted"]
    t.post("/defence", 422, on=False, defence=3)


def test_a_level_without_a_defence_has_no_switch():
    t = opened("arp-1")
    t.post("/defence", 422, on=False)
    assert t.get("/state")["defences"] == []


def test_the_switch_takes_nothing_but_on_and_off():
    t = opened("arp-3")
    for body in ({}, {"on": "off"}, {"on": 0}, {"on": False, "defence": 0}):
        t.post("/defence", 422, **body)
    t.post("/defence", 409, on=False, game=-1)
    assert t.get("/state")["edited"] is False


def test_an_edit_is_no_event():
    t = opened("arp-3")
    before = t.run("arp-reply --to 10.0.0.5 --claim 10.0.0.1", "explain")
    r = t.post("/defence", on=False)
    after = t.run("explain")
    assert after["output"] == before["output"] and after["events"] == []
    assert r["snapshot"]["frames"] == before["snapshot"]["frames"]


def test_without_the_lock_the_victim_is_fooled_and_a_lock_mends_it():
    t = opened("arp-3")
    t.post("/defence", on=False)
    r = t.run("arp-reply --to 10.0.0.5 --claim 10.0.0.1")
    assert r["feedback"]["message"] == "The victim now believes the gateway is at your MAC."
    r = t.post("/defence", on=True)
    assert r["snapshot"]["status"]["text"] == LEVELS["arp-3"].defence.status


# ----- undo --------------------------------------------------------------------------

@pytest.mark.parametrize("level_id", LEVELS)
def test_undo_removes_the_attack_and_keeps_the_edits(level_id):
    t = opened(level_id)
    if LEVELS[level_id].defences:
        t.post("/defence", on=False)
    start = t.get("/state")
    for _ in LEVELS[level_id].solution:
        t.post("/replay/next", anyway=True)
    assert t.get("/state")["snapshot"] != start["snapshot"]
    r = t.post("/undo")
    assert {**r, "game": None} == {**start, "game": None}
    assert t.game.session.network.frames == () and t.get("/guide")["next"] == 1
    t.post("/command", 409, line="help", game=start["game"])


def test_a_reset_drops_the_edits():
    t = opened("arp-3")
    t.post("/defence", on=False)
    assert t.post("/reset")["edits"] == [] and t.get("/state")["defences"][0]["on"]


# ----- encryption off: the real text is never sent -------------------------------------

@pytest.mark.parametrize("level_id, n, module", [("arp-5", 1, arp_level5), ("arp-6", 2, arp_level6), ("arp-6", None, arp_level6)],
                         ids=["arp-5", "arp-6", "arp-6, both off"])
def test_without_encryption_a_stand_in_is_sent_and_never_the_real_text(level_id, n, module):
    t, level = opened(level_id), LEVELS[level_id]
    off = t.post("/defence", on=False, defence=n)["defences"]
    assert [d["n"] for d in off if not d["on"]] == ([d["n"] for d in off] if n is None else [n])
    secret = module.SECRET_REQUEST, module.SECRET_REPLY
    network = lambda: repr((t.game.session.network, t.game.session.scheduled))  # noqa: E731
    assert not any(text in network() for text in secret)
    for step in range(len(level.solution) + 1):
        t.get("/replay", step=step)
    for _ in level.solution:
        t.post("/replay/next", anyway=True)
        t.run("explain")
    assert f"{STAND_IN} GET /page" in t.seen[-1].text and f"{STAND_IN} 200 OK" in network()
    t.post("/defence", on=True)
    t.run("wait", "wait", "wait", "explain")
    t.post("/defence", on=False)
    t.run("wait", "wait", "wait", "explain")
    t.get("/guide")
    t.get("/state", reveal=True)
    said = "\n".join(r.text + json.dumps(r.json(), ensure_ascii=False) for r in t.seen) + network()
    # Whole, and every part of it that is more than protocol.
    parts = {w for text in secret for w in (text, *re.split(r"[ /=]", text)) if len(w) > 3} - {"session", "total"}  # a cookie's name, and a key of the replay
    assert len(parts) >= 5 and not [w for w in parts if w in said]


# ----- goals on an edited level ----------------------------------------------------------

def test_arp_1_with_encryption_is_still_won_by_capturing():
    t = opened("arp-1")
    make(t, SetEncryption("victim", True))
    r = t.run(*LEVELS["arp-1"].solution)
    assert met(r) == [True, True] and "you cannot read it" in r["feedback"]["message"]
    assert (r["edited"], r["notice"]) == (True, EDITED)


def test_tcp_3_without_cookies_is_not_won_by_filling_the_queue():
    t = opened("tcp-3")
    t.post("/defence", on=False)
    r = t.run(*OLD_FLOOD * 3)
    assert r["snapshot"]["status"]["text"] == "The customer was refused by the server"
    assert met(r) == [False] and r["edited"] is True


def test_arp_1_won_and_then_locked_is_not_won_any_more():
    t = opened("arp-1")
    assert met(t.run(*LEVELS["arp-1"].solution)) == [True, True]
    make(t, LockEntry("victim", "gateway"))
    r = t.get("/state")
    assert met(r) == [False, True] and r["snapshot"]["summary"] is None and r["edited"] is True


# ----- the replay ------------------------------------------------------------------------

@pytest.mark.parametrize("level_id", LEVELS)
def test_the_solution_replays_on_a_copy_whatever_was_done(level_id):
    t, lines = opened(level_id), LEVELS[level_id].solution
    start = t.get("/state")
    first = t.get("/replay", step=0)
    assert first["snapshot"] == start["snapshot"] and (first["line"], first["end"]) == (None, None)
    t.run("wait", "help")
    before = t.game.session
    for n, line in enumerate(lines, start=1):
        r = t.get("/replay", step=n)
        assert (r["line"], r["step"], r["total"], r["status"], r["warning"]) == (line, n, len(lines), "ok", None)
        assert (r["end"] is None) is (n < len(lines))
    assert r["end"] == {"goal_met": True, "unmet": [], "ending": "The solution reached the goal."}
    assert t.game.session is before
    t.ask("GET", "/replay", 422, params={"step": len(lines) + 1})
    t.ask("GET", "/replay", 422, params={"step": -1})


@pytest.mark.parametrize("level_id", LEVELS)
def test_the_solution_runs_live_line_by_line(level_id):
    t, lines = opened(level_id), LEVELS[level_id].solution
    for n, line in enumerate(lines, start=1):
        assert t.get("/guide")["next"] == n
        r = t.post("/replay/next")
        assert (r["line"], r["step"], r["ran"], r["reset_first"], r["status"]) == (line, n, True, None, "ok")
    assert r["end"]["goal_met"] and r["snapshot"]["goal"]["met"]
    assert t.game.session.history == lines and t.get("/guide")["next"] is None
    t.post("/replay/next", 422)


def test_on_an_edited_level_the_replay_warns_first_and_reports_what_was_not_met():
    t = opened("arp-1")
    make(t, LockEntry("victim", "gateway"))
    guide, total = t.get("/guide"), len(LEVELS["arp-1"].solution)
    assert guide["warning"] == RECORDED == t.get("/replay", step=0)["warning"]
    for n in range(1, total + 1):
        copy, live = t.get("/replay", step=n), t.post("/replay/next")
        assert live["ran"] is True and live["warning"] == copy["warning"] == RECORDED
        assert live["snapshot"] == copy["snapshot"]
    unmet = [s.text for s in LEVELS["arp-1"].goal_steps]
    assert live["end"] == copy["end"] == {
        "goal_met": False, "unmet": unmet, "ending": f"The solution ended without: {'; '.join(unmet)}."}


def test_a_flood_before_the_ping_offers_to_start_again():
    t = opened("tcp-3")
    t.run(OLD_FLOOD[0])
    before = t.game.session
    r = t.post("/replay/next")
    assert r["ran"] is False and "Undo the attack first" in r["reset_first"] and r["step"] == 1
    assert t.game.session is before and t.get("/guide")["next"] == 1
    t.post("/undo")
    assert [t.post("/replay/next")["ran"] for _ in range(2)] == [True, True]
    assert t.get("/state")["snapshot"]["goal"]["met"]


def test_the_next_line_can_be_run_anyway():
    t = opened("tcp-3")
    t.run(OLD_FLOOD[0])
    r = t.post("/replay/next", anyway=True)
    assert r["ran"] is True and r["feedback"]["message"].startswith("Nothing was sent.")
    assert t.post("/replay/next", anyway=True)["end"]["unmet"] == ["Make the customer's connection fail"]


# ----- numbers only the server knows -------------------------------------------------------

@pytest.mark.parametrize("cookies", [True, False])
@pytest.mark.parametrize("level_id", ["tcp-1", "tcp-2", "tcp-3"])
def test_no_number_of_the_server_is_sent_but_in_a_frame_you_saw(level_id, cookies):
    t = opened(level_id)
    if level_id == "tcp-3" and not cookies:
        t.post("/defence", on=False)
    for _ in LEVELS[level_id].solution:
        t.post("/replay/next")
        t.run("explain")
    t.run("wait", "explain")
    t.get("/state", reveal=True)
    t.get("/guide")
    for step in range(3):
        t.get("/replay", step=step)
    net = t.game.session.network
    unseen = {f.segment.seq for f in net.frames if f.segment and f.src == net.host("server").ip and "attacker" not in f.seen_by}
    numbers = {str(n + more) for n in unseen | {net.host("server").tcp.next_isn} for more in (0, 1)}
    said = "\n".join(r.text for r in t.seen)
    assert unseen or level_id == "tcp-1"  # there you send from your own address, so you see every answer
    assert not [n for n in numbers if n in said]
