"""TCP Level 2, Spoofed Sources: the server blocks addresses, and an address is only a claim."""

import json
import re

import pytest

from playground.levels.tcp_level1 import TCP_LEVEL_1
from playground.levels.tcp_level2 import CUSTOMER_SOLUTION, TCP_LEVEL_2 as LEVEL
from playground.logging.store import EventLog
from playground.server.app import create_app
from playground.server.view import run_line, snapshot
from tests.client import new_client
from tests.test_view_tcp import whole_numbers

SERVER, CUSTOMER, ME = "203.0.113.7", "203.0.113.30", "192.0.2.9"
SYN = f"send-syn --to {SERVER} --port 80"
OWN = f"{SYN} --count 12"
RANDOM, WAIT = LEVEL.solution
SENT = f"12 SYNs sent to {SERVER} port 80: the server "


def play(*lines, level=LEVEL):
    s, out = level.new_session(), []
    for line in lines:
        s, r = run_line(level, s, line)
        out.append(r)
    return out


def queue(response):
    return response["snapshot"]["tcp"][0]


def won(response):
    return response["snapshot"]["goal"]["met"]


def bonus(response):
    return {r["label"]: r["text"] for r in response["snapshot"]["summary"]["rows"]}["Not blocked"]


# ----- three floods -------------------------------------------------------------------

def test_the_old_flood_gets_you_blocked_and_the_customer_gets_in():
    flood, wait = play(OWN, "wait")
    assert (len(queue(flood)["half_open"]), queue(flood)["limit"], queue(flood)["blocked"]) == (4, 4, [ME])
    assert flood["output"] == [SENT + "kept 4 and dropped 8 (your address is blocked)"]
    assert flood["feedback"]["message"] == (
        "The server has blocked your address and drops every packet from it. It kept 4 half-open connections and "
        "dropped 8 SYNs because of the block.")
    assert flood["feedback"]["level"] == "warn"
    assert not won(wait) and wait["snapshot"]["flows"][0]["state"] == "connected"
    assert snapshot(LEVEL.new_session(), LEVEL)["tcp"][0]["blocked"] == []


def test_random_sources_fill_the_queue_and_block_nobody():
    assert LEVEL.solution == (f"{SYN} --from random --count 12", "wait")
    flood, wait = play(*LEVEL.solution)
    assert (len(queue(flood)["half_open"]), queue(flood)["blocked"]) == (8, [])
    assert flood["output"] == [SENT + "kept 8 and dropped 4 (queue full)"]
    assert flood["feedback"]["message"] == (
        "The server kept 8 half-open connections and dropped 4 because its queue was full. It is waiting for ACKs "
        "that have not come. The server's replies went to the claimed addresses, not to you.")
    assert won(wait) and wait["snapshot"]["flows"][0]["reason"] == "queue"
    assert bonus(wait) == "Yes. Your address was never blocked."


def test_claiming_the_customers_address_gets_the_customer_blocked():
    flood, wait = play(*CUSTOMER_SOLUTION)
    assert queue(flood)["blocked"] == [CUSTOMER]
    assert flood["output"] == [f"5 SYNs sent to {SERVER} port 80: the server kept 4 and dropped 1 ({CUSTOMER} is blocked)"]
    assert flood["feedback"]["message"] == (
        f"The server has blocked {CUSTOMER} and drops every packet from it. It kept 4 half-open connections and "
        "dropped 1 SYN because of the block. Its replies went to the claimed address, not to you.")
    assert won(wait) and wait["snapshot"]["flows"][0]["reason"] == "blocked"
    assert wait["feedback"]["message"] == (
        "The customer was refused: the server has blocked its address and drops every packet from it. Goal complete!")
    assert bonus(wait) == "Yes. Your address was never blocked."


def test_after_being_blocked_you_can_still_win_without_the_bonus():
    out = play(OWN, "wait", RANDOM, "wait")
    assert [won(r) for r in out] == [False, False, False, True]
    assert bonus(out[-1]) == "No. The server blocked your address."


def test_the_bonus_is_settled_when_the_level_is_won():
    out = play(*LEVEL.solution, *("wait",) * 3, OWN)
    assert queue(out[-1])["blocked"] == [ME] and bonus(out[-1]).startswith("Yes.")


