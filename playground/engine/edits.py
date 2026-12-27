"""Changes to a running network that nobody on it makes: a lock set by hand, a defence switched off.

An edit is plain data with a JSON form, so a list of them can be saved and loaded. It names
hosts, never their addresses. ``apply_edit`` takes the network and the traffic still to come
(the schedule) and returns both; it is not an action, so it causes no event.

What an edit does beside its one change:

- Turning a blocklist off also empties it, or the addresses on it would stay blocked.
- Turning SYN cookies on drops the half-open connections, which such a server does not keep.
  A shorter queue keeps the oldest that fit.
- A lock holds the real pairing, so it also mends an entry that was changed before.
- A monitor that is turned on has the real pairings on record, and no alarms.
- A new link limit counts what was carried in this tick only as far as it fits.
- Traffic whose text is ``secret`` is given a stand-in text when its encryption is turned off.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from typing import Any, Iterable, Mapping, Optional, Union

from playground.engine.actions import Action, SendTraffic
from playground.engine.state import Host, Monitor, Network

STAND_IN = "[stand-in text, not the real payload]"
STAND_IN_REQUEST = f"{STAND_IN} GET /page"
STAND_IN_REPLY = f"{STAND_IN} 200 OK"

MOST = 100  # the largest number an edit takes
WAYS = {"out": ("uplink", "sent"), "in": ("downlink", "arrived")}  # a link's limit and its count
TCP_NUMBERS = ("queue_size", "lifetime", "source_limit")

Schedule = tuple[Action, ...]
Situation = tuple[Network, Schedule]


class EditError(ValueError):
    """An edit that is not written properly, or makes no sense on this network."""


def _name(value: Any, what: str) -> None:
    if not isinstance(value, str) or not value:
        raise EditError(f"{what} must be the name of a host")


def _flag(value: Any, what: str) -> None:
    if not isinstance(value, bool):
        raise EditError(f"{what} must be true or false")


def _number(value: Any, what: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MOST:
        raise EditError(f"{what} must be a number from 1 to {MOST}")


def _host(net: Network, name: str) -> Host:
    host = net.host(name)
    if host is None:
        raise EditError(f"no host named {name!r} on this network")
    return host


def _pair(net: Network, name: str, of: str) -> tuple[Host, Host]:
    """The host whose table it is, and the one the entry is for: both on the local network."""
    pair = _host(net, name), _host(net, of)
    if name == of or not all(h.on_lan for h in pair):
        raise EditError("an ARP entry needs two hosts on the local network")
    return pair


@dataclass(frozen=True)
class LockEntry:
    """Set ``host``'s ARP entry for the host ``of`` by hand."""

    host: str
    of: str

    def __post_init__(self) -> None:
        _name(self.host, "host")
        _name(self.of, "of")

    @property
    def subject(self) -> tuple[str, ...]:
        return "entry", self.host, self.of

    def holds(self, net: Network, schedule: Schedule) -> bool:
        host, of = _pair(net, self.host, self.of)
        return host.static_entries.get(of.ip) == of.mac

    def change(self, net: Network, schedule: Schedule) -> Situation:
        host, of = _pair(net, self.host, self.of)
        return net.with_host(host.with_static(of.ip, of.mac)), schedule


@dataclass(frozen=True)
class UnlockEntry:
    """Let ARP change ``host``'s entry for the host ``of`` again. The entry itself stays."""

    host: str
    of: str

    def __post_init__(self) -> None:
        _name(self.host, "host")
        _name(self.of, "of")

    @property
    def subject(self) -> tuple[str, ...]:
        return "entry", self.host, self.of

    def holds(self, net: Network, schedule: Schedule) -> bool:
        host, of = _pair(net, self.host, self.of)
        return of.ip not in host.static_entries

    def change(self, net: Network, schedule: Schedule) -> Situation:
        host, of = _pair(net, self.host, self.of)
        return net.with_host(host.without_static(of.ip)), schedule


@dataclass(frozen=True)
class SetMonitor:
    """Turn the local network's address monitor on or off."""

    on: bool

    def __post_init__(self) -> None:
        _flag(self.on, "on")

    @property
    def subject(self) -> tuple[str, ...]:
        return ("monitor",)

    def holds(self, net: Network, schedule: Schedule) -> bool:
        if not net.lan():
            raise EditError("there is no local network to monitor")
        return (net.monitor is not None) == self.on

    def change(self, net: Network, schedule: Schedule) -> Situation:
        monitor = Monitor({h.ip: h.mac for h in net.lan()}) if self.on else None
        return replace(net, monitor=monitor), schedule


@dataclass(frozen=True)
class SetEncryption:
    """Encrypt the traffic ``host`` starts, and the replies to it, or stop doing so."""

    host: str
    on: bool

    def __post_init__(self) -> None:
        _name(self.host, "host")
        _flag(self.on, "on")

    @property
    def subject(self) -> tuple[str, ...]:
        return "encryption", self.host

    def _is_mine(self, action: Action) -> bool:
        return isinstance(action, SendTraffic) and action.sender == self.host

    def holds(self, net: Network, schedule: Schedule) -> bool:
        _host(net, self.host)
        mine = [a for a in schedule if self._is_mine(a)]
        if not mine:
            raise EditError(f"{self.host} sends no traffic that could be encrypted")
        return all(a.encrypted == self.on for a in mine)

    def change(self, net: Network, schedule: Schedule) -> Situation:
        return net, tuple(self._changed(a) if self._is_mine(a) else a for a in schedule)

    def _changed(self, action: SendTraffic) -> SendTraffic:
        if action.secret and not self.on:
            action = replace(action, payload=STAND_IN_REQUEST, secret=False,
                             reply=None if action.reply is None else STAND_IN_REPLY)
        return replace(action, encrypted=self.on)


