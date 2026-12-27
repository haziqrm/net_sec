"""Immutable network state: Host, TcpStack, Captured, Frame, Monitor, Network."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field, replace
from typing import FrozenSet, Mapping, Optional


@dataclass(frozen=True)
class HalfOpen:
    """A connection a server has answered but not heard the last ACK of.

    ``client_next`` is the sequence number it expects next and ``server_seq`` the one it sent.
    ``age`` is in ticks.
    """

    client_ip: str
    port: int
    client_next: int
    server_seq: int
    age: int = 0


@dataclass(frozen=True)
class Connection:
    """An open connection, as the server has it: the next sequence number each side will send."""

    client_ip: str
    port: int
    client_next: int
    server_next: int


@dataclass(frozen=True)
class TcpStack:
    """What a host that speaks TCP keeps. The rules are in protocols/tcp.py.

    ``ports`` are the ones it listens on. It has room for ``queue_size`` half-open connections
    and gives up on each after ``lifetime`` ticks. ``next_isn`` is the first sequence number
    of its next connection, and ``isn_step`` what it adds for the one after.
    ``source_limit`` is how many half-open connections one address may hold before the server
    blocks it (None: it blocks nobody), and ``blocked`` are the addresses it has blocked.
    With ``cookies`` it keeps no half-open connections, whatever ``queue_size`` is.
    """

    ports: tuple[int, ...] = ()
    queue_size: int = 8
    lifetime: int = 3
    half_open: tuple[HalfOpen, ...] = ()
    connections: tuple[Connection, ...] = ()
    next_isn: int = 5_000_000
    isn_step: int = 64_000
    source_limit: Optional[int] = None
    blocked: tuple[str, ...] = ()
    cookies: bool = False


@dataclass(frozen=True)
class HostGroup:
    """What makes a host stand for a whole network: ``count`` hosts, at its first addresses.

    Each of them answers a ping to the ``broadcast`` address.
    """

    network: str
    broadcast: str
    count: int

    @property
    def members(self) -> tuple[str, ...]:
        """The addresses of the hosts."""
        first = ipaddress.IPv4Network(self.network).network_address
        return tuple(str(first + n) for n in range(1, self.count + 1))


@dataclass(frozen=True)
class Host:
    """A machine with its own ARP cache.

    ``gateway`` is the IP it sends to for addresses outside the LAN. ``on_lan`` is False
    for a machine beyond the gateway, which ARP never reaches. ``forwarding`` says whether
    it passes on traffic it receives that was meant for another host. ``tcp`` is None for a
    host that does not listen for connections; it can still open one. ``uplink`` and
    ``downlink`` are how many packets a tick it can send and get (None: no limit), and ``sent``
    and ``arrived`` how many there were in this tick, those that found the link full included;
    the rules are in protocols/link.py. With a ``group`` it stands for several hosts, and ``ip``
    is the first one's.
    """

    name: str
    ip: str
    mac: str
    arp_table: Mapping[str, str] = field(default_factory=dict)
    static_entries: Mapping[str, str] = field(default_factory=dict)
    gateway: Optional[str] = None
    on_lan: bool = True
    forwarding: bool = False
    tcp: Optional[TcpStack] = None
    uplink: Optional[int] = None
    downlink: Optional[int] = None
    sent: int = 0
    arrived: int = 0
    group: Optional[HostGroup] = None

    def with_arp(self, ip: str, mac: str) -> Host:
        """Return a copy with ``ip -> mac`` set in the ARP table."""
        return replace(self, arp_table={**self.arp_table, ip: mac})

    def with_static(self, ip: str, mac: str) -> Host:
        """Return a copy with a locked ``ip -> mac`` entry (static and in the table)."""
        return replace(
            self,
            arp_table={**self.arp_table, ip: mac},
            static_entries={**self.static_entries, ip: mac},
        )

    def without_static(self, ip: str) -> Host:
        """Return a copy whose entry for ``ip`` is no longer locked. It keeps the entry, as a dynamic one."""
        return replace(self, static_entries={k: v for k, v in self.static_entries.items() if k != ip})


@dataclass(frozen=True)
class Captured:
    """Traffic that ended up at a host it was not meant for."""

    by: str
    src: str
    dest_ip: str
    payload: str
    encrypted: bool = False


BROADCAST = "broadcast"


@dataclass(frozen=True)
class Segment:
    """The TCP part of a frame. ``port`` is the server's, in both directions."""

    port: int
    flags: str
    seq: int
    ack: Optional[int] = None
    data: str = ""


