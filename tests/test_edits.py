"""Edits: changes to a running network that nobody on it makes. Plain data, and no event."""

import json
from dataclasses import replace

import pytest

from playground.engine.actions import SendSyn, SendTraffic
from playground.engine.edits import (
    KINDS, MOST, STAND_IN, EditError, LockEntry, SetEncryption, SetLink, SetMonitor, SetTcp, UnlockEntry, apply_edit,
    apply_edits, defences_on, edit_from_json, edit_to_json, with_edit,
)
from playground.engine.engine import apply, run
from playground.engine.scenarios import ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, VICTIM_IP, office_lan
from playground.levels.arp_level5 import ARP_LEVEL_5
from playground.levels.arp_level6 import ARP_LEVEL_6
from playground.levels.registry import playable
from playground.levels.tcp_level2 import TCP_LEVEL_2
from playground.levels.tcp_level3 import TCP_LEVEL_3
from playground.levels.tcp_shop import SERVER_IP

ONE_OF_EACH = [
    (LockEntry("victim", "gateway"), {"edit": "lock_entry", "host": "victim", "of": "gateway"}),
    (UnlockEntry("victim", "gateway"), {"edit": "unlock_entry", "host": "victim", "of": "gateway"}),
    (SetMonitor(True), {"edit": "set_monitor", "on": True}),
    (SetEncryption("victim", False), {"edit": "set_encryption", "host": "victim", "on": False}),
    (SetTcp("server", "cookies", True), {"edit": "set_tcp", "host": "server", "field": "cookies", "value": True}),
    (SetTcp("server", "source_limit", None), {"edit": "set_tcp", "host": "server", "field": "source_limit", "value": None}),
    (SetLink("attacker", "out", 3), {"edit": "set_link", "host": "attacker", "way": "out", "limit": 3}),
]


def shop(level, *lines):
    """The network of a TCP level after these lines."""
    session = level.new_session()
    for line in lines:
        session, _ = session.step(line)
    return session.network


def tcp(net):
    return net.host("server").tcp


# ----- the JSON form ---------------------------------------------------------------

def test_every_kind_has_an_example_here():
    assert {data["edit"] for _, data in ONE_OF_EACH} == set(KINDS)


@pytest.mark.parametrize("edit, data", ONE_OF_EACH)
def test_an_edit_survives_a_round_trip_through_json(edit, data):
    assert edit_to_json(edit) == data
    assert edit_from_json(json.loads(json.dumps(edit_to_json(edit)))) == edit


@pytest.mark.parametrize("data", [
    None, [], "lock_entry", {}, {"edit": "reboot"}, {"edit": ["lock_entry"]}, {"edit": "lock_entry"},
    {"edit": "lock_entry", "host": "victim"},
    {"edit": "lock_entry", "host": "victim", "of": "gateway", "mac": ATTACKER_MAC},
    {"edit": "lock_entry", "host": "victim", "of": None},
    {"edit": "lock_entry", "host": "", "of": "gateway"},
    {"edit": "set_monitor", "on": 1}, {"edit": "set_monitor", "on": "yes"},
    {"edit": "set_encryption", "host": 5, "on": True},
    {"edit": "set_tcp", "host": "server", "field": "blocked", "value": 1},
    {"edit": "set_tcp", "host": "server", "field": ["cookies"], "value": True},
    {"edit": "set_tcp", "host": "server", "field": "cookies", "value": 1},
    {"edit": "set_tcp", "host": "server", "field": "queue_size", "value": None},
    {"edit": "set_tcp", "host": "server", "field": "queue_size", "value": True},
    {"edit": "set_tcp", "host": "server", "field": "lifetime", "value": 0},
    {"edit": "set_tcp", "host": "server", "field": "source_limit", "value": MOST + 1},
    {"edit": "set_tcp", "host": "server", "field": "source_limit", "value": 2.0},
    {"edit": "set_link", "host": "server", "way": "up", "limit": 3},
    {"edit": "set_link", "host": "server", "way": {}, "limit": 3},
    {"edit": "set_link", "host": "server", "way": "in", "limit": "3"},
])
def test_anything_else_is_refused(data):
    with pytest.raises(EditError):
        edit_from_json(data)