@dataclass(frozen=True)
class SetTcp:
    """Set one of the settings of ``host``'s TCP: ``cookies`` (on or off), ``queue_size``,
    ``lifetime`` or ``source_limit`` (None: no blocklist)."""

    host: str
    field: str
    value: Union[bool, int, None]

    def __post_init__(self) -> None:
        _name(self.host, "host")
        if self.field == "cookies":
            _flag(self.value, "cookies")
        elif self.field not in TCP_NUMBERS:
            raise EditError(f"field must be one of cookies, {', '.join(TCP_NUMBERS)}")
        elif self.field != "source_limit" or self.value is not None:
            _number(self.value, self.field)

    @property
    def subject(self) -> tuple[str, ...]:
        return "tcp", self.host, self.field

    def holds(self, net: Network, schedule: Schedule) -> bool:
        host = _host(net, self.host)
        if host.tcp is None:
            raise EditError(f"{self.host} takes no TCP connections")
        return getattr(host.tcp, self.field) == self.value

    def change(self, net: Network, schedule: Schedule) -> Situation:
        host = _host(net, self.host)
        tcp = replace(host.tcp, **{self.field: self.value})
        if tcp.cookies:
            tcp = replace(tcp, half_open=())
        if tcp.source_limit is None:
            tcp = replace(tcp, blocked=())
        tcp = replace(tcp, half_open=tcp.half_open[:tcp.queue_size])
        return net.with_host(replace(host, tcp=tcp)), schedule


@dataclass(frozen=True)
class SetLink:
    """Set how many packets a tick ``host``'s link carries, ``way`` "out" or "in" (None: no limit)."""

    host: str
    way: str
    limit: Optional[int]

    def __post_init__(self) -> None:
        _name(self.host, "host")
        if not isinstance(self.way, str) or self.way not in WAYS:
            raise EditError(f"way must be one of {', '.join(WAYS)}")
        if self.limit is not None:
            _number(self.limit, "limit")

    @property
    def subject(self) -> tuple[str, ...]:
        return "link", self.host, self.way

    def holds(self, net: Network, schedule: Schedule) -> bool:
        return getattr(_host(net, self.host), WAYS[self.way][0]) == self.limit

    def change(self, net: Network, schedule: Schedule) -> Situation:
        host = _host(net, self.host)
        limit, count = WAYS[self.way]
        # What the link lost before stays lost, and it never carried more than it can now.
        carried = min(getattr(host, count), getattr(host, limit) or 0, self.limit or 0)
        return net.with_host(replace(host, **{limit: self.limit, count: carried})), schedule


Edit = Union[LockEntry, UnlockEntry, SetMonitor, SetEncryption, SetTcp, SetLink]

# The kinds of edit, by their name in JSON.
KINDS: Mapping[str, type] = {
    "lock_entry": LockEntry,
    "unlock_entry": UnlockEntry,
    "set_monitor": SetMonitor,
    "set_encryption": SetEncryption,
    "set_tcp": SetTcp,
    "set_link": SetLink,
}
NAMES = {kind: name for name, kind in KINDS.items()}


def edit_to_json(edit: Edit) -> dict[str, Any]:
    """The edit as plain data: its kind under ``edit``, and its fields."""
    return {"edit": NAMES[type(edit)], **asdict(edit)}


def edit_from_json(data: Any) -> Edit:
    """The edit that ``edit_to_json`` wrote. Anything else is refused with an ``EditError``."""
    if not isinstance(data, dict):
        raise EditError("an edit is an object")
    kind = data.get("edit")
    if not isinstance(kind, str) or kind not in KINDS:
        raise EditError(f"edit must be one of {', '.join(KINDS)}")
    wanted = {"edit", *KINDS[kind].__dataclass_fields__}
    if set(data) != wanted:
        raise EditError(f"{kind} has exactly these fields: {', '.join(sorted(wanted, key=str))}")
    return KINDS[kind](**{k: v for k, v in data.items() if k != "edit"})


def apply_edit(net: Network, schedule: Schedule, edit: Edit) -> Situation:
    """The network and the schedule with ``edit`` made. If it is so already, nothing changes."""
    return (net, schedule) if edit.holds(net, schedule) else edit.change(net, schedule)


def apply_edits(net: Network, schedule: Schedule, edits: Iterable[Edit]) -> Situation:
    """The same for several edits, in order."""
    for edit in edits:
        net, schedule = apply_edit(net, schedule, edit)
    return net, schedule


def with_edit(edits: tuple[Edit, ...], new: Edit) -> tuple[Edit, ...]:
    """The list with ``new`` at its end, in place of an earlier edit of the same thing."""
    return (*(e for e in edits if e.subject != new.subject), new)


def defences_on(net: Network, schedule: Schedule) -> tuple[Edit, ...]:
    """The defences this network has now, each as the edit that would turn it on."""
    lan = net.lan()
    locks = [LockEntry(h.name, of.name) for h in lan for of in lan
             if h is not of and h.static_entries.get(of.ip) == of.mac]
    monitor = [SetMonitor(True)] if net.monitor is not None else []
    encrypted = dict.fromkeys(a.sender for a in schedule if isinstance(a, SendTraffic) and a.encrypted)
    servers = [h for h in net.hosts.values() if h.tcp is not None]
    return (*locks, *monitor, *(SetEncryption(name, True) for name in encrypted),
            *(SetTcp(h.name, "source_limit", h.tcp.source_limit) for h in servers if h.tcp.source_limit is not None),
            *(SetTcp(h.name, "cookies", True) for h in servers if h.tcp.cookies))
