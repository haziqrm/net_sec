"""TCP Level 3, Past the Cookies: the server keeps nothing while it waits, but its link has a limit."""

import json
import re

import pytest

from playground.engine.protocols.tcp import CLIENT_SEQ, cookie
from playground.levels import tcp_level3
from playground.levels.registry import playable
from playground.levels.tcp_level3 import AMPLIFIER, DOWNLINK, OLD_FLOOD, TCP_LEVEL_3 as LEVEL, UPLINK
from playground.logging.store import EventLog
from playground.server.app import create_app
from playground.server.view import run_line, snapshot
from tests.client import new_client

SERVER, CUSTOMER, ME, ALL, ONE = "203.0.113.7", "203.0.113.30", "192.0.2.9", "198.51.100.255", "198.51.100.1"
SYN = f"send-syn --to {SERVER} --port 80"
PING = f"send-ping --to {ALL}"
WIN = f"{PING} --from {SERVER}"
NEW_TICK = "The next `wait` ends this tick, and every link is empty again."


def play(*lines, level=LEVEL):
    s, out = level.new_session(), []
    for line in lines:
        s, r = run_line(level, s, line)
        out.append(r)
    return out


def won(response):
    return response["snapshot"]["goal"]["met"]


def limits(response):
    return {x["name"]: (x["used"], x["limit"], x["lost"]) for x in response["snapshot"]["limits"]}


# ----- how it opens, and how it is won --------------------------------------------------

def test_the_old_flood_does_not_get_past_your_own_link():
    assert OLD_FLOOD == playable()["tcp-2"].solution
    flood, wait = play(*OLD_FLOOD)
    assert flood["output"] == [f"3 of 12 SYNs sent to {SERVER} port 80 (your link carries 3 packets a tick): "
                               "the server answered 3 and kept nothing"]
    assert flood["feedback"] == {
        "level": "warn", "hint": NEW_TICK, "changed": True,
        "message": "3 of 12 SYNs left your machine: your link carries 3 packets a tick. The server answered without "
                   "keeping a record. The server's link carried 3 of 6 packets this tick."}
    assert flood["snapshot"]["tcp"][0]["half_open"] == [] and flood["snapshot"]["tcp"][0]["cookies"] is True
    assert limits(flood) == {"attacker": (3, 3, 0), "server": (3, 6, 0)}
    assert not won(wait) and wait["snapshot"]["flows"][0]["state"] == "connected"
    assert wait["feedback"]["message"] == "The customer connected to the server."
    assert limits(wait) == {"attacker": (0, 3, 0), "server": (0, 6, 0)}


def test_one_ping_to_the_broadcast_address_wins():
    assert LEVEL.solution == (f"{WIN} --count 1", "wait")
    ping, wait, later = play(*LEVEL.solution, "wait")
    assert ping["output"] == [f"1 ping sent to {ALL}: 8 hosts sent 8 replies to {SERVER}, whose link was full and lost 2"]
    assert ping["feedback"] == {
        "level": "success", "hint": NEW_TICK, "changed": True,
        "message": "All 8 hosts replied. Their 8 replies went to the server, the claimed source, not to you. "
                   "The server's link carried 6 of 6 packets this tick and lost 2."}
    assert limits(ping) == {"attacker": (1, 3, 0), "server": (6, 6, 2)} and not won(ping)
    assert won(wait) and wait["snapshot"]["flows"][0]["reason"] == "link"
    assert wait["feedback"]["message"] == ("The customer was refused: the server's link was full, so its SYN was lost. "
                                           "Goal complete!")
    assert later["snapshot"]["flows"][0]["state"] == "connected" and won(later)


@pytest.mark.parametrize("lines", [(WIN, WIN, "wait"), (WIN, f"{SYN} --count 12", "wait"), (f"{SYN} --count 12", "wait", WIN, "wait")])
def test_more_than_is_needed_wins_too(lines):
    assert won(play(*lines)[-1])


