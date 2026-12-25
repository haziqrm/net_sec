"""What the shop levels share: a web server on the internet, its next customer, and you.

Each level is still plain data in its own file; this is only the part that repeats. The
customer connects to the server on every ``wait``.
"""

from __future__ import annotations

from functools import partial
from typing import Any, Optional

from playground.engine.actions import Connect
from playground.engine.scenarios import build_network
from playground.levels.level import COURSE, Level

SERVER_IP, CUSTOMER_IP, ATTACKER_IP = "203.0.113.7", "203.0.113.30", "192.0.2.9"
COMMANDS = ("help", "connect", "send-syn", "wait", "explain")


def network(source_limit: Optional[int] = None) -> dict[str, dict[str, Any]]:
    """The three machines, the server with a blocklist if it has a ``source_limit``."""
    return {
        "attacker": {"ip": ATTACKER_IP, "mac": "aa:aa:aa:aa:aa:09", "on_lan": False},
        "customer": {"ip": CUSTOMER_IP, "mac": "aa:aa:aa:aa:aa:30", "on_lan": False},
        "server": {"ip": SERVER_IP, "mac": "aa:aa:aa:aa:aa:07", "on_lan": False,
                   "tcp": {"ports": (80,), "queue_size": 8, "lifetime": 3, "source_limit": source_limit}},
    }


def shop_level(source_limit: Optional[int] = None, **fields: Any) -> Level:
    """A level in the shop: ``fields`` are what sets it apart."""
    return Level(**{
        "tier": COURSE,
        "allowed": COMMANDS,
        "scenario": partial(build_network, network(source_limit)),
        "scheduled": (Connect("customer", SERVER_IP, 80),),
        "attacker": "attacker",
        "roles": {"customer": "Customer", "server": "Server", "attacker": "You"},
        # Everyone meets on the internet: one shared cable, with yours joining it from below.
        "layout": {"customer": (156, 112), "server": (664, 112), "attacker": (410, 280)},
        "junctions": {"internet": (410, 87)},
        "links": (
            ("customer-internet", "customer", "internet"),
            ("internet-server", "internet", "server"),
            ("internet-attacker", "internet", "attacker"),
        ),
        "icons": {"customer": "laptop", "server": "server", "attacker": "laptop"},
        "known": frozenset({"customer", "server"}),
        "show_tcp": frozenset({"server"}),
        "tour_notes": {  # these levels have no worked example
            "keys": "Hint gives a nudge when you are stuck, a little more each time. Reset starts the level again.",
        },
        **fields,
    })
