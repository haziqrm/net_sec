"""Events and the trace of checks behind each one."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Union


@dataclass(frozen=True)
class Step:
    """One check the engine made, and its outcome."""

    check: str
    result: Union[bool, str]


@dataclass(frozen=True)
class Event:
    """Something that happened, with the checks that led to it.

    ``host`` is where it happened. The rest says what it was about, when that applies:
    ``src`` and ``dst`` are the hosts a packet left and reached, ``ip`` and ``mac`` the
    address pair an ARP reply claims (or the address traffic was sent to, and the MAC
    used for it), and ``payload`` the traffic itself. ``hop`` is the host that should have
    received traffic next: its destination, or the gateway on the way there. ``encrypted``
    marks events about encrypted traffic, whose ``payload`` is only ciphertext. ``monitor``
    are the checks an address monitor made on an ARP reply, on a network that has one.
    For TCP, ``count`` is how many packets or connections it is about, ``kept`` how many of
    them a server kept a place for, and ``source`` who the packets said they were from, if
    that was not the sender; ``barred`` is how many it dropped because it blocks that address, and
    ``answered`` how many it answered without keeping a place.
    ``asked`` is how many a command wanted to send, if the sender's link did not carry them all,
    and ``lost`` how many found the link of the host they were for full. ``hosts`` is how many hosts answered a ping.
    ``port`` is the server's, when a connection opened.
    """

    kind: str
    text: str
    host: Optional[str] = None
    trace: tuple[Step, ...] = ()
    src: Optional[str] = None
    dst: Optional[str] = None
    ip: Optional[str] = None
    mac: Optional[str] = None
    payload: Optional[str] = None
    hop: Optional[str] = None
    encrypted: bool = False
    monitor: tuple[Step, ...] = ()
    count: int = 1
    kept: int = 0
    barred: int = 0
    answered: int = 0
    asked: Optional[int] = None
    lost: int = 0
    hosts: int = 0
    source: Optional[str] = None
    port: Optional[int] = None