@dataclass(frozen=True)
class Frame:
    """One frame on the wire and the hosts whose network card saw it.

    ``src`` and ``dst`` are addresses (``dst`` may be ``BROADCAST``) and ``kind`` the
    protocol. ``fate`` says what a host that intercepted it did: forwarded or dropped.
    ``segment`` is set on TCP frames. ``batch`` is shared by the frames of one flood.
    """

    src: str
    dst: str
    kind: str
    payload: str
    seen_by: FrozenSet[str]
    encrypted: bool = False
    fate: str = ""
    segment: Optional[Segment] = None
    batch: Optional[int] = None


CHANGED = "changed ethernet address"  # the one kind of alarm there is


@dataclass(frozen=True)
class Alarm:
    """One report of the monitor: ``ip`` was recorded at ``old_mac`` and claimed at ``new_mac``.

    ``action`` names the action that put the reply on the LAN and ``index`` is the order
    the alarms were raised in, from 1.
    """

    kind: str
    ip: str
    old_mac: str
    new_mac: str
    action: str
    index: int


@dataclass(frozen=True)
class Monitor:
    """An address monitor: the pairings it has on record and the alarms it has raised.

    What it does, and what is simplified, is in monitor.py.
    """

    records: Mapping[str, str] = field(default_factory=dict)
    alarms: tuple[Alarm, ...] = ()


@dataclass(frozen=True)
class Network:
    """The whole simulated network at one moment in time."""

    hosts: Mapping[str, Host]
    captured: tuple[Captured, ...] = ()
    clock: int = 0
    seed: int = 0
    frames: tuple[Frame, ...] = ()
    timeouts: tuple[str, ...] = ()  # hosts whose connection failed, once for each failure
    monitor: Optional[Monitor] = None  # most networks have none
    refused: tuple[tuple[str, str], ...] = ()  # TCP connections that failed, as (host, reason)
    # How the last try of each client went, by (client, address, port): "" if it connected, or the reason.
    tried: Mapping[tuple[str, str, int], str] = field(default_factory=dict)

    def host(self, name: str) -> Optional[Host]:
        """Look up a host by name."""
        return self.hosts.get(name)

    def host_by_ip(self, ip: str) -> Optional[Host]:
        """Look up a host by its IP address, or the group it is one of."""
        return next((h for h in self.hosts.values() if h.ip == ip or (h.group and ip in h.group.members)), None)

    def group_at(self, broadcast: str) -> Optional[Host]:
        """Look up the host that stands for the network with this broadcast address."""
        return next((h for h in self.hosts.values() if h.group and h.group.broadcast == broadcast), None)

    def host_by_mac(self, mac: str) -> Optional[Host]:
        """Look up a host by its MAC address."""
        return next((h for h in self.hosts.values() if h.mac == mac), None)

    def with_host(self, host: Host) -> Network:
        """Return a copy with ``host`` added or replaced (keyed by name)."""
        return replace(self, hosts={**self.hosts, host.name: host})

    def with_captured(self, item: Captured) -> Network:
        """Return a copy with ``item`` appended to the captured log."""
        return replace(self, captured=(*self.captured, item))

    def with_frame(self, frame: Frame) -> Network:
        """Return a copy with ``frame`` appended to the frames sent so far."""
        return replace(self, frames=(*self.frames, frame))

    def with_timeout(self, name: str) -> Network:
        """Return a copy that remembers that ``name``'s connection failed."""
        return replace(self, timeouts=(*self.timeouts, name))

    def with_refusal(self, name: str, reason: str) -> Network:
        """Return a copy that remembers why ``name`` could not connect."""
        return replace(self, refused=(*self.refused, (name, reason)))

    def with_try(self, client: str, ip: str, port: int, reason: str = "") -> Network:
        """Return a copy that remembers how ``client``'s last try to connect there went."""
        return replace(self, tried={**self.tried, (client, ip, port): reason})

    def lan(self) -> tuple[Host, ...]:
        """The hosts on the local network: those a broadcast reaches."""
        return tuple(h for h in self.hosts.values() if h.on_lan)
