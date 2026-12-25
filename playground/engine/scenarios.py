"""Starting networks."""

from __future__ import annotations

from typing import Any, Mapping

from playground.engine.state import Host, HostGroup, Network, TcpStack

GATEWAY_IP = "10.0.0.1"
GATEWAY_MAC = "aa:aa:aa:aa:aa:01"
VICTIM_IP = "10.0.0.5"
VICTIM_MAC = "aa:aa:aa:aa:aa:05"
ATTACKER_IP = "10.0.0.9"
ATTACKER_MAC = "aa:aa:aa:aa:aa:09"
RECEPTION_IP = "10.0.0.11"
RECEPTION_MAC = "aa:aa:aa:aa:aa:11"
ACCOUNTS_IP = "10.0.0.12"
ACCOUNTS_MAC = "aa:aa:aa:aa:aa:12"
INTRANET_IP = "10.0.0.13"
INTRANET_MAC = "aa:aa:aa:aa:aa:13"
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


def whole_office() -> Network:
    """The office with three workstations instead of one victim, and the same web server.

    Every workstation knows the gateway and the gateway knows every workstation. The
    attacker knows no addresses yet, and passes on what it intercepts.
    """
    stations = [Host(name, ip, mac, arp_table={GATEWAY_IP: GATEWAY_MAC}, gateway=GATEWAY_IP) for name, ip, mac in (
        ("reception", RECEPTION_IP, RECEPTION_MAC),
        ("intranet", INTRANET_IP, INTRANET_MAC),
        ("accounts", ACCOUNTS_IP, ACCOUNTS_MAC),
    )]
    gateway = Host("gateway", GATEWAY_IP, GATEWAY_MAC, arp_table={h.ip: h.mac for h in stations})
    attacker = Host("attacker", ATTACKER_IP, ATTACKER_MAC, gateway=GATEWAY_IP, forwarding=True)
    server = Host("server", SERVER_IP, SERVER_MAC, on_lan=False)
    return Network(hosts={h.name: h for h in (*stations, gateway, server, attacker)})


def build_network(spec: Mapping[str, Mapping[str, Any]]) -> Network:
    """A network from plain data: the fields of each ``Host`` by its name, in order.

    ``tcp`` holds the fields of its ``TcpStack``, and ``group`` those of its ``HostGroup``. A level gives its own with
    ``scenario=partial(build_network, SPEC)``.
    """
    hosts = {}
    for name, fields in spec.items():
        fields = dict(fields)
        if fields.get("tcp") is not None:
            fields["tcp"] = TcpStack(**fields["tcp"])
        if fields.get("group") is not None:
            fields["group"] = HostGroup(**fields["group"])
        hosts[name] = Host(name, **fields)
    return Network(hosts=hosts)
