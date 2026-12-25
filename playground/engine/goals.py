"""Goals as conditions on network state."""

from __future__ import annotations

from typing import Any, Callable, Mapping, Optional, Sequence, Union

from playground.engine.state import Network


def arp_poisoned(net: Network, victim: str, ip: str, attacker: str) -> bool:
    """True if ``victim`` maps ``ip`` to the attacker's MAC."""
    v, a = net.host(victim), net.host(attacker)
    return v is not None and a is not None and v.arp_table.get(ip) == a.mac


def traffic_captured(
    net: Network, attacker: str, src: Optional[str] = None, dest_ip: Optional[str] = None
) -> bool:
    """True if ``attacker`` has captured any traffic (from ``src`` or to ``dest_ip``, if given)."""
    return any(c.by == attacker and src in (None, c.src) and dest_ip in (None, c.dest_ip)
               for c in net.captured)


def arp_entry_is(net: Network, host: str, ip: str, mac: str) -> bool:
    """True if ``host`` maps ``ip`` to ``mac``."""
    h = net.host(host)
    return h is not None and h.arp_table.get(ip) == mac


def all_of(net: Network, goals: Sequence[Mapping[str, Any]]) -> bool:
    """True if every one of ``goals`` (specs like this one) is met."""
    return all(check_goal(net, g) for g in goals)


def connection_failed(net: Network, host: str) -> bool:
    """True if a connection of ``host``'s has timed out."""
    return host in net.timeouts


def connection_ok(net: Network, host: str) -> bool:
    """True if no connection of ``host``'s has timed out."""
    return host not in net.timeouts


def connection_refused(net: Network, host: str, reason: Union[str, Sequence[str], None] = None) -> bool:
    """True if ``host`` could not open a TCP connection, for ``reason`` or one of several, if given.

    The reasons are in tcp.py.
    """
    reasons = (reason,) if isinstance(reason, str) else reason
    return any(name == host and (reasons is None or why in reasons) for name, why in net.refused)


def address_not_blocked(net: Network, host: str) -> bool:
    """True if no server has blocked ``host``'s address."""
    ip = net.host(host).ip
    return not any(h.tcp is not None and ip in h.tcp.blocked for h in net.hosts.values())


def monitor_alarm_raised(net: Network, ip: Optional[str] = None) -> bool:
    """True if the network has a monitor that has raised an alarm (about ``ip``, if given)."""
    return net.monitor is not None and any(ip in (None, a.ip) for a in net.monitor.alarms)


GOALS: Mapping[str, Callable[..., bool]] = {
    "arp_poisoned": arp_poisoned,
    "traffic_captured": traffic_captured,
    "connection_failed": connection_failed,
    "connection_ok": connection_ok,
    "connection_refused": connection_refused,
    "address_not_blocked": address_not_blocked,
    "arp_entry_is": arp_entry_is,
    "all_of": all_of,
    "monitor_alarm_raised": monitor_alarm_raised,
}


def check_goal(net: Network, spec: Mapping[str, Any]) -> bool:
    """Evaluate a goal spec such as ``{"type": "traffic_captured", "attacker": "attacker"}``."""
    kind = spec.get("type")
    if kind not in GOALS:
        raise ValueError(f"unknown goal type: {kind!r}")
    params = {k: v for k, v in spec.items() if k != "type"}
    return GOALS[kind](net, **params)
