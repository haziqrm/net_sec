"""What is said about defences follows the ones there really are, whatever an edit changed."""

import json
from dataclasses import replace

import pytest

from playground.engine.edits import (
    LockEntry, SetEncryption, SetLink, SetMonitor, SetTcp, UnlockEntry, apply_edits, defences_on,
)
from playground.levels.defences import as_played, in_force, says
from playground.levels.registry import playable
from playground.server.view import run_line, snapshot

LEVELS = playable()
DEFENDED = [(i, n) for i, level in LEVELS.items() for n in range(len(level.defences))]


class Table:
    """A level on the lecturer's table: lines are run and edits made, always in the level as it is now."""

    def __init__(self, level_id):
        self.level = LEVELS[level_id]
        self.session = self.level.new_session()

    @property
    def now(self):
        return as_played(self.level, self.session.network, self.session.scheduled)

    def edit(self, *edits):
        net, schedule = apply_edits(self.session.network, self.session.scheduled, edits)
        self.session = replace(self.session, network=net, scheduled=schedule)
        return self

    def run(self, *lines):
        for line in lines:
            self.session, response = run_line(self.now, self.session, line)
        return response

    @property
    def snap(self):
        return snapshot(self.session, self.now)


@pytest.mark.parametrize("level", LEVELS.values(), ids=LEVELS)
def test_an_unedited_level_is_the_level_itself(level):
    s = level.new_session()
    assert as_played(level, s.network, s.scheduled) is level
    assert all(d.on and d.off for d in level.defences)


@pytest.mark.parametrize("level_id, n", DEFENDED)
def test_every_defence_goes_off_and_on_again(level_id, n):
    t = Table(level_id)
    d, start, before = t.level.defences[n], t.session, t.snap
    t.edit(*d.off)
    assert d not in in_force(t.level, t.session.network, t.session.scheduled)
    assert not set(d.on) & set(defences_on(t.session.network, t.session.scheduled))
    assert d.name not in json.dumps([t.snap["level"].get(k) for k in ("defence", "more_defences")])
    assert t.snap["status"]["text"]
    assert (t.snap["status"] != before["status"]) is (n == 0)  # the status line is the first one's
    t.edit(*d.on)
    assert t.session.network == start.network and t.now is t.level
    assert t.snap == before


@pytest.mark.parametrize("level_id", ["arp-3", "arp-4", "arp-5"])
def test_without_its_defence_a_level_is_normal(level_id):
    t = Table(level_id)
    t.edit(*t.level.defence.off)
    assert t.snap["status"] == {"state": "normal", "text": "Normal, victim talking to server"}
    assert t.snap["level"]["defence"] is None


def test_the_second_defence_has_a_status_of_its_own_once_the_first_is_gone():
    t = Table("arp-6").edit(UnlockEntry("reception", "gateway"))
    assert t.snap["status"]["text"] == "Protected, Accounts' traffic is encrypted"
    assert [t.snap["level"]["defence"]["name"], "more_defences" in t.snap["level"]] == ["Encryption (HTTPS)", False]


# ----- the messages that would be false in the words of the level's own defence --------

FLOOD = "send-syn --to 203.0.113.7 --port 80 --from random --count 12"


def test_cookies_on_the_blocklist_level_do_not_say_that_an_address_is_blocked():
    r = Table("tcp-2").edit(SetTcp("server", "cookies", True)).run(FLOOD)
    assert r["feedback"]["message"] == "The server answered without keeping a record."
    assert "block" not in json.dumps([e["why"] for e in r["events"]])


def test_a_blocklist_on_the_cookie_level_does_not_say_that_the_server_answered():
    t = Table("tcp-3").edit(SetTcp("server", "cookies", False), SetTcp("server", "source_limit", 2))
    r = t.run("send-syn --to 203.0.113.7 --port 80 --count 3")
    assert r["feedback"]["message"].startswith("The server has blocked your address and drops every packet from it. It kept 2 half-open connections")
    assert "answered without" not in json.dumps(r)
    assert "hold 2 half-open connections" in r["events"][0]["why"]


def test_another_workstations_lock_is_not_called_receptions():
    t = Table("arp-6").edit(LockEntry("intranet", "gateway"))
    r = t.run("nmap -sn 10.0.0.0/24", "arp-reply --to 10.0.0.13 --claim 10.0.0.1")
    assert r["feedback"]["message"] == (
        "Rejected: the Intranet's entry for 10.0.0.1 is static (locked), so it ignores your reply.")
    r = t.run("arp-reply --to 10.0.0.11 --claim 10.0.0.1")
    assert r["feedback"]["message"].startswith("Rejected: Reception's entry for 10.0.0.1")


# ----- defences a level did not have ---------------------------------------------------

def test_a_queue_that_fills_is_not_blamed_on_a_blocklist_that_is_off():
    t = Table("tcp-2").edit(SetTcp("server", "source_limit", None))
    r = t.run("send-syn --to 203.0.113.7 --port 80 --count 12")
    assert "The server kept 8 half-open connections and dropped 4." in r["feedback"]["message"]
    assert t.run("wait")["snapshot"]["goal"]["met"]


def test_another_limit_is_described_with_its_own_number():
    t = Table("tcp-2").edit(SetTcp("server", "source_limit", 1))
    d = t.now.defence
    assert "more than 1 half-open connection." in d.line and "hold 1 half-open connection." in d.why
    assert len(t.now.defences) == 1


def test_a_monitor_on_another_level_shows_its_alarm_in_the_status_line():
    t = Table("arp-3").edit(SetMonitor(True))
    assert t.snap["status"]["text"] == LEVELS["arp-3"].defence.status
    r = t.run("arp-reply --to 10.0.0.1 --claim 10.0.0.5")
    assert r["snapshot"]["status"]["text"].startswith("Alarm: ")
    assert r["events"][-1]["why"] == LEVELS["arp-4"].defence.why


def test_encryption_on_another_level_says_why_it_cannot_be_read():
    t = Table("arp-1").edit(SetEncryption("victim", True))
    assert t.snap["status"]["text"] == "Protected, the victim's traffic is encrypted"
    r = t.run("arp-reply --to 10.0.0.5 --claim 10.0.0.1", "wait")
    taken = next(e for e in r["events"] if e["kind"] == "intercepted")
    assert taken["why"].endswith(LEVELS["arp-5"].defence.why)


def test_what_an_edit_did_is_said_with_the_levels_names():
    level = LEVELS["arp-6"]
    assert [says(level, e) for e in (
        LockEntry("accounts", "gateway"), UnlockEntry("reception", "gateway"), SetMonitor(False),
        SetEncryption("intranet", True), SetEncryption("accounts", False),
        SetTcp("server", "cookies", False), SetTcp("server", "queue_size", 1), SetTcp("server", "lifetime", 5),
        SetTcp("server", "source_limit", 2), SetTcp("server", "source_limit", None),
        SetLink("attacker", "out", 3), SetLink("server", "in", None),
    )] == [
        "Accounts' entry for the gateway is locked", "Reception's entry for the gateway is not locked",
        "The address monitor is off", "The Intranet's traffic is encrypted", "Accounts' traffic is not encrypted",
        "The server does not use SYN cookies", "The server has room for 1 half-open connection",
        "The server waits 5 ticks for the last ACK",
        "The server blocks an address that asks for more than 2 half-open connections", "The server blocks no address",
        "The attacker can send 3 packets a tick", "The server can get any number of packets a tick",
    ]
