"""Two-way traffic: each direction follows one host's ARP table."""

from dataclasses import replace

import pytest

from playground.engine.actions import ForgeArpReply, SendTraffic
from playground.engine.engine import run
from playground.engine.goals import check_goal
from playground.engine.scenarios import GATEWAY_IP, SERVER_IP, VICTIM_IP, office_lan

ASK, ANSWER = "GET /", "200 OK"
CONNECT = SendTraffic("victim", SERVER_IP, ASK, ANSWER)
FOOL_VICTIM = ForgeArpReply("attacker", "victim", GATEWAY_IP)
FOOL_GATEWAY = ForgeArpReply("attacker", "gateway", VICTIM_IP)


def play(*actions, forwarding=True):
    """The network and the events of the last action."""
    net = office_lan()
    net = net.with_host(replace(net.host("attacker"), forwarding=forwarding))
    net, _ = run(net, actions[:-1])
    return run(net, actions[-1:])


def trips(events):
    return [(e.kind, e.src, e.dst) for e in events]


def test_a_connection_goes_there_and_back_past_the_attacker():
    net, events = play(CONNECT)
    assert trips(events) == [("delivered", "victim", "server"), ("delivered", "server", "victim")]
    assert [e.hop for e in events] == ["gateway", "victim"]
    assert net.captured == () and net.timeouts == ()
    assert not any("attacker" in f.seen_by for f in net.frames)


def test_the_victims_table_decides_only_the_way_out():
    net, events = play(FOOL_VICTIM, CONNECT)
    assert trips(events) == [("intercepted", "victim", "attacker"), ("forwarded", "attacker", "server"),
                             ("delivered", "server", "victim")]
    assert [(c.src, c.dest_ip, c.payload) for c in net.captured] == [("victim", SERVER_IP, ASK)]


def test_the_gateways_table_decides_only_the_way_back():
    net, events = play(FOOL_GATEWAY, CONNECT)
    assert trips(events) == [("delivered", "victim", "server"), ("intercepted", "server", "attacker"),
                             ("forwarded", "attacker", "victim")]
    assert [(c.src, c.dest_ip, c.payload) for c in net.captured] == [("server", VICTIM_IP, ANSWER)]
    assert net.timeouts == ()


def test_both_tables_put_the_attacker_in_the_middle():
    net, _ = play(FOOL_VICTIM, FOOL_GATEWAY, CONNECT)
    assert [c.src for c in net.captured] == ["victim", "server"] and net.timeouts == ()


@pytest.mark.parametrize("fool, taken", [(FOOL_VICTIM, ["victim"]), (FOOL_GATEWAY, ["server"])])
def test_without_forwarding_the_connection_fails(fool, taken):
    net, events = play(fool, CONNECT, forwarding=False)
    assert events[-1].kind == "timeout" and "timed out" in events[-1].text
    assert "forwarded" not in [e.kind for e in events]
    assert [c.src for c in net.captured] == taken  # a request that is dropped gets no reply
    assert check_goal(net, {"type": "connection_failed", "host": "victim"})
    assert net.frames[-1].fate == "dropped"


def test_the_trace_says_why_the_gateway_was_involved():
    _, events = play(CONNECT)
    checks = {s.check: s.result for s in events[0].trace}
    assert checks["so it is sent to the gateway"] == GATEWAY_IP
    assert checks[f"{SERVER_IP} is on victim's own network"] is False
