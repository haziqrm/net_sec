"""TCP commands: connect, send-syn, send-ack.

They act on the simulated network only. Each prints one line, however many packets it sends:
the packets are in the frames. No output has a sequence number the player did not type.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import replace
from typing import TYPE_CHECKING, Dict, List, Tuple

from playground.engine.actions import RANDOM_SOURCE, Action, Connect, SendAck, SendSyn
from playground.engine.engine import apply
from playground.engine.protocols.arp import require_host
from playground.engine.protocols.tcp import BLOCKED, CLOSED, LINK_FULL, NO_HOST, QUEUE_FULL
from playground.shell.registry import Command, UsageError, register

if TYPE_CHECKING:
    from playground.shell.session import Session

Output = Tuple["Session", List[str]]

MAX_COUNT = 100  # every packet is kept
MAX_PORT = 65535
MAX_NUMBER = 2**32 - 1  # TCP numbers have 32 bits

WHY = {
    QUEUE_FULL: "the server has no room for another half-open connection",
    CLOSED: "nothing listens on that port",
    NO_HOST: "no answer",
    BLOCKED: "the server has blocked your address",
    LINK_FULL: "the server's link is full",
}

# Why each thing happened, for `explain` and the event log. Which part of an ACK was wrong is not said.
TCP_WHY: Dict[str, str] = {
    "syn": "A connection opens in three steps: SYN, SYN/ACK, ACK. This is the first.",
    "half_open": "A server keeps a place for each connection it has answered until the last ACK arrives.",
    "cookie": "With SYN cookies a server hides what it needs in the number of its answer, so it has nothing to remember.",
    "syn_dropped": "Every place for a half-open connection was taken, so there was none for this one.",
    "blocked": "The server counts half-open connections for each address and blocks one that has too many.",
    "syn_blocked": "The server drops every packet from an address it has blocked.",
    "connected": "The last ACK arrived and fitted what the server had sent, so the connection is open.",
    "connect_failed": "Without a SYN/ACK from the server there is no connection.",
    "expired": "The last ACK never came, so the server stopped waiting and the place is free again.",
    "syn_sent": "The server answers each SYN it has a place for, and keeps the place until the last ACK arrives.",
    "syn_cookies": "With SYN cookies a server hides what it needs in the number of its answer, so it has nothing to remember.",
    "syn_closed": "A host answers a SYN to a port where nothing listens with a reset.",
    "syn_no_host": "No host has that address, so nobody answers.",
    "ack_opened": "The server was waiting for an ACK, and this one fitted.",
    "ack_ignored": "A server only takes an ACK that fits a half-open connection it has.",
    "ack_blocked": "The server drops every packet from an address it has blocked.",
    "ack_lost": "A link carries only so many packets a tick. When it is full, whatever comes after is lost.",
    "link_full": "A link carries only so many packets a tick. When it is full, whatever comes after is lost.",
    "syn_lost": "A link carries only so many packets a tick. When it is full, whatever comes after is lost.",
    "unsent": "Your own link carries only so many packets a tick. The rest never leaves your machine.",
    "ack_no_host": "No host has that address, so nobody answers.",
}


# ----- arguments -------------------------------------------------------------

def parse_flags(args: List[str], required: Tuple[str, ...], optional: Tuple[str, ...] = ()) -> Dict[str, str]:
    """The value of each flag, in any order: ``--to 203.0.113.7 --port 80``. Each at most once."""
    options: Dict[str, str] = {}
    words = iter(args)
    for flag in words:
        if flag not in (*required, *optional):
            raise UsageError(f"There is no {flag} here.")
        value = next(words, None)
        if value is None or value.startswith("--"):
            raise UsageError(f"{flag} needs a value.")
        if flag in options:
            raise UsageError(f"{flag} is there twice.")
        options[flag] = value
    missing = [flag for flag in required if flag not in options]
    if missing:
        raise UsageError(f"{missing[0]} is missing.")
    return options


def number(options: Dict[str, str], flag: str, low: int, high: int) -> int:
    """The whole number given for ``flag``, from ``low`` to ``high``."""
    text = options[flag]
    if not re.fullmatch(r"[0-9]{1,10}", text) or not low <= int(text) <= high:
        raise UsageError(f"{flag} is a whole number from {low} to {high}.")
    return int(text)


def address(options: Dict[str, str], flag: str, or_word: str = "") -> str:
    """The IP address given for ``flag``, or ``or_word`` if the flag takes that too."""
    text = options[flag]
    if or_word and text == or_word:
        return text
    try:
        return str(ipaddress.IPv4Address(text))
    except ValueError:
        raise UsageError(f"{flag} is an IP address, such as 203.0.113.7{f', or {or_word}' if or_word else ''}.") from None


def destination(session: Session, options: Dict[str, str]) -> Tuple[str, int]:
    """Where to send: an address that is not your own, and a port."""
    ip, port = address(options, "--to"), number(options, "--port", 1, MAX_PORT)
    if ip == require_host(session.network, session.attacker).ip:
        raise UsageError("--to is your own address. Try another host.")
    return ip, port


def send(session: Session, action: Action) -> Output:
    """Do ``action``, which says in one event what came of it."""
    net, events = apply(session.network, action)
    return replace(session, network=net, last_events=events), [events[-1].text]


# ----- commands ------------------------------------------------------------

def run_connect(session: Session, args: List[str]) -> Output:
    """``connect``: open a connection the honest way."""
    ip, port = destination(session, parse_flags(args, ("--to", "--port")))
    new, _ = send(session, Connect(session.attacker, ip, port))
    if new.last_events[-1].kind == "connected":
        return new, [f"connected to {ip} port {port}"]
    if new.last_events[-1].kind == "unsent":
        return new, [new.last_events[-1].text]
    _, reason = new.network.refused[-1]
    return new, [f"could not connect to {ip} port {port}: {WHY[reason]}"]


def run_send_syn(session: Session, args: List[str]) -> Output:
    """``send-syn``: ask for connections and never finish them."""
    options = parse_flags(args, ("--to", "--port"), ("--from", "--count"))
    ip, port = destination(session, options)
    source = address(options, "--from", or_word=RANDOM_SOURCE) if "--from" in options else None
    count = number(options, "--count", 1, MAX_COUNT) if "--count" in options else 1
    return send(session, SendSyn(session.attacker, ip, port, source, count))


def run_send_ack(session: Session, args: List[str]) -> Output:
    """``send-ack``: send the last part of a handshake, for yourself or as someone else."""
    options = parse_flags(args, ("--to", "--port", "--ack"), ("--from",))
    ip, port = destination(session, options)
    source = address(options, "--from") if "--from" in options else None
    return send(session, SendAck(session.attacker, ip, port, number(options, "--ack", 0, MAX_NUMBER), source))


register(Command("connect", "connect --to <ip> --port <n>", "Open a connection.", run_connect, listed_only=True))
register(Command("send-syn", "send-syn --to <ip> --port <n> [--from <ip>|random] [--count <n>]",
                 "Ask for connections, never finish them.", run_send_syn, listed_only=True))
register(Command("send-ack", "send-ack --to <ip> --port <n> [--from <ip>] --ack <n>",
                 "Send the last part of a handshake.", run_send_ack, listed_only=True))
