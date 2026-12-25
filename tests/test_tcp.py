"""TCP in the engine: the handshake, the half-open queue, the tick and networks from data."""

from dataclasses import replace
from functools import partial

import pytest

from playground.engine.actions import Connect, Tick
from playground.engine.engine import apply, run
from playground.engine.goals import check_goal
from playground.engine.protocols.tcp import receive_ack, receive_syn
from playground.engine.scenarios import build_network, office_lan
from playground.engine.state import Connection, Host, TcpStack
from playground.levels.registry import playable
from playground.shell.session import Session

SERVER, CUSTOMER, STRANGER = "203.0.113.7", "203.0.113.50", "198.18.0.1"
SPEC = {
    "server": {"ip": SERVER, "mac": "aa:aa:aa:aa:aa:77", "on_lan": False, "tcp": {"ports": (80,)}},
    "customer": {"ip": CUSTOMER, "mac": "aa:aa:aa:aa:aa:50", "on_lan": False},
    "attacker": {"ip": "203.0.113.99", "mac": "aa:aa:aa:aa:aa:09", "on_lan": False},
}
VISIT = Connect("customer", SERVER, 80)


def internet(**tcp):
    return build_network({**SPEC, "server": {**SPEC["server"], "tcp": {"ports": (80,), **tcp}}})


def flooded(net, count, source=STRANGER):
    """``count`` SYNs that nobody will finish."""
    for _ in range(count):
        net, _, _ = receive_syn(net, net.host("server"), source, 80, 1000)
    return net


def kinds(events):
    return [e.kind for e in events]


# ----- the handshake ------------------------------------------------------------

def test_a_connection_opens_in_three_steps_and_frees_its_place():
    net, events = apply(internet(), VISIT)
    assert kinds(events) == ["syn", "half_open", "connected"]
    assert [(f.src, f.dst, f.payload) for f in net.frames] == [
        (CUSTOMER, SERVER, "SYN port 80 seq 1000"),
        (SERVER, CUSTOMER, "SYN/ACK port 80 seq 5000000 ack 1001"),
        (CUSTOMER, SERVER, "ACK port 80 seq 1001 ack 5000001"),
    ]
    assert all(f.kind == "TCP" and f.segment and f.seen_by == {"customer", "server"} for f in net.frames)
    stack = net.host("server").tcp
    assert stack.half_open == () and stack.connections == (Connection(CUSTOMER, 80, 1001, 5000001),)
    assert net.timeouts == net.refused == ()


def test_each_connection_starts_a_fixed_step_further_and_a_client_has_one():
    net, _ = run(internet(), [VISIT, VISIT, Connect("attacker", SERVER, 80)])
    assert [f.segment.seq for f in net.frames if f.segment.flags == "SYN/ACK"] == [5000000, 5064000, 5128000]
    assert [c.client_ip for c in net.host("server").tcp.connections] == [CUSTOMER, "203.0.113.99"]


@pytest.mark.parametrize("action, reason", [
    (Connect("customer", SERVER, 22), "closed"),
    (Connect("customer", "203.0.113.99", 80), "closed"),
    (Connect("customer", "192.0.2.1", 80), "no_host"),
])
def test_a_connection_to_nothing_fails(action, reason):
    net, events = apply(internet(), action)
    assert kinds(events) == ["syn", "connect_failed"] and net.refused == (("customer", reason),)
    assert check_goal(net, {"type": "connection_failed", "host": "customer"})


@pytest.mark.parametrize("ip, port, ack", [(CUSTOMER, 80, 5000001), (STRANGER, 81, 5000001), (STRANGER, 80, 5000000)])
def test_an_ack_must_fit_what_the_server_is_waiting_for(ip, port, ack):
    net = flooded(internet(), 1)
    assert receive_ack(net, net.host("server"), ip, port, ack) == (net, False)
    after, opened = receive_ack(net, net.host("server"), STRANGER, 80, 5000001)
    assert opened and after.host("server").tcp.half_open == ()


# ----- the queue ------------------------------------------------------------------

