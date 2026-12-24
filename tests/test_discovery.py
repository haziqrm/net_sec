"""Addresses the player has not found are never sent to the page."""

import json
from dataclasses import replace

import pytest

from playground.engine.actions import SendTraffic
from playground.engine.scenarios import (
    GATEWAY_IP, GATEWAY_MAC, SERVER_IP, VICTIM_IP, office_lan,
)
from playground.levels.arp_level1 import ARP_LEVEL_1
from playground.server.view import redact, run_line, snapshot

OFFICE = replace(
    ARP_LEVEL_1, id="test-office", scenario=office_lan, known=frozenset({"victim", "server"}),
    layout={**ARP_LEVEL_1.layout, "server": (700, 130)}, roles={**ARP_LEVEL_1.roles, "server": "server"},
    scheduled=(SendTraffic("victim", SERVER_IP, "GET /", "200 OK"),),
    allowed=frozenset({"help", "ping", "arp", "traceroute", "arp-reply", "wait", "explain", "show-arp"}),
)
SECRETS = (GATEWAY_IP + '"', GATEWAY_IP + " ", GATEWAY_MAC)


def play(*lines):
    session, r = OFFICE.new_session(), None
    for line in lines:
        session, r = run_line(OFFICE, session, line)
    return session, r


def hides_the_gateway(data):
    text = json.dumps(data)
    return not any(secret in text for secret in SECRETS)


def host(snap, name="gateway"):
    return next(h for h in snap["hosts"] if h["name"] == name)


def test_known_hosts_and_your_own_are_shown_from_the_start():
    snap = snapshot(OFFICE.new_session(), OFFICE)
    assert {h["name"]: h["known"] for h in snap["hosts"]} == {
        "victim": True, "gateway": False, "attacker": True, "server": True}
    assert host(snap, "victim")["ip"] == VICTIM_IP and host(snap)["ip"] == "?"
    assert hides_the_gateway(snap)
    # The victim's table is on the map, but the gateway's row does not give it away.
    assert host(snap, "victim")["arp"][0]["ip"] == "?"


@pytest.mark.parametrize("line", ["wait", "explain", f"ping {VICTIM_IP}", "arp -a", "show-arp victim", "help", "nmap"])
def test_nothing_else_gives_the_gateway_away(line):
    _, r = play("wait", line)
    assert hides_the_gateway(r), r
    assert host(r["snapshot"])["known"] is False


@pytest.mark.parametrize("line", [f"traceroute {SERVER_IP}", f"ping {GATEWAY_IP}", f"ping {SERVER_IP}"])
def test_traceroute_or_ping_finds_it(line):
    _, r = play(line)
    assert host(r["snapshot"])["known"] is True and host(r["snapshot"])["ip"] == GATEWAY_IP
    assert host(r["snapshot"], "victim")["arp"][0]["ip"] == GATEWAY_IP


def test_a_failed_ping_finds_nothing():
    _, r = play("ping 10.0.0.2")
    assert r["status"] == "error" and host(r["snapshot"])["known"] is False


def test_guessing_the_address_repeats_it_but_does_not_discover_it():
    _, r = play(f"arp-reply --to {VICTIM_IP} --claim {GATEWAY_IP}")
    assert GATEWAY_IP in r["output"][0]
    assert host(r["snapshot"])["ip"] == "?" and hides_the_gateway(r["snapshot"])


def test_redact_only_replaces_whole_addresses():
    text = "10.0.0.1 10.0.0.10 110.0.0.1 10.0.0.1. (10.0.0.1)"
    assert redact([text], ["10.0.0.1"]) == ["? 10.0.0.10 110.0.0.1 ?. (?)"]
