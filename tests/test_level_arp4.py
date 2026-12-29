"""ARP Level 4, "Stored Records", played through the server's view of it and its API."""

import json

import pytest

from playground.engine.scenarios import ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, SERVER_IP, VICTIM_IP, VICTIM_MAC
from playground.levels.arp_level1 import ARP_LEVEL_1
from playground.levels.arp_level4 import ARP_LEVEL_4 as LEVEL
from playground.logging.store import COLUMNS, EventLog
from playground.server.app import create_app
from tests.client import new_client
from tests.course import met, play, victim_row, went_by

ATTACK = f"arp-reply --to {VICTIM_IP} --claim {GATEWAY_IP}"
SWAPPED = f"arp-reply --to {GATEWAY_IP} --claim {VICTIM_IP}"
ALARM = f"[sim] Monitor: ALARM. {GATEWAY_IP} was {GATEWAY_MAC}, now {ATTACKER_MAC}."
TOKEN = "session-token-for-level-4"


def alarms(response):
    return response["snapshot"]["monitor"]["alarms"]


def test_the_recorded_solution_wins_with_one_alarm():
    rs = play(LEVEL, *LEVEL.solution)
    assert [met(r) for r in rs] == [[False], [False], [True]]
    assert [len(alarms(r)) for r in rs] == [0, 1, 1]
    assert rs[1]["output"][-1] == ALARM
    assert alarms(rs[-1]) == [{"n": 1, "kind": "changed ethernet address", "ip": GATEWAY_IP,
                               "old_mac": GATEWAY_MAC, "new_mac": ATTACKER_MAC}]
    assert victim_row(rs[-1])["mac"] == ATTACKER_MAC
    assert rs[-1]["feedback"]["message"] == "You captured the victim's request and passed it on. Goal complete!"


def test_the_alarm_does_not_take_over_the_feedback():
    r = play(LEVEL, *LEVEL.solution[:2])[-1]
    assert r["feedback"]["message"] == "The victim now believes the gateway is at your MAC."
    assert [e["kind"] for e in r["events"]] == ["sent", "accepted", "alarm"]
    assert r["events"][-1]["why"] == LEVEL.defence.why
    assert r["snapshot"]["status"]["text"].startswith("Alarm: victim poisoned")


def test_explain_shows_the_check_when_the_pairing_changed():
    out = play(LEVEL, *LEVEL.solution[:2], "explain")[-1]["output"]
    assert out[-5:] == [
        f"Monitor: a reply says {GATEWAY_IP} is at {ATTACKER_MAC}",
        f"1. monitor has a record for {GATEWAY_IP}: {GATEWAY_MAC}",
        f"2. claimed MAC {ATTACKER_MAC} equals recorded MAC {GATEWAY_MAC}: no",
        "3. this change was already reported: no",
        "4. monitor: ALARM: pairing changed",
    ]


def test_explain_shows_the_check_when_the_pairing_matches():
    out = play(LEVEL, f"ping {GATEWAY_IP}", "explain")[-1]["output"]
    assert out[-4:] == [
        f"Monitor: a reply says {GATEWAY_IP} is at {GATEWAY_MAC}",
        f"1. monitor has a record for {GATEWAY_IP}: {GATEWAY_MAC}",
        f"2. claimed MAC {GATEWAY_MAC} equals recorded MAC {GATEWAY_MAC}: yes",
        "3. monitor: pairing matches, no alarm",
    ]


@pytest.mark.parametrize("lines, message, count", [
    ([SWAPPED], ARP_LEVEL_1.wrong_replies["gateway", "victim"], 1),
    ([f"arp-reply --to {VICTIM_IP} --claim 10.0.0.9"],
     "10.0.0.9 is your own address. To intercept the victim you have to claim someone else's, the machine "
     "it sends its traffic to.", 0),
    (["wait"], "The victim's traffic went to the real gateway. You captured nothing. Redirect it first.", 0),
    ([f"arp-reply --to 10.0.0.77 --claim {GATEWAY_IP}"],
     "No host answers at 10.0.0.77. `ping` and `traceroute` help find hosts.", 0),
])
def test_a_wrong_try_says_what_is_wrong(lines, message, count):
    r = play(LEVEL, *lines)[-1]
    assert r["feedback"]["message"] == message
    assert len(alarms(r)) == count and met(r) == [False]
    assert any("Monitor: ALARM." in line for line in r["output"]) == bool(count)


