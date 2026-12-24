"""ARP Level 5, "Can't Read It", played through the server's view of it and its API."""

import json

import pytest

from playground.engine.protocols.traffic import scramble
from playground.engine.scenarios import GATEWAY_IP, VICTIM_IP
from playground.levels.arp_level5 import ARP_LEVEL_5 as LEVEL, SECRET_REPLY, SECRET_REQUEST
from playground.logging.store import EventLog
from playground.server.app import create_app
from tests.client import new_client
from tests.course import met, play

FOOL_VICTIM = f"arp-reply --to {VICTIM_IP} --claim {GATEWAY_IP}"
FOOL_GATEWAY = f"arp-reply --to {GATEWAY_IP} --claim {VICTIM_IP}"
TOKEN = "session-token-for-level-5"
CANNOT_READ = "It is encrypted, so you cannot read it."
NOTHING = "The victim's traffic went to the real gateway. You captured nothing. Redirect it first."

WRONG_TRIES = {
    "wait first": ["wait"],
    "forward off, no attack": ["forward off", "wait"],
    "cut the reply only": ["forward off", FOOL_GATEWAY, "wait"],
}


def test_the_recorded_solution_meets_the_steps_one_by_one():
    rs = play(LEVEL, *LEVEL.solution)
    assert [met(r) for r in rs] == [[False, False]] * 2 + [[True, False]] * 2 + [[True, True]]
    assert LEVEL.solution.index("forward off") == 3  # after the first step is met


def test_without_forward_off_only_the_first_step_is_met():
    assert met(play(LEVEL, *(x for x in LEVEL.solution if x != "forward off"), "wait")[-1]) == [True, False]


def test_the_feedback_says_you_cannot_read_it():
    rs = play(LEVEL, *LEVEL.solution)
    assert rs[2]["feedback"]["message"] == f"You captured the victim's traffic and passed it on. {CANNOT_READ}"
    assert rs[4]["feedback"]["message"] == (
        f"You captured the victim's traffic and did not pass it on. {CANNOT_READ} Goal complete!")


def test_both_directions_read_as_plural():
    r = play(LEVEL, FOOL_VICTIM, FOOL_GATEWAY, "wait")[-1]
    assert r["feedback"]["message"] == ("You captured the victim's traffic and the server's traffic and passed "
                                        "them on. They are encrypted, so you cannot read them.")


@pytest.mark.parametrize("lines", [WRONG_TRIES["wait first"], WRONG_TRIES["forward off, no attack"]])
def test_without_an_attack_nothing_is_captured_or_cut(lines):
    r = play(LEVEL, *lines)[-1]
    assert r["feedback"]["message"] == NOTHING and met(r) == [False, False]


def test_cutting_the_reply_before_any_capture_does_not_meet_the_first_step():
    r = play(LEVEL, *WRONG_TRIES["cut the reply only"])[-1]
    assert met(r) == [False, True] and r["snapshot"]["goal"]["met"] is False


def test_the_map_and_the_panel_show_only_that_it_is_encrypted():
    r = play(LEVEL, FOOL_VICTIM, "wait")[-1]
    assert {a["label"] for a in r["animations"] if a["kind"] == "traffic"} == {"encrypted"}
    (frame,) = [f for f in r["snapshot"]["frames"] if f["type"] == "HTTP"]
    assert frame["encrypted"] is True and frame["payload"] == scramble(SECRET_REQUEST)
    rest = json.dumps({**r, "snapshot": {**r["snapshot"], "frames": []}})
    assert scramble(SECRET_REQUEST) not in rest and scramble(SECRET_REPLY) not in rest
    taken = next(e for e in r["events"] if e["kind"] == "intercepted")
    assert taken["why"].endswith(LEVEL.defence.why)


@pytest.mark.parametrize("lines", [list(LEVEL.solution), [FOOL_VICTIM, FOOL_GATEWAY, "wait", "explain"],
                                   *WRONG_TRIES.values()],
                         ids=["solution", "both ways", *WRONG_TRIES])
def test_the_plain_text_never_leaves_the_server(tmp_path, lines):
    log = EventLog(tmp_path / "events.db")
    app = create_app(log=log)
    client = new_client(app, TOKEN)
    client.headers["X-Participant"] = "P001"

    seen = [client.get("/api/levels"), client.post("/api/reset", json={"level": "arp-5"})]
    for line in (*lines, "explain", "help", "arp -a", "tcpdump"):
        seen += [client.post("/api/command", json={"line": line}), client.get("/api/state")]
    seen += [client.post("/api/hint", json={"step": step}) for step in (1, 2) for _ in range(3)]
    seen += [client.post("/api/example"), client.post("/api/event", json={"type": "summary_open"})]

    rows = list(log.rows())
    commands = [json.loads(r[5])["line"] for r in rows if r[4] == "command"]
    assert commands[:len(lines)] == lines  # so the log was really written
    network = app.state.sessions.get(TOKEN).session.network
    assert any(f.encrypted for f in network.frames)
    for text in (SECRET_REQUEST, SECRET_REPLY):
        assert not any(text in r.text or text in json.dumps(r.json(), ensure_ascii=False) for r in seen)
        assert text not in repr(rows) and text not in repr(network)


def test_the_briefing_is_the_agreed_text():
    assert LEVEL.briefing == (
        "Encryption. The victim and the server now scramble their traffic with a key only they hold. "
        "Anyone in between sees data they cannot read.")
    assert len(LEVEL.briefing.split()) <= 40


def test_the_defence_protects_and_rejects_nothing():
    assert LEVEL.defence.label == "protect" and LEVEL.defence.rejected == ""
    start = play(LEVEL, "help")[0]["snapshot"]
    assert start["status"] == {"state": "defended", "text": LEVEL.defence.status}
    assert not any(row["locked"] for h in start["hosts"] for row in h["arp"])
