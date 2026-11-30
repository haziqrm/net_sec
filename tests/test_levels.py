"""Tests for the module and level list behind the menus."""

import json

import pytest
from fastapi.testclient import TestClient

from playground.levels.registry import MODULES, PLACEHOLDER, levels_json, playable
from playground.server.app import create_app


@pytest.fixture
def client():
    return TestClient(create_app())


def test_levels_endpoint_lists_the_modules_in_order(client):
    r = client.get("/api/levels")
    assert r.status_code == 200
    modules = r.json()["modules"]
    assert [m["id"] for m in modules] == ["arp", "dns", "tcp", "firewall"]
    assert [m["order"] for m in modules] == [1, 2, 3, 4]


def test_only_arp_level_1_is_available(client):
    modules = client.get("/api/levels").json()["modules"]
    status = {lv["id"]: lv["status"] for m in modules for lv in m["levels"]}
    assert status == {"arp-1": "available", "arp-2": "coming_soon", "arp-3": "coming_soon",
                      "dns-1": "coming_soon", "tcp-1": "coming_soon", "firewall-1": "coming_soon"}
    assert {m["id"]: m["status"] for m in modules} == {
        "arp": "available", "dns": "coming_soon", "tcp": "coming_soon", "firewall": "coming_soon"}
    assert list(playable()) == ["arp-1"]


def test_levels_are_numbered_in_order_within_a_module(client):
    for m in client.get("/api/levels").json()["modules"]:
        assert [lv["number"] for lv in m["levels"]] == list(range(1, len(m["levels"]) + 1))
        assert all(lv["id"] == f"{m['id']}-{lv['number']}" for lv in m["levels"])


def test_placeholder_text_is_never_sent():
    # The registry still holds placeholders, but the API sends null in their place.
    assert any(e.title == PLACEHOLDER for m in MODULES for e in m.levels)
    text = json.dumps(levels_json())
    assert "placeholder" not in text.lower()
    arp1 = levels_json()["modules"][0]["levels"][0]
    assert arp1["title"] and arp1["blurb"]
