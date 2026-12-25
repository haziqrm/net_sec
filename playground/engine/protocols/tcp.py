"""TCP: how a server opens a connection, and what it keeps while it waits.

A server that answers a SYN keeps a record of it, a half-open connection, until the last
part of the handshake arrives or it gives up. It has room for a few of them only.

What is simplified:

- Commands name no source port, so a connection is known by the client's address and the
  server's port. Several half-open ones from one address stand for different source ports.
- Time moves in ticks, one for each ``wait``. A handshake that works takes no time.
- A server without room drops the SYN, and the client fails at once instead of trying again.
- A host that gets a SYN/ACK and does not go on with the handshake says nothing, also when it
  sent the SYN itself and when it never sent one. A real one would send a reset, which frees
  the server's place at once.
- A server with a blocklist counts by the address a packet says it is from, which is all it
  can see. It never takes an address off the list again; a real one would after a while.
- A server with SYN cookies always uses them, and keeps no half-open connection at all. A real
  one starts to when its queue is full. A cookie never gets too old, and a real one also has a
  code for the segment size in it.
- Spoofed packets always arrive: no network on the way checks the source address.
- A server ignores an ACK it was not waiting for. A real one would send a reset.
- Hosts on the internet reach each other directly. TCP on the local network, where ARP
  decides where a packet goes, is not modelled yet.

An event never mentions a sequence number: everybody is told about events. The numbers are in
the frames, which are only shown to a host that saw them.
"""

from __future__ import annotations

import hashlib
import ipaddress
import random
from dataclasses import replace
from typing import Optional

from playground.engine.actions import RANDOM_SOURCE
from playground.engine.events import Event, Step
from playground.engine.protocols.arp import require_host
from playground.engine.protocols.link import arrive, carries, is_full, new_tick, send_out, unsent
from playground.engine.state import Connection, Frame, HalfOpen, Host, Network, Segment

TCP = "TCP"
CLIENT_SEQ = 1000  # every client starts here
RANDOM_NETWORK = ipaddress.IPv4Network("198.18.0.0/15")  # made-up sources; no level has a host in it

# Why a connection was refused (``Network.refused``).
QUEUE_FULL = "queue"
CLOSED = "closed"
NO_HOST = "no_host"
BLOCKED = "blocked"
LINK_FULL = "link"

Result = tuple[Network, tuple[Event, ...]]


def describe(s: Segment) -> str:
    """A segment as one line: "SYN port 80 seq 1000"."""
    ack = "" if s.ack is None else f" ack {s.ack}"
    return f"{s.flags} port {s.port} seq {s.seq}{ack}" + (f" {s.data!r}" if s.data else "")


def carry(net: Network, sender_name: str, source_ip: str, dest_ip: str, segment: Segment,
          batch: Optional[int] = None, takes_room: bool = True) -> Network:
    """Put a segment on the wire. ``source_ip`` is who it says it is from.

    The sender's card sees it, and so does the host at ``dest_ip``, unless its link is full.
    Nobody else does. It takes room on that link, except as the rest of a handshake.
    """
    sender, dest = require_host(net, sender_name), net.host_by_ip(dest_ip)
    if sender.on_lan or (dest is not None and dest.on_lan):
        raise ValueError("TCP on the local network is not available yet.")
    seen = frozenset({sender_name} | ({dest.name} if dest else set()))
    if dest is not None and dest is not sender and takes_room:
        seen = frozenset({sender_name}) if is_full(dest) else seen
        net = arrive(net, dest)
    return net.with_frame(Frame(source_ip, dest_ip, TCP, describe(segment), seen, segment=segment, batch=batch))


def is_blocked(host: Optional[Host], source_ip: str) -> bool:
    """True if ``host`` has this address on its blocklist, and so drops whatever says it is from it."""
    return host is not None and host.tcp is not None and source_ip in host.tcp.blocked


