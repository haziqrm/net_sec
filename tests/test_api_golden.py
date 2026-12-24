"""Golden test: play ARP Level 1 from start to finish through the HTTP API.

Each step pins the terminal output, the feedback level, the link colours, the
goal progress, the ARP changes and the packet animations the page will draw.
If any of these drift, this test says exactly which step changed.
"""

import pytest
from fastapi.testclient import TestClient

from playground.engine.scenarios import (
    ATTACKER_IP, ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, VICTIM_IP, VICTIM_MAC,
)
from playground.levels.arp_level1 import LOGIN_PAYLOAD
from playground.server.app import create_app

SPOOF = f"arpspoof -t {VICTIM_IP} --mac {ATTACKER_MAC} {GATEWAY_IP}"

# (victim-junction, junction-gateway, junction-attacker)
START_LINKS = ("normal", "normal", "idle")
POISONED_LINKS = ("poisoned", "bypassed", "poisoned")
CAPTURED_LINKS = ("intercepted", "bypassed", "intercepted")

GOLDEN = [
    {
        "line": "ip addr",
        "output": [f"eth0  ip {ATTACKER_IP}  mac {ATTACKER_MAC}"],
        "level": "info",
        "links": START_LINKS,
        "goal": [False, False],
        "changes": [],
        "animations": [],
        "captured": 0,
    },
    {
        "line": "arp-scan -l",
        "output": [f"{GATEWAY_IP}  {GATEWAY_MAC}", f"{VICTIM_IP}  {VICTIM_MAC}", "2 hosts found"],
        "level": "info",
        "links": START_LINKS,
        "goal": [False, False],
        "changes": [],
        "animations": [],
        "captured": 0,
    },
    {
        "line": "wait",
        "output": [f"[sim] victim -> gateway: '{LOGIN_PAYLOAD}' delivered"],
        "level": "info",
        "links": START_LINKS,
        "goal": [False, False],
        "changes": [],
        "animations": [("victim", "gateway", "traffic", "delivered")],
        "captured": 0,
    },
    {
        "line": SPOOF,
        "output": [
            f"sent: {GATEWAY_IP} is at {ATTACKER_MAC}",
            f"[sim] victim accepts reply: {GATEWAY_IP} is now at {ATTACKER_MAC}",
        ],
        "level": "success",
        "links": POISONED_LINKS,
        "goal": [True, False],
        "changes": [{"host": "victim", "ip": GATEWAY_IP, "from": GATEWAY_MAC, "to": ATTACKER_MAC}],
        "animations": [("attacker", "victim", "arp", "accepted")],
        "captured": 0,
    },
    {
        "line": "wait",
        "output": [
            f"[sim] attacker intercepted '{LOGIN_PAYLOAD}' from victim meant for {GATEWAY_IP}"
        ],
        "level": "success",
        "links": CAPTURED_LINKS,
        "goal": [True, True],
        "changes": [],
        "animations": [("victim", "attacker", "traffic", "intercepted")],
        "captured": 1,
    },
    {
        "line": "tcpdump",
        "output": [f"{VICTIM_IP} -> {GATEWAY_IP}: {LOGIN_PAYLOAD}"],
        "level": "info",
        "links": CAPTURED_LINKS,
        "goal": [True, True],
        "changes": [],
        "animations": [],
        "captured": 1,
    },
]


def victim_row(snap):
    victim = next(h for h in snap["hosts"] if h["name"] == "victim")
    return next(r for r in victim["arp"] if r["ip"] == GATEWAY_IP)


@pytest.fixture(scope="module")
def played():
    """Play every golden step on one fresh app; return (step, response) pairs."""
    client = TestClient(create_app())
    client.post("/api/reset")
    results = []
    for step in GOLDEN:
        r = client.post("/api/command", json={"line": step["line"]})
        assert r.status_code == 200, r.text
        results.append((step, r.json()))
    return client, results


@pytest.mark.parametrize("index", range(len(GOLDEN)), ids=[s["line"] for s in GOLDEN])
def test_golden_step(played, index):
    _, results = played
    step, r = results[index]
    snap = r["snapshot"]
    assert r["status"] == "ok"
    assert r["output"] == step["output"]
    assert r["feedback"]["level"] == step["level"]
    assert tuple(l["state"] for l in snap["links"]) == step["links"]
    assert [s["met"] for s in snap["goal"]["steps"]] == step["goal"]
    assert snap["goal"]["met"] is step["goal"][-1]
    assert r["changes"] == step["changes"]
    assert [(a["from"], a["to"], a["kind"], a["outcome"]) for a in r["animations"]] == step["animations"]
    assert snap["captured_count"] == step["captured"]
    assert victim_row(snap)["changed"] is bool(step["changes"])


def test_goal_completes_exactly_once(played):
    _, results = played
    completes = [i for i, (_, r) in enumerate(results) if "Goal complete" in r["feedback"]["message"]]
    assert completes == [4]  # the second wait, when the login is captured


def test_state_matches_last_step_then_reset_clears_it(played):
    client, results = played
    snap = client.get("/api/state").json()["snapshot"]
    last = results[-1][1]["snapshot"]
    assert snap["goal"] == last["goal"] and snap["links"] == last["links"]

    fresh = client.post("/api/reset").json()["snapshot"]
    assert tuple(l["state"] for l in fresh["links"]) == START_LINKS
    assert fresh["goal"]["met"] is False and fresh["captured_count"] == 0
    assert victim_row(fresh)["mac"] == GATEWAY_MAC
