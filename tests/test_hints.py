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