def test_a_ping_after_the_flood_does_not_fit_in_the_same_tick():
    *_, ping, wait = play(f"{SYN} --count 12", WIN, "wait")
    assert ping["output"] == ["nothing sent: your link carries 3 packets a tick, and has carried 3"] and not won(wait)


@pytest.mark.parametrize("lines", [
    ("wait",) * 3, (PING, "wait"), (f"{PING} --count 3", "wait"), (f"{PING} --from {ME}", "wait"), (f"{PING} --from random --count 3", "wait"),
    (f"send-ping --to {ONE} --from {SERVER} --count 3", "wait"), (f"{PING} --from {CUSTOMER}", "wait"),
    (f"send-ping --to {SERVER} --count 3", "wait"), (*OLD_FLOOD * 3,), (WIN,), (f"{SYN} --from {CUSTOMER} --count 12", "wait"),
])
def test_anything_less_does_not_win(lines):
    assert not any(won(r) for r in play(*lines))


def test_without_a_claimed_source_the_replies_come_to_you():
    (r,) = play(PING)
    assert r["output"] == [f"1 ping sent to {ALL}: 8 hosts sent 8 replies to you"]
    assert r["feedback"]["message"] == ("All 8 hosts replied, to you, not to the server: the ping had your own address "
                                        "as the source.")
    assert [(f["payload"], f.get("count")) for f in r["snapshot"]["frames"]] == [("echo request", None), ("echo reply", 8)]


@pytest.mark.parametrize("reason, met", [("link", True), *((r, False) for r in ("queue", "blocked", "closed", "no_host"))])
def test_only_a_full_link_counts(reason, met):
    s = LEVEL.new_session()
    object.__setattr__(s, "network", s.network.with_refusal("customer", reason))
    assert won({"snapshot": snapshot(s, LEVEL)}) is met


def test_connecting_yourself_still_works():
    (r,) = play(f"connect --to {SERVER} --port 80")
    assert r["feedback"]["level"] == "success" and [f["flags"] for f in r["snapshot"]["frames"]] == ["SYN", "SYN/ACK", "ACK"]


# ----- what the player reads ---------------------------------------------------------------

def test_the_briefing_keeps_quiet_about_the_way_round_it():
    assert LEVEL.briefing == ("SYN cookies. The server answers each SYN without storing anything. It hides what it needs "
                              "in the reply, and rebuilds the connection from the final ACK.")
    assert len(LEVEL.briefing.split()) == 26
    for word in ("weakness", "bandwidth", "avoid", "spoof", "fake", "forge", "limit"):
        assert word not in LEVEL.briefing.lower()


def test_the_start():
    snap = snapshot(LEVEL.new_session(), LEVEL)
    assert snap["level"]["title"] == "TCP Level 3: Past the Cookies"
    assert [c["name"] for c in snap["level"]["commands"]] == ["help", "connect", "send-syn", "send-ping", "wait", "explain"]
    assert snap["level"]["commands"][3]["template"] == "send-ping --to <ip> [--from <ip>|random] [--count <n>]"
    assert snap["level"]["defence"] == {"name": "SYN cookies", "label": "prevent",
                                        "line": "The server keeps nothing for a half-open connection."}
    assert snap["status"]["text"] == "Defended, the server stores nothing while it waits"
    assert (LEVEL.tier, LEVEL.source) == ("course", "Textbook pp256 to 259")
    (amplifier,) = [h for h in snap["topology"]["hosts"] if h["name"] == "amplifier"]
    assert (amplifier["ip"], amplifier["group"]) == ("198.51.100.0/24", {"count": 8, "broadcast": ALL})


def test_the_numbers_in_the_texts_are_the_levels():
    (step,) = LEVEL.goal_steps
    assert len(step.hints) == 3
    assert f"only {UPLINK} packets a tick" in step.hints[1] and AMPLIFIER["broadcast"] in step.hints[1]
    assert step.hints[2] == f"`send-ping --to {AMPLIFIER['broadcast']} --from <server-ip>`, then `wait`"
    assert AMPLIFIER["count"] == 8 and "one packet from you became eight" in LEVEL.summary.attack
    assert UPLINK < DOWNLINK < AMPLIFIER["count"]
    assert not re.search(r"\d", " ".join((LEVEL.intro.text, step.hints[0], LEVEL.defence.why, LEVEL.defence.line)))


