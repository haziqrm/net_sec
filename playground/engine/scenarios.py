"""Starting networks."""

from __future__ import annotations

from playground.engine.state import Host, Network

GATEWAY_IP = "10.0.0.1"
GATEWAY_MAC = "aa:aa:aa:aa:aa:01"
VICTIM_IP = "10.0.0.5"
VICTIM_MAC = "aa:aa:aa:aa:aa:05"
ATTACKER_IP = "10.0.0.9"
ATTACKER_MAC = "aa:aa:aa:aa:aa:09"
SERVER_IP = "203.0.113.7"
SERVER_MAC = "aa:aa:aa:aa:aa:77"


def simple_lan() -> Network:
    """Victim, gateway and attacker; victim and gateway know each other correctly."""
    victim = Host("victim", VICTIM_IP, VICTIM_MAC, arp_table={GATEWAY_IP: GATEWAY_MAC})
    gateway = Host("gateway", GATEWAY_IP, GATEWAY_MAC, arp_table={VICTIM_IP: VICTIM_MAC})
    attacker = Host("attacker", ATTACKER_IP, ATTACKER_MAC)
    return Network(hosts={h.name: h for h in (victim, gateway, attacker)})


def office_lan() -> Network:
    """The small office: the usual three machines, and a web server beyond the gateway.

    The attacker knows no addresses yet, and passes on what it intercepts.
    """
    victim = Host("victim", VICTIM_IP, VICTIM_MAC, arp_table={GATEWAY_IP: GATEWAY_MAC}, gateway=GATEWAY_IP)
    gateway = Host("gateway", GATEWAY_IP, GATEWAY_MAC, arp_table={VICTIM_IP: VICTIM_MAC})
    attacker = Host("attacker", ATTACKER_IP, ATTACKER_MAC, gateway=GATEWAY_IP, forwarding=True)
    server = Host("server", SERVER_IP, SERVER_MAC, on_lan=False)
    return Network(hosts={h.name: h for h in (victim, gateway, server, attacker)})
