"""Everything a student can do, as plain data."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Union


@dataclass(frozen=True)
class ForgeArpReply:
    """Send a forged ARP reply claiming ``claimed_ip`` is at ``claimed_mac``."""

    sender: str
    target: str
    claimed_ip: str
    claimed_mac: Optional[str] = None


@dataclass(frozen=True)
class Ping:
    """Ask the host at ``dest_ip`` to answer."""

    sender: str
    dest_ip: str


@dataclass(frozen=True)
class Traceroute:
    """List the machines on the way to ``dest_ip``."""

    sender: str
    dest_ip: str


@dataclass(frozen=True)
class SendTraffic:
    """Send a payload from ``sender`` to ``dest_ip``.

    With a ``reply`` it is a connection: the destination answers with it, and the sender's
    connection fails if either direction is lost. When it is ``encrypted``, the engine
    scrambles both before anything on the network records them.
    """

    sender: str
    dest_ip: str
    payload: str
    reply: Optional[str] = None
    encrypted: bool = False


@dataclass(frozen=True)
class SetStaticEntry:
    """Lock an ``ip -> mac`` entry in ``host``'s ARP table (the defence)."""

    host: str
    ip: str
    mac: str


@dataclass(frozen=True)
class SetForwarding:
    """Have ``host`` pass on traffic it intercepts, or drop it."""

    host: str
    on: bool


@dataclass(frozen=True)
class Connect:
    """Open a TCP connection from ``client`` to ``port`` at ``dest_ip``, the honest way."""

    client: str
    dest_ip: str
    port: int


@dataclass(frozen=True)
class Tick:
    """Let one tick pass on a network that speaks TCP. On any other it changes nothing."""


Action = Union[ForgeArpReply, Ping, Traceroute, SendTraffic, SetStaticEntry, SetForwarding, Connect, Tick]
