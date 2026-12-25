"""TCP in the engine: the handshake, the half-open queue, the tick and networks from data."""

from dataclasses import replace
from functools import partial

import pytest

from playground.engine.actions import Connect, SendAck, SendSyn, Tick
from playground.engine.engine import apply, run
from playground.engine.goals import check_goal
from playground.engine.protocols.tcp import check_source, cookie, receive_ack, receive_syn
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


# ----- a blocklist ---------------------------------------------------------------------------

ME = "203.0.113.99"


def server(net):
    return net.host("server").tcp


def syns(net, count=1, source=None, port=80):
    net, events = apply(net, SendSyn("attacker", SERVER, port, source, count))
    return net, events


def test_without_a_limit_nobody_is_blocked():
    net, events = syns(internet(), 12)
    assert (server(net).source_limit, server(net).blocked, len(server(net).half_open)) == (None, (), 8)
    assert kinds(events) == ["syn_sent"] and (events[0].kept, events[0].barred) == (8, 0)


def test_the_syn_over_the_limit_blocks_its_address():
    net, events = syns(internet(source_limit=4), 4)
    assert server(net).blocked == () and kinds(events) == ["syn_sent"]
    net, events = syns(net)
    assert server(net).blocked == (ME,) and len(server(net).half_open) == 4
    assert kinds(events) == ["blocked", "syn_sent"] and (events[1].kept, events[1].barred) == (0, 1)
    net, events = syns(net, 3)  # blocked already
    assert kinds(events) == ["syn_sent"] and (events[0].kept, events[0].barred) == (0, 3)
    assert server(net).blocked == (ME,)


def test_a_blocked_address_gets_no_answer_on_any_port():
    net, _ = syns(internet(source_limit=1), 2)
    before = len(net.frames)
    for port in (80, 443):
        net, events = syns(net, port=port)
        assert events[-1].barred == 1 and events[-1].kind == "syn_sent"
    net, events = apply(net, SendAck("attacker", SERVER, 80, server(net).half_open[0].server_seq + 1))
    assert kinds(events) == ["ack_blocked"] and server(net).connections == ()
    net, events = apply(net, Connect("attacker", SERVER, 443))
    assert kinds(events) == ["syn", "syn_blocked", "connect_failed"] and net.refused == (("attacker", "blocked"),)
    assert all(f.src == ME for f in net.frames[before:])


def test_a_block_outlasts_the_half_open_connections():
    net, _ = syns(internet(source_limit=4), 5)
    for _ in range(4):
        net, _ = apply(net, Tick())
    assert server(net).half_open == () and server(net).blocked == (ME,)
    assert syns(net)[1][-1].barred == 1


def test_a_closed_port_blocks_nobody():
    net, events = syns(internet(source_limit=1), 5, port=443)
    assert kinds(events) == ["syn_closed"] and server(net).blocked == ()


def test_a_finished_connection_does_not_count():
    net = internet(source_limit=1)
    for _ in range(3):
        net, events = apply(net, VISIT)
        assert events[-1].kind == "connected"
    assert server(net).blocked == ()


def test_an_address_is_judged_by_what_the_packet_says():
    net, _ = syns(internet(source_limit=4), 5, CUSTOMER)
    assert server(net).blocked == (CUSTOMER,)
    net, _ = apply(net, VISIT)
    assert net.refused == (("customer", "blocked"),)
    assert check_source(net, net.host("server"), ME, 80) == (net, None)


@pytest.mark.parametrize("reason, met", [
    ("queue", False), ("blocked", True), (("queue", "blocked"), True), (["blocked"], True), (["queue", "closed"], False),
    ([], False), (None, True),
])
def test_a_refusal_can_have_one_of_several_reasons(reason, met):
    net = internet().with_refusal("customer", "blocked")
    assert check_goal(net, {"type": "connection_refused", "host": "customer", "reason": reason}) is met


def test_whether_an_address_is_blocked_is_a_goal():
    net, _ = syns(internet(source_limit=1), 2)
    assert check_goal(net, {"type": "address_not_blocked", "host": "attacker"}) is False
    assert check_goal(net, {"type": "address_not_blocked", "host": "customer"}) is True
    assert check_goal(office_lan(), {"type": "address_not_blocked", "host": "victim"}) is True


# ----- SYN cookies ---------------------------------------------------------------------------

