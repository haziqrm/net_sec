"""The TCP commands: connect, send-syn and send-ack, on networks no level has yet."""

import ipaddress
import re
from dataclasses import replace

import pytest

from playground.engine.actions import RANDOM_SOURCE, Connect, SendSyn
from playground.engine.engine import apply
from playground.engine.goals import check_goal
from playground.engine.protocols.claims import RANDOM_NETWORK, random_sources
from playground.engine.scenarios import build_network, office_lan
from playground.engine.state import TcpStack
from playground.levels.registry import playable
from playground.shell.registry import COMMANDS
from playground.shell.session import Session

SERVER, CUSTOMER, ME = "203.0.113.7", "203.0.113.50", "198.51.100.9"
SPEC = {
    "server": {"ip": SERVER, "mac": "aa:aa:aa:aa:aa:77", "on_lan": False,
               "tcp": {"ports": (80,), "queue_size": 8, "lifetime": 3}},
    "customer": {"ip": CUSTOMER, "mac": "aa:aa:aa:aa:aa:50", "on_lan": False},
    "attacker": {"ip": ME, "mac": "aa:aa:aa:aa:aa:09", "on_lan": False},
}
NAMES = ("connect", "send-syn", "send-ack")
ALLOWED = (*NAMES, "wait", "explain")
VISIT = Connect("customer", SERVER, 80)
SYN = f"send-syn --to {SERVER} --port 80"
ACK = f"send-ack --to {SERVER} --port 80"
CONNECT = f"connect --to {SERVER} --port 80"
IGNORED = (f"ACK sent to {SERVER} port 80: the server ignored it. "
           "It was not waiting for that address or did not expect that number.")
OFFICE_REFUSAL = ["TCP on the local network is not available yet."]


def session(*scheduled, net=None):
    return Session(net or build_network(SPEC), scheduled=scheduled, allowed=ALLOWED)


def waiting(s):
    return s.network.host("server").tcp.half_open


def seen_by_me(s):
    return [f for f in s.network.frames if "attacker" in f.seen_by]


def flags(frames):
    return [f.segment.flags for f in frames]


# ----- connect ---------------------------------------------------------------------

def test_connect_opens_a_connection():
    s = session()
    assert s.execute(CONNECT) == [f"connected to {SERVER} port 80"]
    assert flags(seen_by_me(s)) == ["SYN", "SYN/ACK", "ACK"]
    assert [c.client_ip for c in s.network.host("server").tcp.connections] == [ME] and waiting(s) == ()


@pytest.mark.parametrize("before, line, why, reason", [
    (f"{SYN} --from random --count 8", CONNECT, "80: the server has no room for another half-open connection", "queue"),
    (None, f"connect --to {SERVER} --port 22", "22: nothing listens on that port", "closed"),
    (None, "connect --to 192.0.2.1 --port 80", "80: no answer", "no_host"),
])
def test_connect_says_why_it_failed_and_the_failure_is_yours(before, line, why, reason):
    s = session()
    if before:
        s.execute(before)
    ip = line.split()[2]
    assert s.execute(line) == [f"could not connect to {ip} port {why}"]
    assert s.network.refused == (("attacker", reason),) and s.network.timeouts == ("attacker",)


# ----- the flood -----------------------------------------------------------------------

def test_a_flood_fills_the_queue_and_the_room_comes_back():
    s = session()
    assert s.execute(f"{SYN} --count 12") == [f"12 SYNs sent to {SERVER} port 80: the server kept 8 and dropped 4"]
    left = [len(waiting(s))]
    for _ in range(3):
        s.execute("wait")
        left.append(len(waiting(s)))
    assert left == [8, 8, 8, 0]
    assert s.execute(SYN) == [f"1 SYN sent to {SERVER} port 80: the server kept it and waits for the last ACK"]


def test_one_syn_too_many_is_dropped():
    s = session()
    s.execute(f"{SYN} --count 8")
    assert s.execute(SYN) == [f"1 SYN sent to {SERVER} port 80: the server had no room and dropped it"]


@pytest.mark.parametrize("source", ["", " --from random", f" --from {CUSTOMER}"])
def test_the_customer_is_kept_out_until_the_queue_empties(source):
    s = session(VISIT)
    s.execute(f"{SYN}{source} --count 12")
    refused = []
    for _ in range(4):
        s.execute("wait")
        refused.append(len(s.network.refused))
    assert refused == [1, 2, 3, 3]
    assert check_goal(s.network, {"type": "connection_refused", "host": "customer", "reason": "queue"})
    assert [c.client_ip for c in s.network.host("server").tcp.connections] == [CUSTOMER]