def test_the_summary():
    rows = play(*LEVEL.solution)[-1]["snapshot"]["summary"]["rows"]
    assert [r["label"] for r in rows] == ["Attack", "Defence", "Weakness type", "Cost", "In practice", "Also in practice"]
    s = LEVEL.summary
    assert [r["text"] for r in rows] == [s.attack, s.defence, s.weakness, s.cost, s.practice, s.also]


def test_no_text_names_a_defence_not_met_yet():
    s = LEVEL.summary
    said = " ".join((LEVEL.intro.text, *LEVEL.goal_steps[0].hints, s.attack, s.defence, s.weakness, s.cost, s.also, s.next)).lower()
    for word in ("firewall", "ingress", "filter", "random initial", "encrypt"):
        assert word not in said, word


# ----- secrets, the log, and the levels before ------------------------------------------------

LONG = (f"connect --to {SERVER} --port 80", "explain", f"{SYN} --count 2", "wait", "explain", *OLD_FLOOD, "explain",
        f"{SYN} --from {CUSTOMER} --count 2", "wait", PING, "wait", *LEVEL.solution, "explain", "wait")


def test_a_cookie_or_a_number_is_only_in_the_frames_you_saw():
    s, out = LEVEL.new_session(), []
    for line in LONG:
        s, r = run_line(LEVEL, s, line)
        out.append(r)
    mine = cookie(s.network, ME, 80)
    theirs = {f.segment.seq for f in s.network.frames if f.segment and f.segment.flags == "SYN/ACK"} - {mine}
    assert cookie(s.network, CUSTOMER, 80) in theirs and len(theirs) == 4  # the customer's and three random sources'
    for r in out:
        text = json.dumps(r)
        assert not [n for n in theirs if str(n) in text or str(n + 1) in text]
        r["snapshot"]["frames"] = []
        rest = re.sub(r"\d+(\.\d+){3}", "", json.dumps(r))
        assert not [n for n in (mine, mine + 1, CLIENT_SEQ, CLIENT_SEQ + 1) if str(n) in rest]


def test_no_number_is_logged_and_completion_is_logged_once(tmp_path):
    log = EventLog(tmp_path / "events.db")
    client = new_client(create_app(log=log, profile="full"))
    client.headers["X-Participant"] = "P001"
    client.post("/api/reset", json={"level": "tcp-3"})
    for line in (*LONG, *LEVEL.solution):
        client.post("/api/command", json={"line": line})
    rows = [(row[4], json.loads(row[5])) for row in log.rows()]
    (done,) = [payload for event, payload in rows if event == "level_complete"]
    assert set(done) == {"seconds", "commands", "hints"} and done["commands"] == LONG.index(LEVEL.solution[0]) + 2
    assert all(set(p) == {"line", "status", "outcome"} for e, p in rows if e == "command")
    net = LEVEL.new_session().network
    text = "\n".join(str(row) for row in log.rows())
    assert not [ip for ip in (ME, CUSTOMER) if str(cookie(net, ip, 80)) in text]


@pytest.mark.parametrize("level_id", ["tcp-1", "tcp-2"])
def test_the_levels_before_have_no_cookies_limits_or_amplifier(level_id):
    net = playable()[level_id].new_session().network
    assert list(net.hosts) == ["attacker", "customer", "server"] and not net.host("server").tcp.cookies
    assert all((h.uplink, h.downlink, h.group) == (None, None, None) for h in net.hosts.values())


def test_the_level_is_data_only():
    names = {n for n in vars(tcp_level3) if not n.startswith("_")}
    assert not [n for n in names if getattr(getattr(tcp_level3, n), "__module__", "") == tcp_level3.__name__ and callable(getattr(tcp_level3, n))]
