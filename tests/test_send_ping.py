"""send-ping and a host that stands for a whole network, on a map no level has."""

import json
import re
from dataclasses import replace
from functools import partial

import pytest

from playground.engine.actions import Connect, SendPing
from playground.engine.engine import apply
from playground.engine.scenarios import build_network, office_lan
from playground.levels.level import GoalStep, Level
from playground.levels.registry import playable
from playground.server.view import run_line, snapshot
from playground.shell.commands.ping import PING_WHY
from playground.shell.commands.tcp import MAX_COUNT
from playground.shell.registry import COMMANDS
from playground.shell.session import Session

SERVER, CUSTOMER, ME, ALL, ONE = "203.0.113.7", "203.0.113.50", "192.0.2.9", "198.51.100.255", "198.51.100.3"
SPEC = {
    "server": {"ip": SERVER, "mac": "aa:aa:aa:aa:aa:77", "on_lan": False, "downlink": 6, "tcp": {"ports": (80,)}},
    "customer": {"ip": CUSTOMER, "mac": "aa:aa:aa:aa:aa:50", "on_lan": False},
    "attacker": {"ip": ME, "mac": "aa:aa:aa:aa:aa:09", "on_lan": False, "uplink": 3},
    "echoes": {"ip": "198.51.100.1", "mac": "aa:aa:aa:aa:aa:51", "on_lan": False,
               "group": {"network": "198.51.100.0/24", "broadcast": ALL, "count": 8}},
}
LEVEL = Level(
    id="test-ping", title="Test: ping", goal_text="Keep the customer out.",
    goal_steps=(GoalStep("Refused", {"type": "connection_refused", "host": "customer", "reason": "link"}),),
    allowed=("send-ping", "send-syn", "wait", "explain"), scenario=partial(build_network, SPEC),
    scheduled=(Connect("customer", SERVER, 80),), attacker="attacker",
    roles={"server": "Server", "customer": "Customer", "attacker": "You", "echoes": "Echoes"},
    layout={"customer": (0, 0), "attacker": (0, 100), "server": (200, 0), "echoes": (200, 100)}, junctions={"net": (100, 50)},
    links=tuple((f"{name}-net", name, "net") for name in SPEC), solution=(),
    known=frozenset({"server", "customer", "echoes"}), show_tcp=frozenset({"server"}),
)
PING = f"send-ping --to {ALL}"


def ping(net=None, to=ALL, source=None, count=1):
    return apply(net or build_network(SPEC), SendPing("attacker", to, source, count))


def play(*lines, level=LEVEL):
    s, out = level.new_session(), []
    for line in lines:
        s, r = run_line(level, s, line)
        out.append(r)
    return out


def said(response):
    return response["output"][0], response["feedback"]["message"]


# ----- the engine ---------------------------------------------------------------------------

def test_every_host_of_the_network_answers_the_claimed_source():
    net, events = ping(source=SERVER)
    assert [(e.kind, e.src, e.dst, e.count, e.lost) for e in events] == [
        ("ping", "attacker", "echoes", 1, 0), ("ping_replies", "echoes", "server", 8, 2)]
    assert (net.host("server").arrived, net.host("attacker").sent, events[-1].hosts) == (8, 1, 8)
    assert [f.src for f in net.frames] == [SERVER, *(f"198.51.100.{n}" for n in range(1, 9))]
    assert ["server" in f.seen_by for f in net.frames[1:]] == [True] * 6 + [False] * 2


@pytest.mark.parametrize("to, hosts", [(ALL, 8), ("198.51.100.1", 1), ("198.51.100.8", 1), (CUSTOMER, 1)])
def test_how_many_answer_depends_on_the_address(to, hosts):
    net, events = ping(to=to)
    assert (events[-1].hosts, events[-1].count, events[-1].dst) == (hosts, hosts, "attacker")


@pytest.mark.parametrize("to", ["198.51.100.9", "198.51.100.0", "203.0.113.255", "192.0.2.1"])
def test_nobody_answers_from_an_address_without_a_host(to):
    net, events = ping(to=to, source=SERVER)
    assert [e.kind for e in events] == ["ping_no_host"] and net.host("server").arrived == 0
    assert (net.host("attacker").sent, len(net.frames)) == (1, 1)


def test_the_uplink_limits_the_pings_not_the_answers():
    net, events = ping(source=SERVER, count=5)
    assert (events[0].count, events[0].asked, events[-1].count, events[-1].lost) == (3, 5, 24, 18)
    after, events = ping(net, source=SERVER)
    assert [e.kind for e in events] == ["unsent"] and after == net


def test_a_ping_can_find_the_link_full_too():
    net, _ = ping(source=SERVER)
    net, events = ping(net, to=SERVER)
    assert [e.kind for e in events] == ["ping_lost"] and net.host("server").arrived == 9


def test_random_sources_are_different_and_nobody_is_there():
    net, events = ping(source="random", count=3)
    assert len({f.src for f in net.frames if f.payload == "echo request"}) == 3
    assert events[-1].dst is None and net.host("server").arrived == 0


def test_a_host_that_pings_itself_uses_no_link():
    net, events = ping(to=SERVER, source=SERVER)
    assert events[-1].count == 1 and net.host("server").arrived == 1  # only the ping


def test_a_syn_to_one_of_the_hosts_is_answered_from_its_address():
    (r,) = play(f"send-syn --to {ONE} --port 80")
    assert [(f["src"], f["flags"]) for f in r["snapshot"]["frames"]] == [(ME, "SYN"), (ONE, "RST")]


def test_it_is_for_the_internet_only():
    with pytest.raises(ValueError, match="local network"):
        apply(office_lan(), SendPing("attacker", SERVER))


