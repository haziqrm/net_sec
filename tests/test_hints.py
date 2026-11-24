"""Graded hints in the level data: shape, content rules, and how they reach the page."""

import re

import pytest
from fastapi.testclient import TestClient

from playground.levels.arp_level1 import ARP_LEVEL_1 as LEVEL
from playground.server.app import create_app

IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
MAC = re.compile(r"\b[0-9a-f]{2}(?::[0-9a-f]{2}){5}\b", re.I)
ALL_HINTS = [(i, j, h) for i, s in enumerate(LEVEL.goal_steps) for j, h in enumerate(s.hints)]


def test_every_goal_step_has_three_hints():
    assert [len(s.hints) for s in LEVEL.goal_steps] == [3] * len(LEVEL.goal_steps)


@pytest.mark.parametrize("step, level, text", ALL_HINTS)
def test_hints_never_contain_addresses(step, level, text):
    assert not IP.search(text) and not MAC.search(text), text


@pytest.mark.parametrize("step, level, text", ALL_HINTS)
def test_code_in_hints_is_an_allowed_command(step, level, text):
    for code in re.findall(r"`([^`]+)`", text):
        assert code.split()[0] in LEVEL.allowed, code


def test_hints_are_in_the_snapshot():
    snap = TestClient(create_app()).get("/api/state").json()["snapshot"]
    assert snap["level"]["hints"] == [list(s.hints) for s in LEVEL.goal_steps]


@pytest.fixture
def client():
    return TestClient(create_app())


def test_hints_used_are_recorded_in_order(client):
    assert client.post("/api/hint", json={"step": 1, "level": 1}).status_code == 200
    r = client.post("/api/hint", json={"step": 1, "level": 2}).json()
    assert [(h["step"], h["level"]) for h in r["hints_used"]] == [(1, 1), (1, 2)]
    assert all("clock" in h for h in r["hints_used"])


def test_reset_clears_hints_used(client):
    client.post("/api/hint", json={"step": 2, "level": 1})
    client.post("/api/reset")
    r = client.post("/api/hint", json={"step": 1, "level": 1}).json()
    assert [(h["step"], h["level"]) for h in r["hints_used"]] == [(1, 1)]


@pytest.mark.parametrize("body", [{"step": 0, "level": 1}, {"step": 1, "level": 0}, {"step": 3, "level": 1},
                                  {"step": 1, "level": 4}, {"step": "x", "level": 1}, {}])
def test_out_of_range_hint_is_rejected(client, body):
    assert client.post("/api/hint", json=body).status_code == 422


def test_hint_does_not_change_the_game(client):
    before = client.get("/api/state").json()
    client.post("/api/hint", json={"step": 1, "level": 3})
    assert client.get("/api/state").json() == before
