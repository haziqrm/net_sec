"""Runtime safety: hostile input through the API never reaches the real system.

The test client starts first, then every way out to the operating system or
the network is replaced with a tripwire that records the call and raises.
Shell-injection style lines are sent; each must come back as a plain message,
leave the simulated network untouched, and trip nothing.
"""

import os
import socket
import subprocess

import pytest
from fastapi.testclient import TestClient

from playground.levels.arp_level1 import ARP_LEVEL_1 as LEVEL
from playground.server.app import create_app
from playground.server.view import snapshot

HOSTILE = [
    "rm -rf /",
    "ls; whoami",
    "$(id)",
    "`id`",
    "../../etc/passwd",
    "cat /etc/passwd",
    "ip addr && ls",
    "ip addr; ls",
    "ip addr | sh",
    "help; ls",
    "python -c 'import os; os.system(\"id\")'",
    "ping 8.8.8.8",
    "curl http://example.com",
    "arpspoof -t 10.0.0.5 --mac aa:aa:aa:aa:aa:09 10.0.0.1; rm -rf /",
    "show-arp ../../etc/passwd",
    "show-arp $(whoami)",
    "nc -l 4444",
    "\x00",
    "ip\taddr\x00",
    "é" * 50,
]

REFUSED = {"unknown", "usage", "error", "parse", "empty", "not_allowed"}


@pytest.fixture
def tripwires(monkeypatch):
    """Replace process, shell and network entry points with recorders that raise."""
    calls = []

    def trip(name):
        def wire(*args, **kwargs):
            calls.append(name)
            raise AssertionError(f"{name} was called")
        return wire

    for name in ["Popen", "run", "call", "check_call", "check_output"]:
        monkeypatch.setattr(subprocess, name, trip(f"subprocess.{name}"))
    for name in ["system", "popen", "execv", "execvp", "execve", "spawnv", "startfile"]:
        if hasattr(os, name):
            monkeypatch.setattr(os, name, trip(f"os.{name}"))
    monkeypatch.setattr(socket.socket, "connect", trip("socket.connect"))
    monkeypatch.setattr(socket.socket, "bind", trip("socket.bind"))
    monkeypatch.setattr(socket, "create_connection", trip("socket.create_connection"))
    return calls


@pytest.fixture
def client():
    # Entered before the tripwires go up, so the test client's own setup is not caught.
    with TestClient(create_app()) as c:
        yield c


def network_view(snap):
    return snap["hosts"], snap["links"], snap["captured_count"]


@pytest.mark.parametrize("line", HOSTILE)
def test_hostile_line_is_refused_and_harmless(client, tripwires, line):
    r = client.post("/api/command", json={"line": line})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] in REFUSED, body["status"]
    assert body["changes"] == [] and body["animations"] == [] and body["events"] == []
    fresh = snapshot(LEVEL.new_session(), LEVEL)
    assert network_view(body["snapshot"]) == network_view(fresh)
    assert tripwires == []


def test_no_file_is_created(client, tripwires, tmp_path):
    target = tmp_path / "pwned"
    for line in [f"touch {target}", f"echo x > {target}", f"ip addr > {target}"]:
        assert client.post("/api/command", json={"line": line}).status_code == 200
    assert not target.exists()
    assert tripwires == []


def test_whole_level_runs_with_tripwires_up(client, tripwires):
    for line in LEVEL.solution:
        assert client.post("/api/command", json={"line": line}).json()["status"] == "ok"
    assert client.get("/api/state").json()["snapshot"]["goal"]["met"] is True
    assert tripwires == []


def test_tripwires_work(tripwires):
    with pytest.raises(AssertionError):
        subprocess.run(["echo"])
    with pytest.raises(AssertionError):
        os.system("echo")
    assert tripwires == ["subprocess.run", "os.system"]