# ----- what the player reads --------------------------------------------------------------------

@pytest.mark.parametrize("line, output, message", [
    (f"{PING} --from {SERVER}",
     f"1 ping sent to {ALL}: 8 hosts sent 8 replies to {SERVER}, whose link was full and lost 2",
     "All 8 hosts replied. Their 8 replies went to the server, the claimed source, not to you. "
     "The server's link carried 6 of 6 packets this tick and lost 2."),
    (PING, f"1 ping sent to {ALL}: 8 hosts sent 8 replies to you",
     "All 8 hosts replied, to you, not to the server: the ping had your own address as the source."),
    (f"send-ping --to {ONE} --from {SERVER}", f"1 ping sent to {ONE}: 1 host sent 1 reply to {SERVER}",
     "One host replied. Its reply went to the server, the claimed source, not to you. "
     "The server's link carried 1 of 6 packets this tick."),
    (f"{PING} --from random --count 5",
     f"3 of 5 pings sent to {ALL} (your link carries 3 packets a tick): 8 hosts sent 24 replies to the claimed addresses",
     "3 of 5 pings left your machine: your link carries 3 packets a tick. All 8 hosts replied. Their 24 replies "
     "went to the claimed addresses, not to you."),
    ("send-ping --to 192.0.2.1", "1 ping sent to 192.0.2.1: no answer", "No host answers at 192.0.2.1."),
])
def test_what_is_said(line, output, message):
    (r,) = play(line)
    assert said(r) == (output, message) and len(r["output"]) == 1
    assert r["feedback"]["hint"] == "The next `wait` ends this tick, and every link is empty again."


def test_the_customer_is_kept_out_for_one_tick():
    out = play(f"{PING} --from {SERVER}", "wait", "wait")
    assert [r["snapshot"]["flows"][0]["reason"] for r in out] == [None, "link", None]
    assert [r["snapshot"]["goal"]["met"] for r in out] == [False, True, True]


@pytest.mark.parametrize("line", [PING, f"{PING} --from {ME}", f"{PING} --from random --count 3",
                                  f"send-ping --to {ONE} --from {SERVER} --count 3", f"{PING} --from {CUSTOMER}"])
def test_other_pings_do_not_keep_it_out(line):
    assert not any(r["snapshot"]["goal"]["met"] for r in play(line, "wait"))


def test_the_packets_are_two_batches_on_the_map():
    (r,) = play(f"{PING} --from {SERVER}")
    assert [(a["from"], a["to"], a["label"], a["outcome"]) for a in r["animations"]] == [
        ("attacker", "echoes", "echo request", "echo"), ("echoes", "server", "echo reply x8", "lost")]
    (r,) = play(PING)
    assert [a["outcome"] for a in r["animations"]] == ["echo", "echo_reply"]


def test_the_packet_panel_has_what_you_sent_and_what_came_to_you():
    (r,) = play(f"{PING} --from {SERVER} --count 2")
    assert [(f["src"], f["dst"], f["type"], f["payload"], f.get("count")) for f in r["snapshot"]["frames"]] == [
        (SERVER, ALL, "ICMP", "echo request", 2)]
    (r,) = play(PING)
    assert [(f["payload"], f.get("count"), f.get("sources")) for f in r["snapshot"]["frames"]] == [
        ("echo request", None, None), ("echo reply", 8, 8)]


def test_the_map_has_the_range_and_how_many():
    snap = snapshot(LEVEL.new_session(), LEVEL)
    hosts = {h["name"]: h for h in snap["topology"]["hosts"]}
    assert hosts["echoes"]["ip"] == "198.51.100.0/24" and hosts["echoes"]["group"] == {"count": 8, "broadcast": ALL}
    assert not any("group" in h for name, h in hosts.items() if name != "echoes")


def test_every_event_has_a_reason():
    lines = (f"{PING} --from {SERVER}", f"send-ping --to {SERVER}", "wait", "send-ping --to 192.0.2.1")
    seen = {e["kind"]: e["why"] for r in play(*lines) for e in r["events"]}
    assert set(PING_WHY) <= set(seen) and all(seen.values()) and not re.search(r"\d", " ".join(PING_WHY.values()))


# ----- how it is written, and where it is not ------------------------------------------------------

@pytest.mark.parametrize("rest, why", [
    ("", "--to is missing."), ("--to 1.2", "--to is an IP address, such as 203.0.113.7."),
    (f"--to {ME}", "--to is your own address. Try another host."), (f"--to {ALL} --port 80", "There is no --port here."),
    (f"--to {ALL} --from me", "--from is an IP address, such as 203.0.113.7, or random."),
    *((f"--to {ALL} --count {n}", f"--count is a whole number from 1 to {MAX_COUNT}.") for n in (0, 101, "x")),
])
def test_a_mistake_gets_the_usage(rest, why):
    s = LEVEL.new_session()
    after, output, status = s.step_with_status(f"send-ping {rest}")
    assert output == [f"usage: send-ping --to <ip> [--from <ip>|random] [--count <n>]. {why}"] and status == "usage"
    assert after.network is s.network


@pytest.mark.parametrize("level_id", [f"arp-{n}" for n in range(1, 7)] + ["tcp-1", "tcp-2"])
def test_it_exists_only_where_a_level_lists_it(level_id):
    assert COMMANDS["send-ping"].listed_only and "send-ping" not in "\n".join(Session(build_network(SPEC)).execute("help"))
    s = playable()[level_id].new_session()
    _, output, status = s.step_with_status(f"{PING}")
    assert status == "unknown" and "send-ping is not a command." in output[0]
    assert "limits" not in json.dumps(snapshot(s, playable()[level_id]))