@pytest.mark.parametrize("level, edit", [
    ("arp-1", LockEntry("nobody", "gateway")), ("arp-1", LockEntry("victim", "victim")),
    ("arp-1", LockEntry("victim", "server")), ("arp-1", UnlockEntry("server", "gateway")),
    ("arp-1", SetTcp("server", "cookies", True)), ("arp-1", SetEncryption("gateway", True)),
    ("arp-1", SetEncryption("nobody", True)), ("arp-1", SetLink("nobody", "in", 3)),
    ("tcp-1", LockEntry("customer", "server")), ("tcp-1", SetMonitor(True)), ("tcp-1", SetMonitor(False)),
    ("tcp-1", SetEncryption("customer", True)), ("tcp-1", SetTcp("customer", "cookies", True)),
])
def test_an_edit_that_makes_no_sense_on_the_network_is_refused(level, edit):
    session = playable()[level].new_session()
    with pytest.raises(EditError):
        apply_edit(session.network, session.scheduled, edit)


# ----- what each does --------------------------------------------------------------

def test_a_lock_holds_the_real_pairing_and_mends_a_changed_one():
    net = office_lan()
    fooled = net.with_host(net.host("victim").with_arp(GATEWAY_IP, ATTACKER_MAC))
    locked, _ = apply_edit(fooled, (), LockEntry("victim", "gateway"))
    assert locked.host("victim").arp_table == locked.host("victim").static_entries == {GATEWAY_IP: GATEWAY_MAC}


def test_an_unlocked_entry_stays_but_can_be_changed_again():
    net, _ = apply_edit(office_lan(), (), LockEntry("victim", "gateway"))
    net, _ = apply_edit(net, (), UnlockEntry("victim", "gateway"))
    assert net == office_lan()


def test_only_the_named_entry_is_unlocked():
    session = ARP_LEVEL_6.new_session()
    edits = (LockEntry("gateway", "reception"), LockEntry("gateway", "intranet"), UnlockEntry("gateway", "reception"))
    net, _ = apply_edits(session.network, (), edits)
    assert list(net.host("gateway").static_entries) == [net.host("intranet").ip]
    assert net.host("reception").static_entries == session.network.host("reception").static_entries != {}


def test_a_new_monitor_has_the_real_pairings_and_no_alarms():
    net, _ = apply_edit(office_lan(), (), SetMonitor(True))
    assert net.monitor.records == {h.ip: h.mac for h in net.lan()} and net.monitor.alarms == ()
    assert apply_edit(net, (), SetMonitor(False))[0] == office_lan()


def test_encryption_changes_only_that_hosts_traffic():
    session = ARP_LEVEL_6.new_session()
    _, schedule = apply_edit(session.network, session.scheduled, SetEncryption("intranet", True))
    assert [a.encrypted for a in schedule] == [False, True, True]
    assert replace(schedule[1], encrypted=False) == session.scheduled[1]
    _, back = apply_edit(session.network, schedule, SetEncryption("intranet", False))
    assert back == session.scheduled  # its text is no secret, so it is sent as it is


@pytest.mark.parametrize("level, host", [(ARP_LEVEL_5, "victim"), (ARP_LEVEL_6, "accounts")])
def test_secret_text_is_replaced_when_its_encryption_goes(level, host):
    session = level.new_session()
    secret = next(a for a in session.scheduled if a.sender == host)
    assert secret.secret
    net, schedule = apply_edit(session.network, session.scheduled, SetEncryption(host, False))
    for on in (False, True):  # it does not come back with the encryption either
        net, schedule = apply_edit(net, schedule, SetEncryption(host, on))
        sent = next(a for a in schedule if a.sender == host)
        assert sent.encrypted is on
        assert sent.payload.startswith(STAND_IN) and sent.reply.startswith(STAND_IN)
        assert secret.payload not in repr(schedule) and secret.reply not in repr(schedule)


def test_every_encrypted_text_of_a_level_is_marked_as_secret():
    sent = [a for level in playable().values() for a in level.scheduled if isinstance(a, SendTraffic)]
    assert [a for a in sent if a.encrypted != a.secret] == [] and any(a.secret for a in sent)


