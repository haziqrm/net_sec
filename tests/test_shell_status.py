"""Tests for Session.step_with_status: the status beside each command's output."""

import pytest

from playground.engine.scenarios import ATTACKER_MAC, GATEWAY_IP, VICTIM_IP, simple_lan
from playground.shell.session import Session

SPOOF = f"arpspoof -t {VICTIM_IP} --mac {ATTACKER_MAC} {GATEWAY_IP}"


@pytest.mark.parametrize(
    "line, status",
    [
        ("ip addr", "ok"),
        (SPOOF, "ok"),
        ("wait", "ok"),
        ("", "empty"),
        ("   ", "empty"),
        ('ip "addr', "parse"),
        ("nmap 10.0.0.1", "unknown"),
        ("ip", "usage"),
        (f"arpspoof -t {VICTIM_IP} {GATEWAY_IP}", "usage"),
        (f"arpspoof -t {VICTIM_IP} --mac not-a-mac {GATEWAY_IP}", "error"),
        (f"arpspoof -t 10.0.0.77 --mac {ATTACKER_MAC} {GATEWAY_IP}", "error"),
        ("show-arp nobody", "error"),
    ],
)
def test_status(line, status):
    _, _, got = Session(simple_lan()).step_with_status(line)
    assert got == status


def test_not_allowed_status():
    s = Session(simple_lan(), allowed=frozenset({"ip"}))
    _, out, status = s.step_with_status("arp-scan -l")
    assert status == "not_allowed"
    assert out == ["arp-scan is not available in this level. You can use: help, ip."]


def test_step_matches_step_with_status():
    s = Session(simple_lan())
    for line in ["ip addr", SPOOF, "nmap", "", "ip"]:
        new_a, out_a = s.step(line)
        new_b, out_b, _ = s.step_with_status(line)
        assert out_a == out_b
        assert new_a.network == new_b.network and new_a.history == new_b.history
