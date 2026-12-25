"""What the shop levels share: a web server on the internet, its next customer, and you.
Level 3 also has a network that answers pings to its broadcast address, and limited links.

Each level is still plain data in its own file; this is only the part that repeats. The
customer connects to the server on every ``wait``.
"""

from __future__ import annotations

import ipaddress
from functools import partial
from typing import Any, Mapping, Optional

from playground.engine.actions import Connect
from playground.engine.scenarios import build_network
from playground.levels.level import COURSE, Level

SERVER_IP, CUSTOMER_IP, ATTACKER_IP = "203.0.113.7", "203.0.113.30", "192.0.2.9"
COMMANDS = ("help", "connect", "send-syn", "wait", "explain")


def network(source_limit: Optional[int] = None, cookies: bool = False, uplink: Optional[int] = None,
            downlink: Optional[int] = None, amplifier: Optional[Mapping[str, Any]] = None) -> dict[str, dict[str, Any]]:
    """The three machines, and an ``amplifier`` if its ``HostGroup`` is given.

    The server has a blocklist if it has a ``source_limit``, and SYN cookies with ``cookies``.
    ``uplink`` is what your link carries in a tick and ``downlink`` what the server's does.
    """
    machines = {
        "attacker": {"ip": ATTACKER_IP, "mac": "aa:aa:aa:aa:aa:09", "on_lan": False, "uplink": uplink},
        "customer": {"ip": CUSTOMER_IP, "mac": "aa:aa:aa:aa:aa:30", "on_lan": False},
        "server": {"ip": SERVER_IP, "mac": "aa:aa:aa:aa:aa:07", "on_lan": False, "downlink": downlink,
                   "tcp": {"ports": (80,), "queue_size": 8, "lifetime": 3, "source_limit": source_limit, "cookies": cookies}},
    }
    if amplifier:
        first = str(ipaddress.IPv4Network(amplifier["network"])[1])
        machines["amplifier"] = {"ip": first, "mac": "aa:aa:aa:aa:aa:51", "on_lan": False, "group": amplifier}
    return machines


# Everyone meets on the internet: one shared cable, with yours joining it from below.
MAP = {
    "layout": {"customer": (156, 112), "server": (664, 112), "attacker": (410, 280)},
    "junctions": {"internet": (410, 87)},
    "links": (
        ("customer-internet", "customer", "internet"),
        ("internet-server", "internet", "server"),
        ("internet-attacker", "internet", "attacker"),
    ),
}
# The same with an amplifier, which joins it beside you.
WIDE_MAP = {
    "layout": {**MAP["layout"], "attacker": (270, 262), "amplifier": (550, 262)},
    "junctions": {"internet": (270, 87), "far": (550, 87)},
    "links": (
        ("customer-internet", "customer", "internet"),
        ("internet-far", "internet", "far"),
        ("far-server", "far", "server"),
        ("internet-attacker", "internet", "attacker"),
        ("far-amplifier", "far", "amplifier"),
    ),
}


def shop_level(source_limit: Optional[int] = None, cookies: bool = False, uplink: Optional[int] = None,
               downlink: Optional[int] = None, amplifier: Optional[Mapping[str, Any]] = None, **fields: Any) -> Level:
    """A level in the shop. The options are those of ``network``; ``fields`` are what else sets it apart."""
    wide = {"roles": {"amplifier": "Amplifier"}, "icons": {"amplifier": "hosts"}} if amplifier else {"roles": {}, "icons": {}}
    return Level(**{
        "tier": COURSE,
        "allowed": COMMANDS,
        "scenario": partial(build_network, network(source_limit, cookies, uplink, downlink, amplifier)),
        "scheduled": (Connect("customer", SERVER_IP, 80),),
        "attacker": "attacker",
        "roles": {"customer": "Customer", "server": "Server", "attacker": "You", **wide["roles"]},
        **(WIDE_MAP if amplifier else MAP),
        "icons": {"customer": "laptop", "server": "server", "attacker": "laptop", **wide["icons"]},
        "known": frozenset({"customer", "server", *wide["roles"]}),
        "show_tcp": frozenset({"server"}),
        "tour_notes": {  # these levels have no worked example
            "keys": "Hint gives a nudge when you are stuck, a little more each time. Reset starts the level again.",
        },
        **fields,
    })
