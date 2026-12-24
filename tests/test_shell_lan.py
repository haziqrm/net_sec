"""Tests for the ARP course's commands, on the usual small network."""

import pytest

from playground.engine.scenarios import (
    ATTACKER_IP, ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, SERVER_IP, VICTIM_IP, office_lan, simple_lan,
)
from playground.shell.registry import COMMANDS
from playground.shell.session import Session


@pytest.fixture
def shell():
    return Session(simple_lan())


@pytest.fixture
def office():
    return Session(office_lan())


def kinds(session):
    return [e.kind for e in session.last_events]


def ran(session, line):
    """Run a line that must work; returns its output."""
    new, output, status = session.step_with_status(line)
    assert status == "ok", output
    session.execute(line)
    return output


def refused(session, line):
    """Run a line that must fail and change nothing; returns its one-line message."""
    before = session.network
    _, output, status = session.step_with_status(line)
    session.execute(line)
    assert status == "error" and session.network == before
    (message,) = output
    return message


# ----- ping ------------------------------------------------------------------

def test_ping_asks_for_the_mac_first_then_pings(shell):
    out = ran(shell, f"ping {GATEWAY_IP}")
    assert kinds(shell) == ["asked", "answered", "echo", "echo_reply"]
    assert out == [
        f"[sim] attacker asks everyone: who has {GATEWAY_IP}?",
        f"[sim] gateway answers attacker: {GATEWAY_IP} is at {GATEWAY_MAC}",
        f"64 bytes from {GATEWAY_IP}: icmp_seq=1 time=1 ms",
    ]
    assert shell.network.host("attacker").arp_table == {GATEWAY_IP: GATEWAY_MAC}
    assert [f.payload for f in shell.network.frames[2:]] == ["echo request", "echo reply"]


def test_second_ping_uses_the_cached_mac(shell):
    ran(shell, f"ping {GATEWAY_IP}")
    ran(shell, f"ping {GATEWAY_IP}")
    assert kinds(shell) == ["echo", "echo_reply"]


@pytest.mark.parametrize("line, message", [
    ("ping 10.0.0.77", "No host answers at 10.0.0.77. `ping` and `traceroute` help find hosts."),
    ("ping gateway", "gateway is not an IP address. An address looks like 10.0.0.5."),
    ("ping <ip>", "<ip> is not an IP address. An address looks like 10.0.0.5."),
    (f"ping {ATTACKER_IP}", f"{ATTACKER_IP} is your own address. Try another host."),
])
def test_ping_that_cannot_work_says_why(shell, line, message):
    assert refused(shell, line) == message


@pytest.mark.parametrize("line", ["ping", f"ping {VICTIM_IP} {GATEWAY_IP}"])
def test_ping_needs_one_address(shell, line):
    assert shell.execute(line) == [f"usage: {COMMANDS['ping'].usage}"]


# ----- arp -a ----------------------------------------------------------------

def test_your_arp_table_starts_empty(shell):
    assert ran(shell, "arp -a") == ["Your ARP table is empty: you have not sent to any host yet."]


def test_arp_a_lists_your_own_entries_with_their_type(shell):
    ran(shell, f"ping {VICTIM_IP}")
    me = shell.network.host("attacker").with_static(GATEWAY_IP, GATEWAY_MAC)
    shell.network = shell.network.with_host(me)
    rows = [line.split() for line in ran(shell, "arp -a")]
    assert rows == [["ADDRESS", "MAC", "TYPE"],
                    [GATEWAY_IP, GATEWAY_MAC, "static"], [VICTIM_IP, "aa:aa:aa:aa:aa:05", "dynamic"]]


@pytest.mark.parametrize("line", ["arp", "arp -d", "arp -a victim"])
def test_arp_only_lists(shell, line):
    assert shell.execute(line) == ["usage: arp -a"]


# ----- traceroute ------------------------------------------------------------

def test_traceroute_to_the_server_goes_through_the_gateway(office):
    out = ran(office, f"traceroute {SERVER_IP}")
    assert out[-3:] == [f"traceroute to {SERVER_IP}", f" 1  {GATEWAY_IP}", f" 2  {SERVER_IP}"]
    assert kinds(office) == ["asked", "answered", "hop", "hop_reply", "hop", "hop_reply"]
    assert set(office.network.host("attacker").arp_table) == {GATEWAY_IP}


