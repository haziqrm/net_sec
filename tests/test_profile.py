"""PLAYGROUND_PROFILE: which levels the server offers. Uses a made-up registry."""

from dataclasses import replace

import pytest

from tests.classic import CLASSIC
from playground.levels.registry import LevelEntry, Module, offered
from playground.server.app import create_app
from tests.client import new_client


def entry(module, n, built=True):
    level_id = f"{module}-{n}"
    return LevelEntry(level_id, n, f"Level {n}", "A test level.",
                      replace(CLASSIC, id=level_id) if built else None)


FAKE = (
    Module("arp", "ARP", "", 1, (entry("arp", 1), entry("arp", 2), entry("arp", 3, built=False),
                                 entry("arp", 4), entry("arp", 5, built=False))),
    Module("tcp", "TCP", "", 2, (entry("tcp", 1),)),
)


def listed(client):
    return {lv["id"]: lv["status"] for m in client.get("/api/levels").json()["modules"] for lv in m["levels"]}


def can_play(client, level):
    return client.post("/api/reset", json={"level": level}).status_code == 200


def test_study_lists_and_plays_only_the_study_levels():
    client = new_client(create_app(profile="study", modules=FAKE))
    assert listed(client) == {"arp-1": "available", "arp-2": "available", "arp-3": "coming_soon"}
    assert [m["id"] for m in client.get("/api/levels").json()["modules"]] == ["arp"]
    assert {i for i in ("arp-1", "arp-2", "arp-3", "arp-4", "tcp-1") if can_play(client, i)} == {"arp-1", "arp-2"}


def test_full_offers_everything():
    client = new_client(create_app(profile="full", modules=FAKE))
    assert set(listed(client)) == {"arp-1", "arp-2", "arp-3", "arp-4", "arp-5", "tcp-1"}
    assert can_play(client, "arp-4") and can_play(client, "tcp-1")


@pytest.mark.parametrize("value, count", [("study", 3), ("full", 6), ("", 6), (None, 6)])
def test_profile_comes_from_the_environment_and_defaults_to_full(monkeypatch, value, count):
    if value is None:
        monkeypatch.delenv("PLAYGROUND_PROFILE", raising=False)
    else:
        monkeypatch.setenv("PLAYGROUND_PROFILE", value)
    assert len(listed(new_client(create_app(modules=FAKE)))) == count


def test_a_misspelt_profile_stops_the_server_from_starting(monkeypatch):
    monkeypatch.setenv("PLAYGROUND_PROFILE", "Study ")
    with pytest.raises(ValueError, match="unknown profile"):
        create_app()


@pytest.mark.parametrize("level_id", ["tcp-4", "tcp-5"])
def test_the_study_refuses_a_level_that_is_not_built_like_any_other(level_id):
    client = new_client(create_app(profile="study"))
    before = client.get("/api/state").json()
    refused, outside, unknown = (client.post("/api/reset", json={"level": i}) for i in (level_id, "arp-4", "arp-99"))
    assert refused.status_code == outside.status_code == unknown.status_code == 422
    assert refused.json() == outside.json() == unknown.json()
    assert client.get("/api/state").json() == before


def test_the_registry_itself_is_not_changed():
    offered("study", FAKE)
    assert len(FAKE[0].levels) == 5


def test_the_real_levels_in_both_profiles():
    study = listed(new_client(create_app(profile="study")))
    assert study == {"arp-1": "available", "arp-2": "available", "arp-3": "available"}
    full = listed(new_client(create_app(profile="full")))
    assert full == {**study, "arp-4": "available", "arp-5": "available", "arp-6": "available", "dns-1": "coming_soon", "firewall-1": "coming_soon",
                    "tcp-1": "available", "tcp-2": "available", "tcp-3": "available",
                    **{f"tcp-{n}": "coming_soon" for n in range(4, 6)}}


@pytest.mark.parametrize("level_id", ["arp-4", "arp-5", "arp-6", "tcp-1", "tcp-2", "tcp-3"])
def test_the_study_refuses_the_later_levels_like_one_that_does_not_exist(level_id):
    client = new_client(create_app(profile="study"))
    refused, unknown = (client.post("/api/reset", json={"level": level}) for level in (level_id, "arp-99"))
    assert (refused.status_code, refused.json()) == (unknown.status_code, unknown.json())
    assert refused.status_code == 422
    assert can_play(new_client(create_app(profile="full")), level_id)
