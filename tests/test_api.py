"""Tests for the HTTP API around the ARP Level 1 session."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from playground.engine.scenarios import ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, VICTIM_IP
from playground.levels.arp_level1 import ARP_LEVEL_1 as LEVEL
from playground.server.__main__ import HOST
from playground.server.app import MAX_LINE, create_app

SPOOF = f"arpspoof -t {VICTIM_IP} --mac {ATTACKER_MAC} {GATEWAY_IP}"


@pytest.fixture
def client():
    return TestClient(create_app())


def cmd(client, line):
    r = client.post("/api/command", json={"line": line})
    assert r.status_code == 200, r.text
    return r.json()


def victim_gateway_mac(snap):
    victim = next(h for h in snap["hosts"] if h["name"] == "victim")
    return next(r["mac"] for r in victim["arp"] if r["ip"] == GATEWAY_IP)


def test_state_starts_fresh(client):
    snap = client.get("/api/state").json()["snapshot"]
    assert snap["level"]["id"] == "arp-1"
    assert snap["level"]["briefing"] == list(LEVEL.briefing)
    assert snap["goal"]["met"] is False
    assert victim_gateway_mac(snap) == GATEWAY_MAC


def test_command_response_shape(client):
    r = cmd(client, "ip addr")
    assert set(r) == {"status", "output", "events", "feedback", "changes", "animations", "snapshot"}
    assert set(r["feedback"]) == {"level", "message", "hint", "changed"}
    assert r["status"] == "ok"


def test_command_changes_state(client):
    r = cmd(client, SPOOF)
    assert r["changes"] and r["animations"]
    assert victim_gateway_mac(client.get("/api/state").json()["snapshot"]) == ATTACKER_MAC


def test_reset_clears_progress(client):
    cmd(client, SPOOF)
    cmd(client, "wait")
    snap = client.post("/api/reset").json()["snapshot"]
    assert snap["goal"]["met"] is False and snap["captured_count"] == 0
    assert victim_gateway_mac(snap) == GATEWAY_MAC
    assert cmd(client, "tcpdump")["output"] == ["no packets captured"]


@pytest.mark.parametrize(
    "line, status",
    [
        ("nmap -sS 10.0.0.1", "unknown"),
        ("arpspoof", "usage"),
        (f"arpspoof -t {VICTIM_IP} --mac 12345 {GATEWAY_IP}", "error"),
        (f"arpspoof -t 10.0.0.200 --mac {ATTACKER_MAC} {GATEWAY_IP}", "error"),
        ("", "empty"),
        ('ip "addr', "parse"),
    ],
)
def test_bad_input_gets_message_not_error(client, line, status):
    r = cmd(client, line)
    assert r["status"] == status
    assert r["feedback"]["message"]
    assert r["changes"] == [] and r["animations"] == []


def test_not_allowed_command():
    level = replace(LEVEL, allowed=frozenset({"ip", "help"}))
    client = TestClient(create_app(level))
    r = cmd(client, "arp-scan -l")
    assert r["status"] == "not_allowed"
    assert r["output"] == ["arp-scan: not available in this level"]


def test_exit_does_not_end_anything(client):
    r = cmd(client, "exit")
    assert r["output"] == [] and "Reset" in r["feedback"]["message"]
    assert cmd(client, "ip addr")["status"] == "ok"


def test_line_too_long_is_rejected(client):
    r = client.post("/api/command", json={"line": "a" * (MAX_LINE + 1)})
    assert r.status_code == 422


@pytest.mark.parametrize("body", [{}, {"line": 5}, {"cmd": "ip addr"}])
def test_malformed_body_is_rejected(client, body):
    assert client.post("/api/command", json=body).status_code == 422


def test_apps_do_not_share_sessions():
    a, b = TestClient(create_app()), TestClient(create_app())
    cmd(a, SPOOF)
    assert victim_gateway_mac(b.get("/api/state").json()["snapshot"]) == GATEWAY_MAC


def test_server_binds_to_localhost_only():
    assert HOST == "127.0.0.1"


def test_index_page_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert 'id="term-input"' in r.text and 'id="map"' in r.text


@pytest.mark.parametrize(
    "path, kind",
    [
        ("/static/app.js", "javascript"),
        ("/static/map.js", "javascript"),
        ("/static/app.css", "css"),
        ("/static/theme.css", "css"),
    ],
)
def test_static_assets_are_served(client, path, kind):
    r = client.get(path)
    assert r.status_code == 200 and kind in r.headers["content-type"]


def test_map_script_has_no_emoji_and_no_full_macs(client):
    """The map draws its own SVG icons, and shows MACs only in short form."""
    js = client.get("/static/map.js").text
    assert "🔒" not in js  # the old lock emoji
    assert "shortMacs" in js


@pytest.mark.parametrize("path", ["/static/../app.py", "/static/%2e%2e/app.py", "/static/nope.js"])
def test_static_does_not_leave_its_folder(client, path):
    assert client.get(path).status_code == 404


def test_api_docs_are_off(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
