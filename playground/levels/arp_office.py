"""What the ARP course levels share: the small office network, its map and its commands."""

from __future__ import annotations

from typing import Any

from playground.engine.scenarios import office_lan
from playground.levels.level import Level

COMMANDS = ("help", "ping", "arp", "traceroute", "arp-reply", "wait", "explain")
COMMANDS_WITH_FORWARD = ("help", "ping", "arp", "traceroute", "arp-reply", "forward", "wait", "explain")

# The victim and the gateway share a cable; yours joins it at the junction. The server is
# on the other side of the gateway.
_OFFICE = dict(
    scenario=office_lan,
    attacker="attacker",
    roles={"victim": "victim", "gateway": "gateway", "server": "server", "attacker": "attacker (you)"},
    layout={"victim": (120, 152), "gateway": (440, 152), "server": (672, 152), "attacker": (280, 308)},
    junctions={"junction": (280, 127)},
    links=(
        ("victim-junction", "victim", "junction"),
        ("junction-gateway", "junction", "gateway"),
        ("junction-attacker", "junction", "attacker"),
        ("gateway-server", "gateway", "server"),
    ),
    icons={"victim": "laptop", "gateway": "router", "server": "server", "attacker": "hood"},
    # The scenario card gives the victim's and the server's address; the gateway has to be found.
    known=frozenset({"victim", "server"}),
    show_tables=frozenset({"victim", "gateway"}),
)


def office_level(**fields: Any) -> Level:
    """A level on the office network. ``fields`` are the rest of its data."""
    return Level(**{**_OFFICE, **fields})
