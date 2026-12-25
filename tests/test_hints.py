"""Graded hints in the level data: shape, content rules, and how they reach the page."""

import json
import re

import pytest

from playground.levels.registry import playable
from playground.shell.registry import COMMANDS
from tests.classic import CLASSIC as LEVEL, classic_client

IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
MAC = re.compile(r"\b[0-9a-f]{2}(?::[0-9a-f]{2}){5}\b", re.I)
ALL_HINTS = [(level, h) for level in playable().values() for s in level.goal_steps for h in s.hints]


def test_every_goal_step_has_hints():
    assert all(s.hints for level in playable().values() for s in level.goal_steps)


@pytest.mark.parametrize("level, text", ALL_HINTS)
def test_hints_never_contain_addresses(level, text):
    # A broadcast address is no host's, and the map says it.
    shown = {h.group.broadcast for h in level.scenario().hosts.values() if h.group}
    assert not set(IP.findall(text)) - shown and not MAC.search(text), text


@pytest.mark.parametrize("level, text", ALL_HINTS)
def test_code_in_hints_starts_with_a_command_or_an_option_of_the_level(level, text):
    usage = " ".join(COMMANDS[name].usage_without(level.hidden_flags) for name in level.allowed)
    options = re.findall(r"--[\w-]+", usage)
    for code in re.findall(r"`([^`]+)`", text):
        assert code.split()[0] in (*level.allowed, *options), code


@pytest.fixture
def client():
    return classic_client()


def ask(client, step, **extra):
    return client.post("/api/hint", json={"step": step, **extra})


def test_hint_text_and_solution_are_not_sent_before_they_are_asked_for(client):
    reset = client.post("/api/reset")
    for response in (reset, client.get("/api/state"), client.post("/api/command", json={"line": "help"})):
        body = response.text
        for hint in (h for s in LEVEL.goal_steps for h in s.hints):
            assert json.dumps(hint)[1:-1] not in body
        for line in LEVEL.solution:
            assert "arpspoof -t" not in line or line not in body
        for step in LEVEL.walkthrough:
            assert json.dumps(step.caption)[1:-1] not in body
    level = client.get("/api/state").json()["snapshot"]["level"]
    assert "hints" not in level and level["hint_counts"] == [3, 3] and level["has_example"] is True


def test_hints_come_one_at_a_time_in_order(client):
    for n, text in enumerate(LEVEL.goal_steps[0].hints, start=1):
        assert ask(client, 1).json() == {"step": 1, "level": n, "total": 3, "text": text}
    assert ask(client, 1).status_code == 422  # there is no fourth
    assert ask(client, 2).json()["level"] == 1  # each step counts on its own


def test_reset_starts_the_hints_again(client):
    ask(client, 1)
    ask(client, 1)
    client.post("/api/reset")
    assert ask(client, 1).json()["level"] == 1


@pytest.mark.parametrize("body", [{"step": 0}, {"step": 3}, {"step": "x"}, {}])
def test_a_hint_for_no_such_step_is_rejected(client, body):
    assert client.post("/api/hint", json=body).status_code == 422


def test_hint_does_not_change_the_game(client):
    before = client.get("/api/state").json()
    ask(client, 1)
    assert client.get("/api/state").json() == before