def test_traceroute_on_the_lan_is_one_hop(office):
    assert ran(office, f"traceroute {VICTIM_IP}")[-2:] == [f"traceroute to {VICTIM_IP}", f" 1  {VICTIM_IP}"]


def test_traceroute_to_an_unknown_address_says_so(office):
    assert refused(office, "traceroute 198.51.100.1").startswith("No host answers at 198.51.100.1.")


def test_ping_to_the_server_asks_for_the_gateways_mac(office):
    ran(office, f"ping {SERVER_IP}")
    assert office.last_events[0].ip == GATEWAY_IP
    assert office.network.host("attacker").arp_table == {GATEWAY_IP: GATEWAY_MAC}


def test_arp_does_not_reach_the_server(office):
    ran(office, f"ping {VICTIM_IP}")
    assert "server" not in office.network.frames[0].seen_by


# ----- arp-reply -------------------------------------------------------------

@pytest.mark.parametrize("line", [
    f"arp-reply --to {VICTIM_IP} --claim {GATEWAY_IP}",
    f"arp-reply --claim {GATEWAY_IP} --to {VICTIM_IP}",
])
def test_arp_reply_puts_your_mac_in_the_targets_table(office, line):
    assert ran(office, line) == [
        f"sent to {VICTIM_IP}: {GATEWAY_IP} is at {ATTACKER_MAC}",
        f"[sim] victim accepts reply: {GATEWAY_IP} is now at {ATTACKER_MAC}",
    ]
    assert office.network.host("victim").arp_table == {GATEWAY_IP: ATTACKER_MAC}


def test_arp_reply_about_an_address_the_target_never_asked_for_is_ignored(office):
    ran(office, f"arp-reply --to {VICTIM_IP} --claim {SERVER_IP}")
    assert kinds(office) == ["sent", "ignored"]
    assert office.network.host("victim").arp_table == {GATEWAY_IP: GATEWAY_MAC}


UNKNOWN = "No host answers at 10.0.0.77. `ping` and `traceroute` help find hosts."


@pytest.mark.parametrize("to, claim, message", [
    (VICTIM_IP, ATTACKER_IP, "10.0.0.9 is your own address. To intercept the victim you have to claim "
                             "someone else's, the machine it sends its traffic to."),
    (ATTACKER_IP, GATEWAY_IP, "10.0.0.9 is your own address. Send the reply to the host you want to fool."),
    ("10.0.0.77", GATEWAY_IP, UNKNOWN),
    (VICTIM_IP, "10.0.0.77", UNKNOWN),
    (SERVER_IP, GATEWAY_IP, "203.0.113.7 is not on your network. ARP only reaches hosts on the same network."),
])
def test_arp_reply_that_cannot_work_says_why(office, to, claim, message):
    assert refused(office, f"arp-reply --to {to} --claim {claim}") == message


@pytest.mark.parametrize("args", ["", f"--to {VICTIM_IP}", f"{VICTIM_IP} {GATEWAY_IP}", "--to --claim",
                                  f"--to {VICTIM_IP} --to {GATEWAY_IP}",
                                  f"--to {VICTIM_IP} --claim {GATEWAY_IP} now"])
def test_arp_reply_with_the_wrong_shape_shows_the_template(office, args):
    assert office.execute(f"arp-reply {args}") == ["usage: arp-reply --to <ip> --claim <ip>"]


# ----- forward ---------------------------------------------------------------

def test_forwarding_starts_on_and_can_be_switched(office):
    assert office.network.host("attacker").forwarding is True
    assert ran(office, "forward off") == ["Forwarding is off: traffic you intercept is dropped."]
    assert office.network.host("attacker").forwarding is False
    assert ran(office, "forward on") == ["Forwarding is on: traffic you intercept is passed on."]
    assert office.network.host("attacker").forwarding is True


@pytest.mark.parametrize("line", ["forward", "forward maybe", "forward on off"])
def test_forward_takes_on_or_off(office, line):
    assert office.execute(line) == ["usage: forward on|off"]
