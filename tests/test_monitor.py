"""The address monitor: it reports a changed pairing, and never blocks anything."""

from dataclasses import replace

import pytest

from playground.engine.actions import ForgeArpReply, Ping, SendTraffic
from playground.engine.engine import apply, run
from playground.engine.goals import check_goal
from playground.engine.scenarios import (
    ATTACKER_IP, ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, SERVER_IP, VICTIM_IP, VICTIM_MAC, office_lan,
)
from playground.engine.state import Alarm, Monitor
from playground.levels.registry import playable

RECORDS = {GATEWAY_IP: GATEWAY_MAC, VICTIM_IP: VICTIM_MAC, ATTACKER_IP: ATTACKER_MAC}
FOOL_VICTIM = ForgeArpReply("attacker", "victim", GATEWAY_IP)
FOOL_GATEWAY = ForgeArpReply("attacker", "gateway", VICTIM_IP)
RAISED = {"type": "monitor_alarm_raised"}


def watched(records=RECORDS):
    return replace(office_lan(), monitor=Monitor(dict(records)))


def kinds(events):
    return [e.kind for e in events]


def test_a_changed_pairing_raises_an_alarm():
    net, events = apply(watched(), FOOL_VICTIM)
    assert net.monitor.alarms == (
        Alarm("changed ethernet address", GATEWAY_IP, GATEWAY_MAC, ATTACKER_MAC, "ForgeArpReply", 1),)
    assert kinds(events) == ["sent", "accepted", "alarm"]
    assert events[-1].text == f"Monitor: ALARM. {GATEWAY_IP} was {GATEWAY_MAC}, now {ATTACKER_MAC}."
    assert net.monitor.records == RECORDS  # the record stays as it was


def test_the_alarm_stops_nothing():
    actions = [FOOL_VICTIM, SendTraffic("victim", SERVER_IP, "hello", "hi")]
    seen, seen_events = run(watched(), actions)
    plain, plain_events = run(office_lan(), actions)
    assert replace(seen, monitor=None) == plain
    assert [replace(e, monitor=()) for e in seen_events if e.kind != "alarm"] == list(plain_events)


def test_a_genuine_reply_raises_no_alarm_even_after_a_forged_one():
    for actions in ([Ping("attacker", GATEWAY_IP)], [FOOL_VICTIM, Ping("attacker", GATEWAY_IP)]):
        net, events = run(watched(), actions)
        answered = next(e for e in events if e.kind == "answered")
        assert answered.monitor[-1].result == "pairing matches, no alarm"
        assert len(net.monitor.alarms) == len(actions) - 1


def test_an_unrecorded_address_is_recorded_silently():
    net, events = apply(watched({}), Ping("attacker", GATEWAY_IP))
    assert net.monitor == Monitor({GATEWAY_IP: GATEWAY_MAC})
    assert "alarm" not in kinds(events)
    assert apply(net, FOOL_VICTIM)[0].monitor.alarms[0].old_mac == GATEWAY_MAC  # and watched from then on


def test_the_same_change_is_reported_once():
    net, events = run(watched(), [FOOL_VICTIM, FOOL_VICTIM])
    assert len(net.monitor.alarms) == 1 and kinds(events).count("alarm") == 1


def test_alarms_are_numbered_in_the_order_raised():
    net, _ = run(watched(), [FOOL_GATEWAY, FOOL_VICTIM])
    assert [(a.index, a.ip) for a in net.monitor.alarms] == [(1, VICTIM_IP), (2, GATEWAY_IP)]


def test_a_rejected_reply_still_raises_an_alarm():
    net = watched()
    net = net.with_host(net.host("victim").with_static(GATEWAY_IP, GATEWAY_MAC))
    after, events = apply(net, FOOL_VICTIM)
    assert kinds(events) == ["sent", "rejected", "alarm"] and len(after.monitor.alarms) == 1
    assert after.host("victim") == net.host("victim")


def test_the_alarm_goal():
    net, _ = apply(watched(), FOOL_VICTIM)
    assert check_goal(net, RAISED) and check_goal(net, {**RAISED, "ip": GATEWAY_IP})
    assert not check_goal(net, {**RAISED, "ip": VICTIM_IP})
    assert not check_goal(watched(), RAISED) and not check_goal(office_lan(), RAISED)


@pytest.mark.parametrize("level_id", ["arp-1", "arp-2", "arp-3", "arp-5"])
def test_the_other_levels_have_no_monitor(level_id):
    session = playable()[level_id].new_session()
    for line in playable()[level_id].solution:
        session, _ = session.step(line)
        assert session.network.monitor is None
        assert all(e.kind != "alarm" and e.monitor == () for e in session.last_events)