@pytest.mark.parametrize("count, refused", [(7, False), (8, True), (12, True)])
def test_a_full_queue_refuses_the_customer(count, refused):
    net = flooded(internet(), count)
    assert len(net.host("server").tcp.half_open) == min(count, 8)
    net, events = apply(net, VISIT)
    assert kinds(events) == (["syn", "syn_dropped", "connect_failed"] if refused else ["syn", "half_open", "connected"])
    assert check_goal(net, {"type": "connection_refused", "host": "customer", "reason": "queue"}) is refused
    assert check_goal(net, {"type": "connection_failed", "host": "customer"}) is refused
    assert not check_goal(net, {"type": "connection_refused", "host": "attacker"})


def test_the_servers_answer_goes_to_the_address_in_the_syn():
    net = flooded(internet(), 1, source=CUSTOMER)
    assert net.frames[-1].dst == CUSTOMER and net.frames[-1].seen_by == {"server", "customer"}
    net = flooded(internet(), 1, source=STRANGER)
    assert net.frames[-1].dst == STRANGER and net.frames[-1].seen_by == {"server"}


def test_events_never_give_a_sequence_number_away():
    net, events = run(flooded(internet(), 7), [VISIT, Connect("customer", SERVER, 22), Tick(), Tick(), Tick()])
    assert "expired" in kinds(events)
    assert not any(n in repr(events) for n in ("5000", "5064", "5448", "1000", "1001"))


# ----- the tick ---------------------------------------------------------------------

def test_half_open_connections_last_three_ticks():
    net, left = flooded(internet(), 8), []
    for _ in range(3):
        net, events = apply(net, Tick())
        left.append((len(net.host("server").tcp.half_open), kinds(events)))
    assert left == [(8, []), (8, []), (0, ["expired"])] and net.clock == 3
    assert events[0].text == "server gives up on 8 half-open connections"


def test_the_flood_keeps_the_customer_out_for_three_waits():
    s = Session(flooded(internet(), 12), scheduled=(VISIT,))
    said = [s.execute("wait")[-1] for _ in range(4)]
    assert ["could not connect" in line or "gives up" in line for line in said] == [True, True, True, False]
    assert s.network.refused == (("customer", "queue"),) * 3 and s.network.clock == 4
    assert said[3] == "[sim] customer is connected to server on port 80"


def test_time_passes_with_nothing_scheduled():
    s = Session(flooded(internet(), 2))
    assert [s.execute("wait") for _ in range(4)] == [
        ["nothing happens"], ["nothing happens"], ["[sim] server gives up on 2 half-open connections"], ["nothing happens"]]
    assert s.network.clock == 4
    assert "gives up" in "\n".join(s.execute("explain"))  # the last thing that did happen


def test_a_tick_changes_nothing_without_tcp():
    net = office_lan()
    assert apply(net, Tick()) == (net, ())
    for level in playable().values():
        if level.id.startswith("arp-"):
            s = level.new_session()
            for line in (*level.solution, "wait", "wait"):
                s.execute(line)
            assert s.network.clock == 0 and s.network.refused == ()


# ----- networks from data --------------------------------------------------------------

def test_a_network_is_built_from_data_afresh_each_time():
    make = partial(build_network, SPEC)
    net = make()
    assert list(net.hosts) == ["server", "customer", "attacker"] and net == make()
    assert net.host("server") == Host("server", SERVER, "aa:aa:aa:aa:aa:77", on_lan=False, tcp=TcpStack(ports=(80,)))
    assert net.host("customer").tcp is None
    flooded(net, 3)
    assert make().host("server").tcp.half_open == () and SPEC["server"]["tcp"] == {"ports": (80,)}


def test_a_misspelt_field_is_an_error():
    with pytest.raises(TypeError):
        build_network({"server": {**SPEC["server"], "tcp": {"port": 80}}})


def test_one_host_can_speak_arp_and_tcp_but_tcp_on_the_lan_says_it_is_not_there_yet():
    net = office_lan()
    net = net.with_host(replace(net.host("server"), tcp=TcpStack(ports=(80,))))
    with pytest.raises(ValueError, match="not available yet"):
        apply(net, Connect("victim", SERVER, 80))