def test_a_stand_in_for_traffic_without_a_reply_has_none():
    _, (sent,) = apply_edit(office_lan(), (SendTraffic("victim", GATEWAY_IP, "x", None, True, True),),
                            SetEncryption("victim", False))
    assert sent.reply is None


def test_a_blocklist_that_is_turned_off_is_emptied():
    net = shop(TCP_LEVEL_2, f"send-syn --to {SERVER_IP} --port 80 --count 5")
    assert tcp(net).blocked
    net, _ = apply_edit(net, (), SetTcp("server", "source_limit", None))
    assert (tcp(net).source_limit, tcp(net).blocked) == (None, ())


def test_cookies_drop_the_half_open_connections():
    net = shop(TCP_LEVEL_2, f"send-syn --to {SERVER_IP} --port 80 --count 3")
    assert len(tcp(net).half_open) == 3
    assert tcp(apply_edit(net, (), SetTcp("server", "cookies", True))[0]).half_open == ()


def test_a_shorter_queue_keeps_the_oldest_that_fit():
    net = shop(TCP_LEVEL_2, f"send-syn --to {SERVER_IP} --port 80 --count 3")
    after, _ = apply_edit(net, (), SetTcp("server", "queue_size", 2))
    assert tcp(after).half_open == tcp(net).half_open[:2]


@pytest.mark.parametrize("way, limit, used", [("out", 1, 1), ("out", 2, 2), ("out", 9, 2), ("out", None, 0), ("in", 1, 1)])
def test_a_new_link_limit_never_leaves_more_carried_than_it_carries(way, limit, used):
    net = shop(TCP_LEVEL_3, f"send-syn --to {SERVER_IP} --port 80 --count 2")
    host = "attacker" if way == "out" else "server"
    net, _ = apply_edit(net, (), SetLink(host, way, limit))
    assert (net.host(host).sent if way == "out" else net.host(host).arrived) == used
    after, events = apply(net, SendSyn("attacker", SERVER_IP, 80, count=3))
    assert events and after.host(host).sent >= net.host(host).sent


# ----- lists of edits --------------------------------------------------------------

@pytest.mark.parametrize("level_id, level", playable().items())
def test_an_edit_that_holds_already_changes_nothing(level_id, level):
    s = level.new_session()
    for edit in defences_on(s.network, s.scheduled):
        assert apply_edit(s.network, s.scheduled, edit) == (s.network, s.scheduled)


def test_the_defences_of_every_level():
    found = {i: defences_on((s := level.new_session()).network, s.scheduled) for i, level in playable().items()}
    assert {i: d for i, d in found.items() if d} == {
        "arp-3": (LockEntry("victim", "gateway"),),
        "arp-4": (SetMonitor(True),),
        "arp-5": (SetEncryption("victim", True),),
        "arp-6": (LockEntry("reception", "gateway"), SetEncryption("accounts", True)),
        "tcp-2": (SetTcp("server", "source_limit", 4),),
        "tcp-3": (SetTcp("server", "cookies", True),),
    }


def test_a_later_edit_takes_the_place_of_one_of_the_same_thing():
    edits = with_edit((), LockEntry("victim", "gateway"))
    edits = with_edit(edits, SetMonitor(True))
    edits = with_edit(edits, LockEntry("gateway", "victim"))
    assert with_edit(edits, UnlockEntry("victim", "gateway")) == (
        SetMonitor(True), LockEntry("gateway", "victim"), UnlockEntry("victim", "gateway"))
    settings = with_edit(with_edit((), SetTcp("server", "cookies", True)), SetTcp("server", "lifetime", 2))
    assert len(settings) == 2


def test_an_edit_leaves_no_event_and_no_frame():
    net, _ = run(office_lan(), ())
    after, _ = apply_edits(net, (), (LockEntry("victim", "gateway"), SetMonitor(True), LockEntry("gateway", "victim")))
    assert (after.frames, after.clock, after.captured) == (net.frames, net.clock, net.captured)
    assert after.host("gateway").static_entries == {VICTIM_IP: after.host("victim").mac}
