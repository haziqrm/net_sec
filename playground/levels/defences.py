"""The defences in force on a running network, in words, and what an edit did, in words.

A level describes its own defences. After an edit there may be fewer, or others: those are
described here, by the same mechanisms, for whichever host has them. ``as_played`` gives the
level with the defences that are in force now, so whatever is said from it is true.
"""

from __future__ import annotations

from dataclasses import replace

from playground.engine.edits import (
    Edit, LockEntry, Schedule, SetEncryption, SetLink, SetMonitor, SetTcp, UnlockEntry, defences_on,
)
from playground.engine.state import Network
from playground.levels.arp_level3 import ARP_LEVEL_3
from playground.levels.arp_level4 import ARP_LEVEL_4
from playground.levels.arp_level5 import ARP_LEVEL_5
from playground.levels.level import PREVENT, Defence, Level
from playground.levels.tcp_level3 import TCP_LEVEL_3


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _count(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


def described(level: Level, edit: Edit) -> Defence:
    """The defence that ``edit`` turns on, in this level's names for its hosts."""
    if isinstance(edit, LockEntry):
        entry = f"{level.whose(edit.host)} entry for {level.say(edit.of)}"
        return replace(
            ARP_LEVEL_3.defence, line=f"{_cap(entry)} is set by hand. ARP cannot change it.",
            status=f"Defended, {entry} is locked",
            rejected=f"Rejected: {level.whose(edit.host)} entry for {{ip}} is static (locked), so it ignores your reply.",
            on=(edit,), off=(UnlockEntry(edit.host, edit.of),))
    if isinstance(edit, SetMonitor):
        return replace(ARP_LEVEL_4.defence, status="Monitored, every ARP reply is checked")
    if isinstance(edit, SetEncryption):
        who = level.say(edit.host)
        return replace(
            ARP_LEVEL_5.defence, line=f"The traffic {who} starts is encrypted, and so are the replies.",
            status=f"Protected, {level.whose(edit.host)} traffic is encrypted",
            on=(edit,), off=(SetEncryption(edit.host, False),))
    if isinstance(edit, SetTcp) and edit.field == "cookies":
        who = level.say(edit.host)
        return replace(
            TCP_LEVEL_3.defence, line=f"{_cap(who)} keeps nothing for a half-open connection.",
            status=f"Defended, {who} keeps no records", on=(edit,), off=(SetTcp(edit.host, "cookies", False),))
    if isinstance(edit, SetTcp) and edit.field == "source_limit":
        who, held = level.say(edit.host), _count(edit.value, "half-open connection")
        return Defence(
            name="Source blocklist", label=PREVENT,
            line=f"{_cap(who)} blocks an address that asks for more than {held}.",
            status=f"Defended, {who} blocks greedy addresses",
            rejected="{host} has blocked {ip} and drops every packet from it.",
            why=f"{_cap(who)} lets one address hold {held}. If it asks for another, {who} blocks the address and "
                "drops every later packet from it.",
            on=(edit,), off=(SetTcp(edit.host, "source_limit", None),))
    raise ValueError(f"{edit!r} turns no defence on")


def in_force(level: Level, net: Network, schedule: Schedule) -> tuple[Defence, ...]:
    """The defences there are now: the level's own first, in its words, then any others."""
    now = defences_on(net, schedule)
    own = tuple(d for d in level.defences if set(d.on) <= set(now))
    said = {edit for d in own for edit in d.on}
    return (*own, *(described(level, edit) for edit in now if edit not in said))


def as_played(level: Level, net: Network, schedule: Schedule) -> Level:
    """The level with the defences in force now; the same level if those are its own."""
    defences = in_force(level, net, schedule)
    if defences == level.defences:
        return level
    first, more = (defences[0], defences[1:]) if defences else (None, ())
    if first and not first.status and first.on:  # it was not the one under the map
        first = replace(first, status=described(level, first.on[0]).status)
    return replace(level, defence=first, more_defences=more)


def says(level: Level, edit: Edit) -> str:
    """What is so after ``edit``, in one line for a list of edits."""
    if isinstance(edit, (LockEntry, UnlockEntry)):
        is_now = "is locked" if isinstance(edit, LockEntry) else "is not locked"
        return f"{_cap(level.whose(edit.host))} entry for {level.say(edit.of)} {is_now}"
    if isinstance(edit, SetMonitor):
        return f"The address monitor is {'on' if edit.on else 'off'}"
    if isinstance(edit, SetEncryption):
        return f"{_cap(level.whose(edit.host))} traffic is {'' if edit.on else 'not '}encrypted"
    who = _cap(level.say(edit.host))
    if isinstance(edit, SetLink):
        what = "send" if edit.way == "out" else "get"
        return f"{who} can {what} " + ("any number of packets a tick" if edit.limit is None
                                       else f"{_count(edit.limit, 'packet')} a tick")
    if edit.field == "cookies":
        return f"{who} {'uses' if edit.value else 'does not use'} SYN cookies"
    if edit.field == "queue_size":
        return f"{who} has room for {_count(edit.value, 'half-open connection')}"
    if edit.field == "lifetime":
        return f"{who} waits {_count(edit.value, 'tick')} for the last ACK"
    if edit.value is None:
        return f"{who} blocks no address"
    return f"{who} blocks an address that asks for more than {_count(edit.value, 'half-open connection')}"