def test_with_cookies_a_flood_leaves_the_server_as_it_was():
    before = internet(cookies=True, queue_size=2)
    for source in (None, "random", CUSTOMER):
        net, events = syns(before, 12, source)
        assert net.host("server") == before.host("server")
        assert kinds(events) == ["syn_cookies"] and (events[0].answered, events[0].kept) == (12, 0)
        assert sum(f.segment.flags == "SYN/ACK" for f in net.frames) == 12


def test_with_cookies_a_connection_still_opens():
    net, events = run(internet(cookies=True, queue_size=0), [VISIT])
    assert kinds(events) == ["syn", "cookie", "connected"]
    made = cookie(net, CUSTOMER, 80)
    assert [f.segment.seq for f in net.frames if f.segment.flags == "SYN/ACK"] == [made]
    assert server(net).half_open == () and server(net).connections == (Connection(CUSTOMER, 80, 1001, made + 1),)


def test_a_cookie_is_made_from_the_seed_the_address_and_the_port():
    net = internet(cookies=True)
    made = {cookie(net, CUSTOMER, 80), cookie(net, ME, 80), cookie(net, CUSTOMER, 81), cookie(replace(net, seed=1), CUSTOMER, 80)}
    assert len(made) == 4 and cookie(net, CUSTOMER, 80) == cookie(syns(net, 5)[0], CUSTOMER, 80)


def test_an_ack_opens_a_connection_only_with_the_cookie_of_its_address():
    net, _ = syns(internet(cookies=True), 1)
    for source, ack in ((CUSTOMER, 5_000_001), (CUSTOMER, cookie(net, ME, 80) + 1), (CUSTOMER, cookie(net, CUSTOMER, 80)), (None, 0)):
        after, events = apply(net, SendAck("attacker", SERVER, 80, ack, source))
        assert kinds(events) == ["ack_ignored"] and after.host("server") == net.host("server")
    after, events = apply(net, SendAck("attacker", SERVER, 80, cookie(net, ME, 80) + 1))
    assert kinds(events) == ["ack_opened"] and server(after).connections[0].client_ip == ME
    assert not receive_ack(net, net.host("server"), ME, 81, cookie(net, ME, 81) + 1)[1]  # nothing listens there


# ----- limited links --------------------------------------------------------------------------

def narrow(up=None, down=None, **tcp):
    server_spec = {**SPEC["server"], "tcp": {"ports": (80,), **tcp}, "downlink": down}
    return build_network({**SPEC, "server": server_spec, "attacker": {**SPEC["attacker"], "uplink": up}})


def test_commands_in_a_tick_share_the_uplink():
    net, events = syns(narrow(up=3), 2)
    assert (events[-1].count, events[-1].asked) == (2, None)
    net, events = syns(net, 12, "random")
    assert (events[-1].count, events[-1].asked) == (1, 12)
    before = net
    for action in (SendSyn("attacker", SERVER, 80), Connect("attacker", SERVER, 80), SendAck("attacker", SERVER, 80, 1)):
        after, events = apply(before, action)
        assert after == before and kinds(events) == ["unsent"]
    net, _ = apply(net, Tick())
    assert (net.host("attacker").sent, syns(net, 12)[1][-1].count) == (0, 3)


def test_a_connection_counts_as_one_packet():
    net, _ = apply(narrow(up=3, down=6), Connect("attacker", SERVER, 80))
    assert (net.host("attacker").sent, net.host("server").arrived) == (1, 1)


def test_packets_that_find_the_link_full_are_lost():
    net, events = syns(narrow(down=6, cookies=True), 8)
    assert (events[-1].answered, events[-1].lost, net.host("server").arrived) == (6, 2, 8)
    asked = [f for f in net.frames if f.segment.flags == "SYN"]
    assert [("server" in f.seen_by) for f in asked] == [True] * 6 + [False] * 2
    net, events = apply(net, VISIT)
    assert kinds(events) == ["syn", "link_full", "connect_failed"] and net.refused == (("customer", "link"),)
    net, _ = apply(net, Tick())
    net, events = apply(net, VISIT)
    assert net.host("server").arrived == 1 and kinds(events)[-1] == "connected"


def test_exactly_as_many_as_fit_leave_no_room_for_the_next():
    net, events = syns(narrow(down=6, cookies=True), 6)
    assert events[-1].lost == 0
    assert kinds(apply(net, VISIT)[1]) == ["syn", "link_full", "connect_failed"]


def test_without_limits_nothing_is_counted():
    net, events = syns(internet(), 12)
    assert all((h.sent, h.arrived) == (0, 0) for h in net.hosts.values())
    assert (events[-1].asked, events[-1].lost) == (None, 0)
