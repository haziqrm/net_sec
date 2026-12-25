"""Tests for the module and level list behind the menus."""

import json
from dataclasses import replace

import pytest

from playground.levels.arp_level1 import ARP_LEVEL_1
from playground.levels.level import TIERS
from playground.levels.registry import (
    MODULES, PLACEHOLDER, STUDY, STUDY_LEVELS, LevelEntry, levels_json, offered, playable,
)
from playground.server.view import goal_json
from tests.client import new_client


@pytest.fixture
def client():
    return new_client()


def test_levels_endpoint_lists_the_modules_in_order(client):
    r = client.get("/api/levels")
    assert r.status_code == 200
    modules = r.json()["modules"]
    assert [m["id"] for m in modules] == ["arp", "dns", "tcp", "firewall"]
    assert [m["order"] for m in modules] == [1, 2, 3, 4]


def test_a_level_is_available_exactly_when_it_can_be_played(client):
    modules = client.get("/api/levels").json()["modules"]
    status = {lv["id"]: lv["status"] for m in modules for lv in m["levels"]}
    assert {i for i, s in status.items() if s == "available"} == set(playable())
    assert set(status.values()) <= {"available", "coming_soon"}
    for m in modules:
        some = any(lv["status"] == "available" for lv in m["levels"])
        assert m["status"] == ("available" if some else "coming_soon")


def test_every_level_has_a_known_tier(client):
    levels = [lv for m in client.get("/api/levels").json()["modules"] for lv in m["levels"]]
    assert all(lv["tier"] in TIERS for lv in levels)
    assert ARP_LEVEL_1.tier == "course"
    beyond = replace(ARP_LEVEL_1, tier="beyond")
    assert LevelEntry("arp-9", 9, "Later", "Later", beyond).tier == "beyond"


def test_every_playable_level_matches_its_entry_and_can_be_won():
    assert "arp-1" in playable()
    for level_id, level in playable().items():
        assert level.id == level_id and level.solution
        session = level.new_session()
        for line in level.solution:
            session.execute(line)
        assert goal_json(session.network, level)["met"], level_id


def test_levels_are_numbered_in_order_within_a_module(client):
    for m in client.get("/api/levels").json()["modules"]:
        assert [lv["number"] for lv in m["levels"]] == list(range(1, len(m["levels"]) + 1))
        assert all(lv["id"] == f"{m['id']}-{lv['number']}" for lv in m["levels"])


def test_the_arp_levels_run_from_1_to_6(client):
    arp = client.get("/api/levels").json()["modules"][0]["levels"]
    assert [(lv["number"], lv["status"]) for lv in arp] == [
        (1, "available"), (2, "available"), (3, "available"), (4, "available"), (5, "available"), (6, "available")]
    assert arp[3]["title"] == "Stored Records" and arp[4]["title"] == "Can't Read It"
    assert arp[5]["title"] == "The Whole Office"
    assert arp[4]["blurb"] == "Intercept encrypted traffic. What can you still do?"


def test_the_tcp_module_has_two_levels_to_play_and_three_to_come(client):
    tcp = client.get("/api/levels").json()["modules"][2]
    assert tcp["status"] == "available" and tcp["blurb"] == "How connections open, and how they are attacked."
    assert [(lv["id"], lv["title"], lv["status"], lv["tier"]) for lv in tcp["levels"]] == [
        ("tcp-1", "The Half-Open Door", "available", "course"),
        ("tcp-2", "Spoofed Sources", "available", "course"),
        ("tcp-3", "Past the Cookies", "coming_soon", "course"),
        ("tcp-4", "Guess the Number", "coming_soon", "course"),
        ("tcp-5", "Random Numbers", "coming_soon", "course")]
    assert all(lv["blurb"] for lv in tcp["levels"])


def test_no_tcp_level_is_in_the_study():
    assert STUDY_LEVELS == {"arp-1", "arp-2", "arp-3"}
    assert [m.id for m in offered(STUDY)] == ["arp"]


def test_placeholder_text_is_never_sent():
    # The registry still holds placeholders, but the API sends null in their place.
    assert any(e.title == PLACEHOLDER for m in MODULES for e in m.levels)
    text = json.dumps(levels_json())
    assert "placeholder" not in text.lower()
    arp1 = levels_json()["modules"][0]["levels"][0]
    assert arp1["title"] and arp1["blurb"]


def test_reset_defaults_to_arp_level_1_and_says_so(client):
    r = client.post("/api/reset").json()
    assert r["level"] == "arp-1" and r["snapshot"]["level"]["id"] == "arp-1"
    assert client.get("/api/state").json()["level"] == "arp-1"


def test_reset_takes_an_available_level_id(client):
    r = client.post("/api/reset", json={"level": "arp-1"})
    assert r.status_code == 200 and r.json()["level"] == "arp-1"


NOT_PLAYABLE = [e.id for m in MODULES for e in m.levels if e.level is None]


@pytest.mark.parametrize("level", [*NOT_PLAYABLE, "nope", ""])
def test_reset_refuses_unknown_or_coming_soon_levels(client, level):
    before = client.get("/api/state").json()["game"]
    r = client.post("/api/reset", json={"level": level})
    assert r.status_code == 422
    assert client.get("/api/state").json()["game"] == before  # the game was not touched
