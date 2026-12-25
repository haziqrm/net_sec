"""Who a packet says it is from. A source address is only a claim: nothing checks it."""

from __future__ import annotations

import ipaddress
import random
from typing import Optional

from playground.engine.actions import RANDOM_SOURCE
from playground.engine.state import Host, Network

RANDOM_NETWORK = ipaddress.IPv4Network("198.18.0.0/15")  # made-up sources; no level has a host in it


def random_sources(net: Network, count: int) -> tuple[str, ...]:
    """``count`` different made-up addresses. The same history gives the same ones, but no two
    floods share theirs: the packets sent so far count too."""
    rng = random.Random(f"{net.seed}/{len(net.frames)}")
    return tuple(str(RANDOM_NETWORK[n]) for n in rng.sample(range(1, RANDOM_NETWORK.num_addresses - 1), count))


def claimed_sources(net: Network, sender: Host, source_ip: Optional[str], count: int) -> tuple[str, ...]:
    """The source of each of ``count`` packets: the sender's own, one it claims, or random ones."""
    if source_ip == RANDOM_SOURCE:
        return random_sources(net, count)
    return (source_ip or sender.ip,) * count