def check_source(net: Network, server: Host, source_ip: str, port: int) -> tuple[Network, Optional[Event]]:
    """Have a server with a blocklist look at who a SYN says it is from, before anything else.

    The event says why it drops the SYN, or is None if the address may go on. An address that
    holds as many half-open connections as it may, and asks for one more, is blocked for good.
    """
    stack = server.tcp
    client = net.host_by_ip(source_ip)
    about = {"host": server.name, "ip": source_ip, "src": server.name, "dst": client.name if client else None}
    if is_blocked(server, source_ip):
        return net, Event("syn_blocked", f"{server.name} has blocked {source_ip}: SYN dropped", trace=(
            Step(f"{source_ip} is on the blocklist", True), Step("decision", "DROP")), **about)
    if stack is None or stack.source_limit is None or not listening(server, port):
        return net, None
    held = sum(e.client_ip == source_ip for e in stack.half_open)
    if held < stack.source_limit:
        return net, None
    net = net.with_host(replace(server, tcp=replace(stack, blocked=(*stack.blocked, source_ip))))
    return net, Event("blocked", f"{server.name} blocks {source_ip}: too many half-open connections", trace=(
        Step(f"half-open connections {source_ip} holds", f"{held} of {stack.source_limit}"),
        Step("it may have another", False), Step("decision", "BLOCK and drop")), **about)


def cookie(net: Network, client_ip: str, port: int) -> int:
    """The number a server with SYN cookies answers this address with, instead of remembering it.

    It is made from the network's seed, so the server can make it again when the ACK comes, and
    only who got the answer knows it. Like any sequence number, it is only ever put in a frame.
    """
    made = hashlib.sha256(f"{net.seed}/{client_ip}/{port}".encode()).digest()
    return int.from_bytes(made[:4], "big") % (2**32 - 1)  # one more still has 32 bits


def answer_with_cookie(net: Network, server: Host, source_ip: str, port: int, seq: int,
                       batch: Optional[int] = None) -> tuple[Network, HalfOpen, Event]:
    """Have a server with SYN cookies answer a SYN. It is not changed by that: nothing is kept.

    What comes back is what the client now knows, for the one that goes on with the handshake.
    """
    client = net.host_by_ip(source_ip)
    entry = HalfOpen(source_ip, port, client_next=seq + 1, server_seq=cookie(net, source_ip, port))
    net = carry(net, server.name, server.ip, source_ip, Segment(port, "SYN/ACK", entry.server_seq, entry.client_next), batch)
    return net, entry, Event("cookie", f"{server.name} answers {source_ip} and keeps no record of it", server.name, (
        Step(f"{server.name} listens on port {port}", True), Step(f"{server.name} uses SYN cookies", True),
        Step("decision", "ANSWER and keep nothing")), src=server.name, dst=client.name if client else None, ip=source_ip)


def receive_syn(net: Network, server: Host, source_ip: str, port: int, seq: int,
                batch: Optional[int] = None) -> tuple[Network, Optional[HalfOpen], Event]:
    """Have a listening ``server`` take a SYN: keep a half-open connection, or drop it if full.

    It answers ``source_ip``, whoever really sent the SYN. With SYN cookies it always answers.
    """
    stack = server.tcp
    if stack.cookies:
        return answer_with_cookie(net, server, source_ip, port, seq, batch)
    used, room = len(stack.half_open), len(stack.half_open) < stack.queue_size
    trace = (Step(f"{server.name} listens on port {port}", True),
             Step("half-open connections", f"{used} of {stack.queue_size}"),
             Step("there is room for another", room))
    client = net.host_by_ip(source_ip)
    about = {"host": server.name, "ip": source_ip, "src": server.name, "dst": client.name if client else None}
    if not room:
        text = f"{server.name} has no room for another half-open connection: SYN from {source_ip} dropped"
        return net, None, Event("syn_dropped", text, trace=(*trace, Step("decision", "DROP")), **about)
    entry = HalfOpen(source_ip, port, client_next=seq + 1, server_seq=stack.next_isn)
    net = net.with_host(replace(server, tcp=replace(
        stack, half_open=(*stack.half_open, entry), next_isn=stack.next_isn + stack.isn_step)))
    net = carry(net, server.name, server.ip, source_ip, Segment(port, "SYN/ACK", entry.server_seq, entry.client_next), batch)
    text = f"{server.name} answers {source_ip} and waits for the last ACK"
    return net, entry, Event("half_open", text, trace=(*trace, Step("decision", "KEEP and answer")), **about)