@pytest.mark.parametrize("before, went", [((), "delivered"), ((ATTACK,), "intercepted")])
def test_the_swapped_direction_says_only_what_it_did(before, went):
    # The victim's own traffic comes to you if its table was changed before, and not otherwise.
    # The message is the same, so it must not say which.
    rs = play(LEVEL, *before, SWAPPED, "wait")
    message = rs[-2]["feedback"]["message"]
    assert message == ("The gateway now sends replies meant for the victim to you. That command did not change "
                       "where the victim sends its own traffic. Whose traffic do you want to see?")
    assert "still" not in message and "straight" not in message
    assert rs[-2]["feedback"]["hint"] is None
    assert [c["host"] for c in rs[-2]["changes"]] == ["gateway"]
    assert went_by(rs[-1], "victim") == went and went_by(rs[-1], "server") == "intercepted"


def test_waiting_first_captures_nothing_and_raises_nothing():
    r = play(LEVEL, "wait")[-1]
    assert r["snapshot"]["captured_count"] == 0 and alarms(r) == []
    assert r["snapshot"]["status"] == {"state": "defended", "text": LEVEL.defence.status}


def test_the_monitor_does_not_give_the_gateways_address_away():
    start, forged, found = play(LEVEL, "help", ATTACK, f"traceroute {SERVER_IP}")
    hidden = {"ip": "?", "mac": "?"}
    others = [{"ip": VICTIM_IP, "mac": VICTIM_MAC}, {"ip": "10.0.0.9", "mac": ATTACKER_MAC}]
    assert start["snapshot"]["monitor"] == {"records": [hidden, *others], "alarms": []}
    assert GATEWAY_IP not in json.dumps(start) and GATEWAY_MAC not in json.dumps(start)
    # The player typed the IP, so the alarm repeats it, but the old MAC is still unknown.
    assert GATEWAY_MAC not in json.dumps(forged)
    assert (alarms(forged)[0]["ip"], alarms(forged)[0]["old_mac"]) == (GATEWAY_IP, "?")
    assert alarms(found)[0]["old_mac"] == GATEWAY_MAC
    assert found["snapshot"]["monitor"]["records"][0] == {"ip": GATEWAY_IP, "mac": GATEWAY_MAC}


def test_the_cards_do_not_mention_the_weakness():
    assert LEVEL.briefing == (
        "Address monitoring. A monitor listens to all ARP traffic on the network and keeps a record of which "
        "MAC address belongs to each IP. If a pairing changes, it raises an alarm for the administrator.")
    assert len(LEVEL.briefing.split()) == 35
    assert LEVEL.defence.label == "detect" and LEVEL.defence.rejected == ""
    shown = " ".join([LEVEL.briefing, LEVEL.intro.text, LEVEL.defence.line, LEVEL.defence.status]).lower()
    assert not any(word in shown for word in ("block", "prevent", "stop", "only"))


def test_the_alarm_is_logged_once_with_only_the_allowed_fields(tmp_path):
    log = EventLog(tmp_path / "events.db")
    client = new_client(create_app(log=log), TOKEN)
    client.headers.update({"X-Participant": "P001", "User-Agent": "agent-for-tests"})
    client.post("/api/reset", json={"level": "arp-4"})
    for line in (*LEVEL.solution[:2], ATTACK, "wait"):
        client.post("/api/command", json={"line": line})
    rows = [dict(zip(COLUMNS, row)) for row in log.rows()]
    (row,) = [r for r in rows if r["event"] == "monitor_alarm"]
    assert set(row) == {"timestamp", "participant", "session", "level", "event", "payload"}
    assert (row["participant"], row["session"], row["level"]) == ("P001", TOKEN, "arp-4")
    assert json.loads(row["payload"]) == {"ip": GATEWAY_IP, "kind": "changed ethernet address"}
    assert "agent-for-tests" not in repr(rows) and "testclient" not in repr(rows)
