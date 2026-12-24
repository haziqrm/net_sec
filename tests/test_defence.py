"""A level's defence: the rules come from the engine, every word of it from the level data."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from playground.engine.scenarios import ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, VICTIM_IP
from playground.levels.level import DETECT, PREVENT, PROTECT, Defence
from tests.classic import CLASSIC, LOCKED, classic_client

SPOOF = f"arpspoof -t {VICTIM_IP} --mac {ATTACKER_MAC} {GATEWAY_IP}"

# A defence that no level has, defined only here.
OTHER = replace(LOCKED, defence=Defence(
    name="Guard goose", line="A goose reads every reply.", label=DETECT,
    status="The goose is awake", rejected="Honk! {host} keeps {ip}.", why="Geese do not trust anyone.",
))


def cmd(client, line):
    r = client.post("/api/command", json={"line": line})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_forged_reply_is_rejected_and_nothing_is_captured():
    client = classic_client(LOCKED)
    r = cmd(client, SPOOF)
    assert [e["kind"] for e in r["events"]] == ["sent", "rejected"]
    assert [a["outcome"] for a in r["animations"]] == ["rejected"]
    victim = next(h for h in r["snapshot"]["hosts"] if h["name"] == "victim")
    assert victim["arp"][0]["mac"] == GATEWAY_MAC and victim["arp"][0]["locked"] is True
    cmd(client, "wait")
    r = cmd(client, "tcpdump")
    assert r["output"] == ["no packets captured"] and r["snapshot"]["goal"]["met"] is False


def test_another_defence_needs_only_data():
    client = classic_client(OTHER)
    snap = client.get("/api/state").json()["snapshot"]
    assert snap["level"]["defence"] == {
        "name": "Guard goose", "line": "A goose reads every reply.", "label": "detect"}
    assert snap["status"]["text"] == "The goose is awake"
    r = cmd(client, SPOOF)
    assert r["feedback"]["message"] == "Honk! victim keeps 10.0.0.1."
    assert r["events"][-1]["why"] == "Geese do not trust anyone."
    sent = json.dumps([snap, r["feedback"], [e["why"] for e in r["events"]]]).lower()
    assert "static" not in sent and "refused the reply" not in sent


@pytest.mark.parametrize("label", [PREVENT, DETECT, PROTECT])
def test_the_label_is_one_of_three(label):
    level = replace(LOCKED, defence=replace(LOCKED.defence, label=label))
    assert classic_client(level).get("/api/state").json()["snapshot"]["level"]["defence"]["label"] == label


def test_a_level_without_a_defence_has_none():
    assert classic_client(CLASSIC).get("/api/state").json()["snapshot"]["level"]["defence"] is None


def test_no_defence_wording_is_left_in_the_page_or_the_view():
    root = Path(__file__).resolve().parents[1]
    files = [root / "playground" / "server" / "view.py", *(root / "frontend" / "src").rglob("*.js*")]
    for f in files:
        text = f.read_text(encoding="utf-8").lower()
        for words in ("static arp entry", "locked (static)", "static (locked)", "defence-switch"):
            assert words not in text, (f.name, words)