def receive_ack(net: Network, server: Host, source_ip: str, port: int, ack: int) -> tuple[Network, bool]:
    """Have ``server`` take the last part of a handshake. True if that opened the connection.

    It does if the server is waiting for this address and ``ack`` is the number it sent plus one.
    With SYN cookies it waits for nobody, and makes the number again to compare.
    """
    stack = server.tcp
    if is_blocked(server, source_ip):
        return net, False
    if stack.cookies:
        fits = listening(server, port) and ack == cookie(net, source_ip, port) + 1
        entry = HalfOpen(source_ip, port, CLIENT_SEQ + 1, ack - 1) if fits else None
    else:
        entry = next((e for e in stack.half_open
                      if (e.client_ip, e.port, e.server_seq + 1) == (source_ip, port, ack)), None)
    if entry is None:
        return net, False
    others = tuple(c for c in stack.connections if (c.client_ip, c.port) != (source_ip, port))
    opened = Connection(source_ip, port, entry.client_next, entry.server_seq + 1)
    return net.with_host(replace(server, tcp=replace(
        stack, half_open=tuple(e for e in stack.half_open if e is not entry),
        connections=(*others, opened)))), True


def connect(net: Network, client_name: str, dest_ip: str, port: int) -> Result:
    """Open a connection the honest way: SYN, SYN/ACK, ACK."""
    client = require_host(net, client_name)
    net, fit = send_out(net, client, 1)
    if not fit:
        return net, (unsent(client),)
    server = net.host_by_ip(dest_ip)
    full = is_full(server)
    net = carry(net, client_name, client.ip, dest_ip, Segment(port, "SYN", CLIENT_SEQ))
    events = (Event("syn", f"{client_name} asks {dest_ip} for a connection to port {port}", client_name,
                    src=client_name, dst=server.name if server else None, ip=dest_ip),)

    def fail(net: Network, reason: str, text: str) -> Result:
        net = net.with_timeout(client_name).with_refusal(client_name, reason).with_try(
            client_name, dest_ip, port, reason)
        return net, (*events, Event("connect_failed", f"{client_name} could not connect to {dest_ip}: {text}",
                                    client_name, (Step(f"{client_name} got a SYN/ACK", False),),
                                    src=client_name, dst=server.name if server else None, ip=dest_ip))

    if server is None:
        return fail(net, NO_HOST, "no answer")
    if full:
        events += (Event("link_full", f"{server.name}'s link is full: SYN from {client.ip} lost", server.name, (
            Step(f"packets a tick {server.name}'s link carries", str(server.downlink)), Step("there is room for another", False),
            Step("decision", "LOST")), src=client_name, dst=server.name, ip=client.ip),)
        return fail(net, LINK_FULL, "no answer")
    server = net.host(server.name)
    net, stopped = check_source(net, server, client.ip, port)
    if stopped:
        events += (stopped,)
        return fail(net, BLOCKED, "no answer")
    server = net.host(server.name)
    if not listening(server, port):
        net = carry(net, server.name, server.ip, client.ip, Segment(port, "RST", 0, CLIENT_SEQ + 1))
        return fail(net, CLOSED, f"nothing listens on port {port}")
    net, entry, event = receive_syn(net, server, client.ip, port, CLIENT_SEQ)
    events += (event,)
    if entry is None:
        return fail(net, QUEUE_FULL, "no answer")
    net = carry(net, client_name, client.ip, dest_ip, Segment(port, "ACK", entry.client_next, entry.server_seq + 1),
                takes_room=False)
    net, _ = receive_ack(net, net.host(server.name), client.ip, port, entry.server_seq + 1)
    net = net.with_try(client_name, dest_ip, port)
    known = f"{server.name} made the number again for {client.ip}" if server.tcp.cookies else f"{server.name} was waiting for {client.ip}"
    trace = (Step(known, True),
             Step("the ACK has the number the server sent, plus one", True), Step("decision", "OPEN"))
    return net, (*events, Event("connected", f"{client_name} is connected to {server.name} on port {port}",
                                server.name, trace, src=client_name, dst=server.name, ip=dest_ip, port=port))


