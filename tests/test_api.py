"""Tests for the HTTP API around the ARP Level 1 session."""

import json
import re
from dataclasses import replace
from pathlib import Path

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


FRONTEND_SRC = Path(__file__).resolve().parents[1] / "frontend" / "src"


@pytest.fixture
def site(tmp_path):
    """An app serving a stand-in build, so these tests do not need Node."""
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text('<!doctype html><div id="root"></div>', encoding="utf-8")
    (tmp_path / "assets" / "index-abc.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "assets" / "index-abc.css").write_text("body{}", encoding="utf-8")
    return TestClient(create_app(dist_dir=tmp_path))


def test_index_page_is_served(site):
    r = site.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert 'id="root"' in r.text


def test_missing_build_says_how_to_build(tmp_path):
    r = TestClient(create_app(dist_dir=tmp_path / "nothing")).get("/")
    assert r.status_code == 503 and "npm run build" in r.text


@pytest.mark.parametrize("path, kind", [("/assets/index-abc.js", "javascript"), ("/assets/index-abc.css", "css")])
def test_built_assets_are_served(site, path, kind):
    r = site.get(path)
    assert r.status_code == 200 and kind in r.headers["content-type"]


@pytest.mark.parametrize("path", ["/assets/../index.html", "/assets/%2e%2e/index.html", "/assets/nope.js", "/static/app.js"])
def test_assets_do_not_leave_their_folder(site, path):
    assert site.get(path).status_code == 404


def frontend_source():
    return {p.name: p.read_text(encoding="utf-8") for p in FRONTEND_SRC.rglob("*") if p.suffix in (".js", ".jsx", ".css")}


def test_frontend_keeps_the_ids_scripts_rely_on():
    """tools/capture.py and the README checks find the page by these ids."""
    src = "\n".join(frontend_source().values())
    for hook in ('id="term-input"', 'id="term-form"', 'id="map"', 'id="map-tip"', 'id="status-line"',
                 'id="goal-line"', 'id="replay-btn"', 'id="reset-btn"', 'id="briefing-drawer"', "id={`node-${host.name}`}"):
        assert hook in src, hook


def test_map_has_no_emoji_and_shortens_macs():
    """The map draws its own SVG icons, and shows MACs only in short form."""
    src = frontend_source()
    assert all("\U0001F512" not in text for text in src.values())  # the old lock emoji
    assert "shortMacs(host.mac)" in src["NetworkMap.jsx"] and "shortMacs(row.mac)" in src["NetworkMap.jsx"]
    assert "shortMacs(anim.label)" in src["packets.js"]


def test_api_docs_are_off(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


# ----- one page, one game: a replaced game is refused, not silently continued ---------

def test_each_reset_starts_a_new_numbered_game(client):
    first = client.post("/api/reset", json={"defence": True}).json()["game"]
    second = client.post("/api/reset").json()["game"]
    assert second == first + 1
    assert client.get("/api/state").json()["game"] == second


def test_command_for_a_replaced_game_is_refused(client):
    mine = client.post("/api/reset", json={"defence": True}).json()["game"]
    client.post("/api/reset")  # another tab, or a test run, starts its own game
    r = client.post("/api/command", json={"line": "ip addr", "game": mine})
    assert r.status_code == 409
    assert "another tab" in r.json()["detail"]
    # Nothing ran in the other game.
    assert client.get("/api/state").json()["snapshot"]["defence"] is False


def test_command_for_the_current_game_runs(client):
    mine = client.post("/api/reset", json={"defence": True}).json()["game"]
    r = client.post("/api/command", json={"line": "ip addr", "game": mine})
    assert r.status_code == 200 and r.json()["snapshot"]["defence"] is True


def test_hint_and_replay_check_the_game_too(client):
    mine = client.post("/api/reset").json()["game"]
    client.post("/api/reset")
    assert client.post("/api/hint", json={"step": 1, "level": 1, "game": mine}).status_code == 409
    assert client.post("/api/replay", json={"mode": "defended", "game": mine}).status_code == 409
    # The worked example does not touch the live game; it is still served.
    assert client.post("/api/replay", json={"mode": "example", "game": mine}).status_code == 200


def test_level_carries_its_intro_and_tour_notes_without_addresses(client):
    level = client.post("/api/reset", json={}).json()["snapshot"]["level"]
    assert len(level["intro"]["beats"]) == 3 and all(level["intro"]["beats"])
    assert set(level["intro"]["scene"]) == {"victim", "gateway", "attacker"}
    assert "arp-card" in level["tour_notes"]
    text = json.dumps([level["intro"], level["tour_notes"]])
    assert not re.search(r"\d+\.\d+\.\d+\.\d+|[0-9a-f]{2}(:[0-9a-f]{2}){5}|\.\.:", text)