def test_a_flood_of_a_closed_port_or_of_nobody():
    s = session()
    assert s.execute(f"send-syn --to {SERVER} --port 22 --from {CUSTOMER} --count 2") == [
        f"2 SYNs sent to {SERVER} port 22: nothing listens on that port"]
    resets = [f for f in s.network.frames if f.segment.flags == "RST"]
    assert [f.dst for f in resets] == [CUSTOMER] * 2 and flags(seen_by_me(s)) == ["SYN"] * 2
    assert s.execute("send-syn --to 192.0.2.1 --port 80") == ["1 SYN sent to 192.0.2.1 port 80: no answer"]
    assert waiting(s) == () and s.network.refused == ()


# ----- who gets the answer ---------------------------------------------------------------

def test_the_answers_to_your_own_address_come_to_you():
    s = session()
    s.execute(f"{SYN} --count 2")
    assert flags(seen_by_me(s)) == ["SYN", "SYN/ACK"] * 2
    assert len(waiting(s)) == 2  # you do not answer them, not even with a reset


@pytest.mark.parametrize("source", [CUSTOMER, "192.0.2.1", "random"])
def test_the_answers_to_another_address_do_not(source):
    s = session()
    s.execute(f"{SYN} --from {source} --count 3")
    assert flags(seen_by_me(s)) == ["SYN"] * 3
    answers = [f for f in s.network.frames if f.segment.flags == "SYN/ACK"]
    assert [f.dst for f in answers] == [f.src for f in seen_by_me(s)] and ME not in {f.dst for f in answers}
    assert all(("customer" in f.seen_by) is (source == CUSTOMER) for f in answers)


def test_random_sources_differ_and_can_be_repeated():
    net = build_network(SPEC)
    sources = random_sources(net, 100)
    assert len(set(sources)) == 100
    assert all(ipaddress.IPv4Address(ip) in ipaddress.IPv4Network("198.18.0.0/15") for ip in sources)
    assert random_sources(build_network(SPEC), 100) == sources
    assert random_sources(replace(net, seed=1), 100) != sources
    flood, _ = apply(net, SendSyn("attacker", SERVER, 80, RANDOM_SOURCE, 5))
    assert tuple(f.src for f in flood.frames if f.segment.flags == "SYN") == random_sources(net, 5)


def test_no_two_random_floods_share_their_sources():
    floods = []
    for _ in range(2):  # the same history twice
        net = build_network(SPEC)
        for count in (12, 1, 12, 100):  # all in one tick
            before = len(net.frames)
            net, _ = apply(net, SendSyn("attacker", SERVER, 80, RANDOM_SOURCE, count))
            floods.append(tuple(f.src for f in net.frames[before:] if f.segment.flags == "SYN"))
    assert floods[:4] == floods[4:] and net.clock == 0
    assert len({ip for flood in floods[:4] for ip in flood}) == 125


def test_no_host_has_an_address_in_the_random_range():
    networks = [build_network(SPEC), *(level.new_session().network for level in playable().values())]
    assert not [h for net in networks for h in net.hosts.values() if ipaddress.IPv4Address(h.ip) in RANDOM_NETWORK]


# ----- the last part of a handshake ---------------------------------------------------------

@pytest.mark.parametrize("source, flag", [(ME, ""), (CUSTOMER, f" --from {CUSTOMER}")])
def test_the_right_address_and_number_open_a_connection(source, flag):
    s = session()
    s.execute(SYN + flag)
    assert s.execute(f"{ACK} --ack 5000001{flag}") == [
        f"ACK sent to {SERVER} port 80: the server opened a connection with {source}"]
    assert waiting(s) == () and [c.client_ip for c in s.network.host("server").tcp.connections] == [source]


@pytest.mark.parametrize("line", [
    f"{ACK} --ack 5000001",                         # the right number, the wrong address
    f"{ACK} --ack 5000002 --from {CUSTOMER}",       # the other way round
    f"{ACK} --ack 5000000 --from {CUSTOMER}",
])
def test_an_ack_that_does_not_fit_is_ignored_without_saying_why(line):
    s = session()
    s.execute(f"{SYN} --from {CUSTOMER}")
    before = s.network.host("server")
    said = s.execute(line)
    assert said == [IGNORED] and "5000001" not in "\n".join(said + s.execute("explain"))
    assert s.network.host("server") == before


def test_an_ack_to_nobody():
    assert session().execute("send-ack --to 192.0.2.1 --port 80 --ack 1") == ["ACK sent to 192.0.2.1 port 80: no answer"]


# ----- numbers ---------------------------------------------------------------------------