def random_sources(net: Network, count: int) -> tuple[str, ...]:
    """``count`` different made-up addresses. The same history gives the same ones, but no two
    floods share theirs: the packets sent so far count too."""
    rng = random.Random(f"{net.seed}/{len(net.frames)}")
    return tuple(str(RANDOM_NETWORK[n]) for n in rng.sample(range(1, RANDOM_NETWORK.num_addresses - 1), count))


def listening(server: Optional[Host], port: int) -> bool:
    """True if there is a host and it takes connections on ``port``."""
    return server is not None and server.tcp is not None and port in server.tcp.ports


def send_syn(net: Network, sender_name: str, dest_ip: str, port: int,
             source_ip: Optional[str] = None, count: int = 1) -> Result:
    """Send ``count`` SYNs and answer nothing. One event sums them up, however many there are.

    Where the sender's link is limited, only those that fit are sent.
    """
    sender, server = require_host(net, sender_name), net.host_by_ip(dest_ip)
    asked = count
    net, count = send_out(net, sender, asked)
    if not count:
        return net, (unsent(sender),)
    if source_ip == RANDOM_SOURCE:
        sources = random_sources(net, count)
    else:
        sources = (source_ip or sender.ip,) * count
    kept, barred, answered, lost, news = 0, 0, 0, 0, ()  # news: the address it blocks now, if it does
    batch = len(net.frames)  # no other flood starts at the same frame
    for source in sources:
        full = server is not None and is_full(net.host(server.name))
        net = carry(net, sender_name, source, dest_ip, Segment(port, "SYN", CLIENT_SEQ), batch)
        if full:
            lost += 1
            continue
        if server is not None:
            net, stopped = check_source(net, net.host(server.name), source, port)
        if server is not None and stopped:
            barred += 1
            news += (stopped,) if stopped.kind == "blocked" else ()
        elif listening(server, port):
            net, _, event = receive_syn(net, net.host(server.name), source, port, CLIENT_SEQ, batch)
            kept += event.kind == "half_open"
            answered += event.kind == "cookie"
        elif server is not None:
            net = carry(net, server.name, server.ip, source, Segment(port, "RST", 0, CLIENT_SEQ + 1), batch)
    if count == asked:
        sent = f"{count} SYN{'' if count == 1 else 's'} sent to {dest_ip} port {port}"
    else:
        sent = f"{count} of {asked} SYNs sent to {dest_ip} port {port} (your link carries {carries(sender.uplink)})"
    about = {"src": sender_name, "dst": server.name if server else None, "ip": dest_ip, "count": count,
             "kept": kept, "barred": barred, "answered": answered, "lost": lost, "asked": None if count == asked else asked,
             "source": None if source_ip == sender.ip else source_ip}
    if server is None:
        return net, (Event("syn_no_host", f"{sent}: no answer", trace=(
            Step(f"a host has the address {dest_ip}", False),), **about),)
    also = f", and its full link lost {lost}" if lost else ""
    if lost == count:
        return net, (Event("syn_lost", f"{sent}: the server's link is full, so {'it was' if count == 1 else 'they were'} lost", server.name, (
            Step(f"packets a tick {server.name}'s link carries", str(server.downlink)), Step("SYNs it lost", str(lost))), **about),)
    if not listening(server, port) and not barred:
        return net, (Event("syn_closed", f"{sent}: nothing listens on that port{also}", server.name, (
            Step(f"{server.name} listens on port {port}", False), Step("decision", "RESET")), **about),)
    after = net.host(server.name).tcp
    if answered:
        return net, (Event("syn_cookies", f"{sent}: the server answered {'it' if count == 1 else answered} and kept nothing{also}", server.name, (
            Step(f"{server.name} listens on port {port}", True), Step(f"{server.name} uses SYN cookies", True),
            Step("SYNs it answered", str(answered)), Step("half-open connections it keeps", "0")), **about),)
    trace = (Step(f"{server.name} listens on port {port}", listening(server, port)), Step("SYNs it kept a place for", str(kept)),
             Step("SYNs it dropped", str(count - lost - kept)),
             Step("half-open connections now", f"{len(after.half_open)} of {after.queue_size}"))
    if after.source_limit is not None:
        trace = (*trace, Step("SYNs it dropped because it blocks the address", str(barred)))
    if lost:
        trace = (*trace, Step("SYNs its full link lost", str(lost)))
    if count == 1:
        did = "kept it and waits for the last ACK" if kept else "had no room and dropped it"
    else:
        did = f"kept {kept} and dropped {count - lost - kept}"
    if barred:
        whose = "your address" if sources[0] == sender.ip else sources[0]
        did = f"dropped it ({whose} is blocked)" if count == 1 else f"{did} ({whose} is blocked)"
    elif after.source_limit is not None and 1 < count - lost != kept:
        did += " (queue full)"
    return net, (*news, Event("syn_sent", f"{sent}: the server {did}{also}", server.name, trace, **about),)