@pytest.mark.parametrize("lines", [
    ("wait",) * 4, (f"{SYN} --count 4", "wait"), (f"{SYN} --from random --count 7", "wait"),
    (f"send-syn --to {SERVER} --port 443 --from random --count 12", "wait"), (*(OWN, "wait") * 3,),
])
def test_anything_less_does_not_win(lines):
    assert not any(won(r) for r in play(*lines))


@pytest.mark.parametrize("reason, met", [("queue", True), ("blocked", True), ("closed", False), ("no_host", False)])
def test_only_these_refusals_count(reason, met):
    s = LEVEL.new_session()
    object.__setattr__(s, "network", s.network.with_timeout("customer").with_refusal("customer", reason))
    assert snapshot(s, LEVEL)["goal"]["met"] is met


# ----- being blocked ------------------------------------------------------------------

def test_a_block_outlasts_the_half_open_connections():
    out = play(OWN, *("wait",) * 4, OWN, f"connect --to {SERVER} --port 80")
    assert queue(out[4])["half_open"] == [] and queue(out[4])["blocked"] == [ME]
    assert out[5]["output"] == [SENT + "kept 0 and dropped 12 (your address is blocked)"]
    assert out[5]["feedback"] == {"level": "warn", "changed": False, "hint": "Nothing changed on the network.", "message":
                                  "The server has blocked your address and drops every packet from it. It dropped all 12 "
                                  "SYNs because of the block."}
    assert out[6]["output"] == [f"could not connect to {SERVER} port 80: the server has blocked your address"]
    assert out[6]["feedback"]["level"] == "warn"


def test_the_two_kinds_of_dropped_syn_move_differently():
    own, wait = play(OWN, "wait")
    assert [(a["label"], a["outcome"]) for a in own["animations"]] == [("SYN x12", "blocked")]
    full = play(*LEVEL.solution)
    assert [[a["outcome"] for a in r["animations"]] for r in full] == [["half_open"], ["dropped"]]
    turned = play(*CUSTOMER_SOLUTION)
    assert [[a["outcome"] for a in r["animations"]] for r in turned] == [["blocked"], ["blocked"]]


def test_a_block_has_the_defences_reason():
    own, again, said = play(OWN, f"connect --to {SERVER} --port 80", "explain")
    assert [(e["kind"], e["why"] == LEVEL.defence.why) for e in own["events"]] == [("blocked", True), ("syn_sent", False)]
    assert [e["kind"] for e in again["events"]] == ["syn", "syn_blocked", "connect_failed"]
    assert again["events"][1]["why"] == LEVEL.defence.why
    assert f"1. {ME} is on the blocklist: yes" in said["output"]


def test_two_random_floods_in_a_tick_have_different_sources():
    out = play(f"{SYN} --from random --count 4", f"{SYN} --from random --count 4")
    ips = [e["ip"] for e in queue(out[-1])["half_open"]]
    assert len(ips) == len(set(ips)) == 8 and queue(out[-1])["blocked"] == []
    again = play(f"{SYN} --from random --count 4", f"{SYN} --from random --count 4")
    assert [e["ip"] for e in queue(again[-1])["half_open"]] == ips


# ----- what the player reads ---------------------------------------------------------------

def test_the_briefing_is_short_and_keeps_the_way_round_it_quiet():
    assert LEVEL.briefing == ("Source blocklist. The server counts half-open connections for each source address. A source "
                              "with too many gets blocked, and its packets are dropped.")
    assert len(LEVEL.briefing.split()) == 23
    for word in ("weakness", "avoid", "spoof", "fake", "forge"):
        assert word not in LEVEL.briefing.lower()


def test_the_start():
    snap = snapshot(LEVEL.new_session(), LEVEL)
    assert snap["level"]["title"] == "TCP Level 2: Spoofed Sources"
    assert [c["name"] for c in snap["level"]["commands"]] == ["help", "connect", "send-syn", "wait", "explain"]
    assert snap["level"]["commands"][2]["template"] == "send-syn --to <ip> --port <n> [--from <ip>|random] [--count <n>]"
    assert snap["level"]["defence"] == {"name": "Source blocklist", "label": "prevent", "line":
                                        "The server blocks an address that holds too many half-open connections."}
    assert snap["status"]["text"] == "Defended, the server blocks greedy addresses"
    assert (LEVEL.tier, LEVEL.source) == ("course", "Textbook p256, p258")