def test_nothing_said_has_a_sequence_number():
    s = session(VISIT)
    said = []
    for line in (CONNECT, f"{SYN} --count 3", f"{SYN} --from random --count 12", CONNECT,
                 f"connect --to {SERVER} --port 22", f"{ACK} --ack 5064001", f"{ACK} --ack 7654321", "wait", "wait", "wait", "wait"):
        said += [*s.execute(line), repr(s.last_events), *s.execute("explain")]
    text = re.sub(r"\d+(\.\d+){3}", "", "\n".join(said))  # addresses are no secret
    numbers = {n for f in s.network.frames for n in (f.segment.seq, f.segment.ack) if n and n > 1}
    assert len(numbers) > 10 and not [n for n in numbers if str(n) in text]


# ----- mistakes ----------------------------------------------------------------------------

NUMBERS = "--{} is a whole number from {} to {}."
PORT, COUNT, ACK_NUMBER = (NUMBERS.format(*x) for x in (("port", 1, 65535), ("count", 1, 100), ("ack", 0, 4294967295)))
AN_ADDRESS = "{} is an IP address, such as 203.0.113.7."
MISTAKES = [
    *((f"{name} {rest}{more}", said) for name, more in (("connect", ""), ("send-syn", ""), ("send-ack", " --ack 1"))
      for rest, said in (
          ("--port 80", "--to is missing."),
          (f"--to {SERVER}", "--port is missing."),
          (f"--to {SERVER} --port 80 --fast 1", "There is no --fast here."),
          (f"{SERVER} --port 80", f"There is no {SERVER} here."),
          ("--to --port 80", "--to needs a value."),
          (f"--to {SERVER} --port 80 --port 81", "--port is there twice."),
          ("--to 203.0.113 --port 80", AN_ADDRESS.format("--to")),
          ("--to server --port 80", AN_ADDRESS.format("--to")),
          (f"--to {ME} --port 80", "--to is your own address. Try another host."),
          *((f"--to {SERVER} --port {port}", PORT) for port in ("0", "-1", "65536", "http", "8.0")),
      )),
    (f"{CONNECT} --count 2", "There is no --count here."),
    (f"{CONNECT} --port", "--port needs a value."),
    *((f"{SYN} --count {count}", COUNT) for count in ("0", "-1", "101", "abc", "1.5")),
    *((f"{SYN} --from {who}", "--from is an IP address, such as 203.0.113.7, or random.") for who in ("anyone", "1.2.3", "Random")),
    (ACK, "--ack is missing."),
    (f"{ACK} --ack 1 --from random", AN_ADDRESS.format("--from")),
    *((f"{ACK} --ack {n}", ACK_NUMBER) for n in ("-1", "abc", "4294967296")),
]


@pytest.mark.parametrize("line, said", MISTAKES)
def test_a_mistake_gets_the_usage_and_what_is_wrong(line, said):
    s = session()
    after, output, status = s.step_with_status(line)
    assert output == [f"usage: {COMMANDS[line.split()[0]].usage}. {said}"] and status == "usage"
    assert after.network is s.network and after.last_events == ()


# ----- where they are not --------------------------------------------------------------------

@pytest.mark.parametrize("line", [CONNECT, f"{SYN} --count 3", f"{SYN} --from random", f"{ACK} --ack 1"])
def test_the_office_network_has_no_tcp_yet(line):
    net = office_lan()
    net = net.with_host(replace(net.host("server"), tcp=TcpStack(ports=(80,))))
    s = session(net=net)
    after, output, status = s.step_with_status(line)
    assert output == OFFICE_REFUSAL and status == "error" and after.network is net


def test_neither_does_a_host_on_it_for_a_player_outside():
    s = session(net=build_network({**SPEC, "customer": {**SPEC["customer"], "on_lan": True}}))
    before = s.network
    assert s.execute(f"{SYN} --from {CUSTOMER}") == OFFICE_REFUSAL and s.network is before


@pytest.mark.parametrize("level_id", [f"arp-{n}" for n in range(1, 7)])
def test_the_arp_levels_do_not_have_them(level_id):
    level = playable()[level_id]
    assert not set(NAMES) & set(level.allowed)
    s = level.new_session()
    assert not [name for name in NAMES if name in "\n".join(s.execute("help"))]
    for line in (CONNECT, SYN, f"{ACK} --ack 1"):
        after, output, status = s.step_with_status(line)
        name = line.split()[0]
        assert status == "unknown" and output == [f"{name} is not a command. {s.offers()}"]
        assert after.network is s.network


def test_they_exist_only_where_a_level_lists_them():
    assert all(COMMANDS[name].listed_only for name in NAMES)
    assert not [name for name in NAMES if name in "\n".join(Session(build_network(SPEC)).execute("help"))]
    listed = "\n".join(session().execute("help"))
    for name in NAMES:
        assert name in listed and session().execute(f"help {name}")[0] == f"usage: {COMMANDS[name].usage}"
