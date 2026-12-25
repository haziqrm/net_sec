"""How much a host's link carries in a tick, on a network where that is limited.

``Host.uplink`` is what a host can send and ``Host.downlink`` what can reach it, in packets a
tick. None means no limit, which is what most networks have. A tick is what a ``wait`` ends:
everything sent between two shares its room, and the next tick starts with empty links.

What is simplified:

- Packets are counted, not bytes, and all count the same.
- What does not fit is lost at once. Nothing waits for its turn.
- A connection that opens counts as its first packet only, at both ends: the rest of a
  handshake that works takes no time, and no room.
- An uplink limits what a host starts, not what it answers.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Optional

from playground.engine.events import Event, Step
from playground.engine.state import Host, Network


def is_full(host: Optional[Host]) -> bool:
    """True if nothing more can reach ``host`` in this tick."""
    return host is not None and host.downlink is not None and host.arrived >= host.downlink


def arrive(net: Network, host: Host) -> Network:
    """Count a packet on its way to ``host``. It is lost if the link was full already."""
    return net if host.downlink is None else net.with_host(replace(host, arrived=host.arrived + 1))


def send_out(net: Network, host: Host, wanted: int) -> tuple[Network, int]:
    """Send as many of ``wanted`` packets as still fit this tick, and say how many that is."""
    if host.uplink is None:
        return net, wanted
    fit = min(wanted, host.uplink - host.sent)
    return net.with_host(replace(host, sent=host.sent + fit)), fit


def carries(limit: int) -> str:
    """ "3 packets a tick" """
    return f"{limit} packet{'' if limit == 1 else 's'} a tick"


def unsent(host: Host) -> Event:
    """That a command sent nothing, because the player's own link is used up."""
    return Event("unsent", f"nothing sent: your link carries {carries(host.uplink)}, and has carried {host.sent}", host.name, (
        Step("packets your link carried this tick", f"{host.sent} of {host.uplink}"),
        Step("there is room for another", False)), src=host.name)


def new_tick(net: Network) -> Network:
    """The network with every limited link empty again."""
    for host in net.hosts.values():
        if host.sent or host.arrived:
            net = net.with_host(replace(host, sent=0, arrived=0))
    return net