def test_the_defence_names_no_number_but_its_limit():
    d = LEVEL.defence
    assert set(re.findall(r"\d+", " ".join((d.name, d.line, d.status, d.rejected, d.why)))) == {"4"}


def test_the_hints_are_three_and_give_no_number_or_address_away():
    (step,) = LEVEL.goal_steps
    assert len(step.hints) == 3 and not re.search(r"\d{4}|\d+\.\d+", " ".join(step.hints))


def test_no_text_names_a_defence_not_met_yet():
    s = LEVEL.summary
    said = " ".join((LEVEL.intro.text, *LEVEL.goal_steps[0].hints, s.attack, s.defence, s.weakness, s.cost, s.next)).lower()
    for word in ("cookie", "firewall", "ingress", "bandwidth", "filter"):
        assert word not in said, word
    assert "beyond the course" in s.practice  # the one place that looks further, and it says so


def test_no_sequence_number_leaves_the_frames():
    lines = (f"connect --to {SERVER} --port 80", OWN, "explain", RANDOM, "wait", "explain", *CUSTOMER_SOLUTION, "wait")
    for r in play(*lines):
        assert all("seq" in f for f in r["snapshot"]["frames"])
        r["snapshot"]["frames"] = []
        numbers = re.findall(r"\d+", re.sub(r"\d+(\.\d+){3}", "", json.dumps(r)))
        assert not [n for n in numbers if int(n) >= 1000]


# ----- the log, and Level 1 ------------------------------------------------------------------

@pytest.mark.parametrize("lines, met", [(LEVEL.solution, True), (CUSTOMER_SOLUTION, True), ((OWN, "wait", RANDOM, "wait"), False)])
def test_completion_is_logged_once_with_the_bonus(tmp_path, lines, met):
    log = EventLog(tmp_path / "events.db")
    client = new_client(create_app(log=log, profile="full"))
    client.headers["X-Participant"] = "P001"
    client.post("/api/reset", json={"level": "tcp-2"})
    for line in (*lines, *("wait",) * 4, RANDOM, "wait"):
        client.post("/api/command", json={"line": line})
    rows = [(row[4], json.loads(row[5])) for row in log.rows()]
    (done,) = [payload for event, payload in rows if event == "level_complete"]
    assert set(done) == {"seconds", "commands", "hints", "bonus"}
    assert (done["bonus"], done["commands"]) == (met, len(lines))
    assert all(set(p) == {"line", "status", "outcome"} for e, p in rows if e == "command")


def test_no_number_is_logged_but_in_a_line_that_was_typed(tmp_path):
    log = EventLog(tmp_path / "events.db")
    app = create_app(log=log, profile="full")
    client = new_client(app, token := "session-token-for-tests")
    client.headers["X-Participant"] = "P001"
    client.post("/api/reset", json={"level": "tcp-2"})
    typed = [f"connect --to {SERVER} --port 80", "explain", "send-ack --to 203.0.113.7 --port 80 --ack 5000001",
             OWN, "wait", RANDOM, "wait", *CUSTOMER_SOLUTION, "explain"]
    for line in typed:
        client.post("/api/command", json={"line": line})
    network = app.state.sessions.get(token).session.network
    stack = network.host("server").tcp
    numbers = {n for f in network.frames for n in (f.segment.seq, f.segment.ack) if n and n > 1} | {stack.next_isn, stack.isn_step}
    assert len(numbers) > 10 and 5000001 in numbers
    payloads = [json.loads(row[5]) for row in log.rows()]
    assert [p.pop("line") for p in payloads if "line" in p] == typed  # what is typed is logged as it was typed
    assert not whole_numbers(payloads) & numbers


def test_level_1_has_no_blocklist():
    (flood,) = play(OWN, level=TCP_LEVEL_1)
    assert len(queue(flood)["half_open"]) == 8 and not {"limit", "blocked"} & set(queue(flood))
    assert flood["output"] == [SENT + "kept 8 and dropped 4"]
