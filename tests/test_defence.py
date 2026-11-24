"""Tests for starting the live game with the level's defence (a static ARP entry) on."""

import pytest
from fastapi.testclient import TestClient

from playground.engine.scenarios import ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, VICTIM_IP
from playground.server.app import create_app

SPOOF = f"arpspoof -t {VICTIM_IP} --mac {ATTACKER_MAC} {GATEWAY_IP}"


@pytest.fixture
def client():
    return TestClient(create_app())


def gateway_row(snap):
    victim = next(h for h in snap["hosts"] if h["name"] == "victim")
    return next(r for r in victim["arp"] if r["ip"] == GATEWAY_IP)


def cmd(client, line):
    r = client.post("/api/command", json={"line": line})
    assert r.status_code == 200, r.text
    return r.json()


def test_defended_reset_locks_the_victims_gateway_entry(client):
    snap = client.post("/api/reset", json={"defence": True}).json()["snapshot"]
    assert snap["defence"] is True
    row = gateway_row(snap)
    assert row["locked"] is True and row["mac"] == GATEWAY_MAC
    assert client.get("/api/state").json()["snapshot"]["defence"] is True


def test_arpspoof_is_rejected_and_nothing_is_captured(client):
    client.post("/api/reset", json={"defence": True})
    r = cmd(client, SPOOF)
    assert [e["kind"] for e in r["events"]].count("rejected") == 1
    assert [a["outcome"] for a in r["animations"]] == ["rejected"]
    assert r["snapshot"]["defence"] is True
    assert gateway_row(r["snapshot"])["mac"] == GATEWAY_MAC
    cmd(client, "wait")
    r = cmd(client, "tcpdump")
    assert r["output"] == ["no packets captured"]
    assert r["snapshot"]["goal"]["met"] is False


def test_reset_with_no_body_or_defence_false_is_undefended(client):
    client.post("/api/reset", json={"defence": True})
    for body in (None, {"defence": False}):
        r = client.post("/api/reset", json=body) if body else client.post("/api/reset")
        snap = r.json()["snapshot"]
        assert snap["defence"] is False and gateway_row(snap)["locked"] is False
        assert client.get("/api/state").json()["snapshot"]["defence"] is False
    cmd(client, SPOOF)
    assert gateway_row(client.get("/api/state").json()["snapshot"])["mac"] == ATTACKER_MAC


def test_defended_reset_clears_hints_used(client):
    client.post("/api/hint", json={"step": 1, "level": 1})
    client.post("/api/reset", json={"defence": True})
    r = client.post("/api/hint", json={"step": 1, "level": 1}).json()
    assert len(r["hints_used"]) == 1


@pytest.mark.parametrize("body", [{"defence": "maybe"}, {"defence": [1]}])
def test_bad_defence_value_is_rejected(client, body):
    assert client.post("/api/reset", json=body).status_code == 422
