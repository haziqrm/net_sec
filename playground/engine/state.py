"""Immutable network state: Host, Captured, Frame, Monitor, Network."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import FrozenSet, Mapping, Optional


@dataclass(frozen=True)
class Host:
    """A machine with its own ARP cache.

    ``gateway`` is the IP it sends to for addresses outside the LAN. ``on_lan`` is False
    for a machine beyond the gateway, which ARP never reaches. ``forwarding`` says whether
    it passes on traffic it receives that was meant for another host.
    """

    name: str
    ip: str
    mac: str
    arp_table: Mapping[str, str] = field(default_factory=dict)
    static_entries: Mapping[str, str] = field(default_factory=dict)
    gateway: Optional[str] = None
    on_lan: bool = True
    forwarding: bool = False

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
class Frame:
    """One frame on the wire and the hosts whose network card saw it.

    ``src`` and ``dst`` are addresses (``dst`` may be ``BROADCAST``) and ``kind`` the
    protocol. ``fate`` says what a host that intercepted it did: forwarded or dropped.
    """

    src: str
    dst: str
    kind: str
    payload: str
    seen_by: FrozenSet[str]
    encrypted: bool = False
    fate: str = ""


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

    def host(self, name: str) -> Optional[Host]:
        """Look up a host by name."""
        return self.hosts.get(name)

    def host_by_ip(self, ip: str) -> Optional[Host]:
        """Look up a host by its IP address."""
        return next((h for h in self.hosts.values() if h.ip == ip), None)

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

    def lan(self) -> tuple[Host, ...]:
        """The hosts on the local network: those a broadcast reaches."""
        return tuple(h for h in self.hosts.values() if h.on_lan)
