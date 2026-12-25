"""send-ping: a ping that can say it is from someone else.

It acts on the simulated network only, and prints one line however many packets there are.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List

from playground.engine.actions import RANDOM_SOURCE, SendPing
from playground.engine.protocols.arp import require_host
from playground.shell.commands.tcp import MAX_COUNT, Output, address, number, parse_flags, send
from playground.shell.registry import Command, UsageError, register

if TYPE_CHECKING:
    from playground.shell.session import Session

# Why each thing happened, for `explain` and the event log.
PING_WHY: Dict[str, str] = {
    "ping": "A ping asks for an answer, and nothing checks the address it says it is from.",
    "ping_replies": "A host answers the address a ping says it is from. One sent to a broadcast address reaches every "
                    "host on that network, and each of them answers.",
    "ping_no_host": "No host has that address, so nobody answers.",
    "ping_lost": "A link carries only so many packets a tick. When it is full, whatever comes after is lost.",
}


def run_send_ping(session: Session, args: List[str]) -> Output:
    """``send-ping``: ask for answers, which go to whoever the packet says it is from."""
    options = parse_flags(args, ("--to",), ("--from", "--count"))
    ip = address(options, "--to")
    if ip == require_host(session.network, session.attacker).ip:
        raise UsageError("--to is your own address. Try another host.")
    source = address(options, "--from", or_word=RANDOM_SOURCE) if "--from" in options else None
    count = number(options, "--count", 1, MAX_COUNT) if "--count" in options else 1
    return send(session, SendPing(session.attacker, ip, source, count))


register(Command("send-ping", "send-ping --to <ip> [--from <ip>|random] [--count <n>]", "Ask a host for an answer.",
                 run_send_ping, listed_only=True))