def send_ack(net: Network, sender_name: str, dest_ip: str, port: int, ack: int,
             source_ip: Optional[str] = None) -> Result:
    """Send the last ACK of a handshake that was perhaps never seen.

    When the server ignores it, nothing says whether the address or the number was wrong.
    """
    sender, server = require_host(net, sender_name), net.host_by_ip(dest_ip)
    source = source_ip or sender.ip
    net, fit = send_out(net, sender, 1)
    if not fit:
        return net, (unsent(sender),)
    full = is_full(server)
    net = carry(net, sender_name, source, dest_ip, Segment(port, "ACK", CLIENT_SEQ + 1, ack))
    about = {"src": sender_name, "dst": server.name if server else None, "ip": dest_ip}
    sent = f"ACK sent to {dest_ip} port {port}"
    if server is None:
        return net, (Event("ack_no_host", f"{sent}: no answer", trace=(
            Step(f"a host has the address {dest_ip}", False),), **about),)
    if full:
        return net, (Event("ack_lost", f"{sent}: the server's link is full, so it was lost", server.name, (
            Step(f"packets a tick {server.name}'s link carries", str(server.downlink)), Step("decision", "LOST")), **about),)
    server = net.host(server.name)
    if is_blocked(server, source):
        return net, (Event("ack_blocked", f"{sent}: the server dropped it, because it blocks {source}", server.name, (
            Step(f"{source} is on the blocklist", True), Step("decision", "DROP")), source=None if source == sender.ip else source, **about),)
    opened = False
    if server.tcp is not None:
        net, opened = receive_ack(net, server, source, port, ack)
    trace = (Step(f"{server.name} was waiting for that address and expected that number", opened),
             Step("decision", "OPEN" if opened else "IGNORE"))
    if opened:
        return net, (Event("ack_opened", f"{sent}: the server opened a connection with {source}",
                           server.name, trace, **about),)
    text = (f"{sent}: the server ignored it. It was not waiting for that address "
            "or did not expect that number.")
    return net, (Event("ack_ignored", text, server.name, trace, **about),)


def tick(net: Network) -> Result:
    """Let one tick pass: half-open connections get older, a server gives up on the oldest, and
    links are empty again.

    Only on a network with a host that speaks TCP. On any other, nothing changes, not even the clock.
    """
    speakers = [h for h in net.hosts.values() if h.tcp is not None]
    if not speakers:
        return net, ()
    net, events = new_tick(replace(net, clock=net.clock + 1)), []
    for host in (net.host(h.name) for h in speakers):
        older = tuple(replace(e, age=e.age + 1) for e in host.tcp.half_open)
        kept = tuple(e for e in older if e.age < host.tcp.lifetime)
        net = net.with_host(replace(host, tcp=replace(host.tcp, half_open=kept)))
        gone = len(older) - len(kept)
        if gone:
            text = f"{host.name} gives up on {gone} half-open connection{'' if gone == 1 else 's'}"
            events.append(Event("expired", text, host.name,
                                (Step("ticks it waits for the last ACK", str(host.tcp.lifetime)),), count=gone))
    return net, tuple(events)
