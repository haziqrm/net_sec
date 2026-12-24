"""The view layer with levels unlike ARP Level 1, built here from data (not playable levels)."""

from dataclasses import replace

import pytest

from playground.engine.actions import SendTraffic
from playground.engine.scenarios import (
    ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, VICTIM_IP, simple_lan,
)
from tests.classic import CLASSIC, LOCKED
from playground.levels.level import GoalStep, Summary
from playground.server.view import INTERCEPT_LABEL, run_line, snapshot


def locked_victim_lan():
    """The usual network, but the victim's entry for the gateway is static from the start."""
    net = simple_lan()
    return net.with_host(net.host("victim").with_static(GATEWAY_IP, GATEWAY_MAC))


POISON_VICTIM = f"arpspoof -t {VICTIM_IP} --mac {ATTACKER_MAC} {GATEWAY_IP}"
POISON_GATEWAY = f"arpspoof -t {GATEWAY_IP} --mac {ATTACKER_MAC} {VICTIM_IP}"

# The victim cannot be fooled, so the way in is the gateway's entry for the victim.
RETURN_PATH = replace(
    CLASSIC,
    id="test-return-path",
    title="Test: The return path",
    goal_steps=(
        GoalStep("Poison the gateway's entry for the victim",
                 {"type": "arp_poisoned", "victim": "gateway", "ip": VICTIM_IP, "attacker": "attacker"}),
        GoalStep("Capture the reply", {"type": "traffic_captured", "attacker": "attacker", "src": "gateway"}),
    ),
    scenario=locked_victim_lan,
    scheduled=(SendTraffic(sender="gateway", dest_ip=VICTIM_IP, payload="200 OK welcome alice"),),
    traffic={"gateway": "reply"},
    defence=LOCKED.defence,
    solution=(POISON_GATEWAY, "wait"),
)


def play(level, *lines):
    session = level.new_session()
    responses = []
    for line in lines:
        session, r = run_line(level, session, line)
        responses.append(r)
    return session, responses


def states(snap):
    return {l["id"]: l["state"] for l in snap["links"]}


def test_attack_on_the_locked_victim_is_refused_and_changes_nothing():
    _, (r,) = play(RETURN_PATH, POISON_VICTIM)
    assert r["feedback"]["message"] == f"The victim refused the reply: its entry for {GATEWAY_IP} is locked."
    assert r["animations"][0]["outcome"] == "rejected"
    assert states(r["snapshot"]) == {
        "victim-junction": "normal", "junction-gateway": "normal", "junction-attacker": "idle"}


def test_poisoning_the_gateway_says_so():
    _, (r,) = play(RETURN_PATH, POISON_GATEWAY)
    assert r["feedback"]["level"] == "success"
    assert r["feedback"]["message"] == "The gateway now believes the victim is at your MAC."
    assert r["feedback"]["hint"] == "The gateway's next reply will come to you. Try wait."
    assert states(r["snapshot"]) == {
        "victim-junction": "bypassed", "junction-gateway": "poisoned", "junction-attacker": "poisoned"}
    assert r["snapshot"]["status"]["text"] == "Gateway poisoned, its victim traffic now comes to you"


def test_capturing_the_reply_meets_the_goal_and_colours_the_cables():
    _, (_, r) = play(RETURN_PATH, POISON_GATEWAY, "wait")
    assert r["feedback"]["message"] == (
        "You captured the gateway's reply and did not pass it on. Goal complete!")
    assert r["snapshot"]["goal"]["met"] is True
    assert r["snapshot"]["links"] == [
        {"id": "victim-junction", "state": "bypassed", "label": "bypassed"},
        {"id": "junction-gateway", "state": "intercepted", "label": None},
        {"id": "junction-attacker", "state": "intercepted", "label": INTERCEPT_LABEL},
    ]
    assert r["snapshot"]["status"]["text"] == "Goal reached, gateway's traffic captured, not forwarded"


def test_poisoning_the_wrong_host_points_at_the_right_one():
    dynamic = replace(RETURN_PATH, scenario=simple_lan)
    _, (r,) = play(dynamic, POISON_VICTIM)
    assert r["feedback"]["level"] == "warn"
    assert r["feedback"]["message"] == "You poisoned the victim's ARP table."
    assert r["feedback"]["hint"] == "The goal is the gateway's traffic to the victim, so poison the gateway."


def test_traffic_both_ways_shares_the_cables():
    both = replace(RETURN_PATH, scheduled=(*CLASSIC.scheduled, *RETURN_PATH.scheduled))
    _, rs = play(both, POISON_GATEWAY, "wait", "wait")
    assert [r["events"][0]["kind"] for r in rs[1:]] == ["delivered", "intercepted"]
    # The victim still reaches the gateway over its own cable; only the way back is yours.
    assert states(rs[-1]["snapshot"]) == {
        "victim-junction": "normal", "junction-gateway": "intercepted", "junction-attacker": "intercepted"}


@pytest.mark.parametrize("steps", [
    (GoalStep("Capture anything", {"type": "traffic_captured", "attacker": "attacker"}),),
    (),
])
def test_a_level_needs_no_poisoning_step(steps):
    level = replace(CLASSIC, goal_steps=steps)
    _, rs = play(level, POISON_VICTIM, "wait", "tcpdump")
    assert rs[-1]["snapshot"]["goal"]["met"] is bool(steps)
    assert states(rs[-1]["snapshot"])["junction-attacker"] == "intercepted"


def test_a_level_with_no_traffic_goals_or_cables_still_draws():
    level = replace(CLASSIC, goal_steps=(), scheduled=(), links=())
    snap = snapshot(level.new_session(), level)
    assert snap["links"] == [] and snap["status"] == {"state": "normal", "text": "Normal"}


def test_packets_and_cable_states_follow_the_cables_through_several_junctions():
    level = replace(
        CLASSIC,
        junctions={"switch-a": (300, 105), "switch-b": (480, 105)},
        links=(("v-a", "victim", "switch-a"), ("a-b", "switch-a", "switch-b"),
               ("b-g", "switch-b", "gateway"), ("b-me", "switch-b", "attacker")),
    )
    _, (spoof, wait) = play(level, POISON_VICTIM, "wait")
    assert spoof["animations"][0]["path"] == ["attacker", "switch-b", "switch-a", "victim"]
    assert wait["animations"][0]["path"] == ["victim", "switch-a", "switch-b", "attacker"]
    assert states(wait["snapshot"]) == {
        "v-a": "intercepted", "a-b": "intercepted", "b-g": "bypassed", "b-me": "intercepted"}


def test_a_level_can_start_with_locked_entries():
    level = replace(CLASSIC, static_entries=(("victim", GATEWAY_IP, GATEWAY_MAC),))
    session, (r,) = play(level, POISON_VICTIM)
    assert session.network.host("victim").static_entries == {GATEWAY_IP: GATEWAY_MAC}
    assert session.network.host("gateway").static_entries == {}
    assert {"check": "entry is static (locked)", "result": True} in r["events"][-1]["trace"]
    assert CLASSIC.new_session().network.host("victim").static_entries == {}


def test_a_level_is_won_only_when_every_step_is_met():
    steps = (CLASSIC.goal_steps[1], GoalStep("Time out", {"type": "connection_failed", "host": "victim"}))
    _, rs = play(replace(CLASSIC, goal_steps=steps), POISON_VICTIM, "wait")
    assert [s["met"] for s in rs[-1]["snapshot"]["goal"]["steps"]] == [True, False]
    assert rs[-1]["snapshot"]["goal"]["met"] is False
    _, rs = play(replace(CLASSIC, goal_steps=steps[::-1]), POISON_VICTIM, "wait")
    assert rs[-1]["snapshot"]["goal"]["met"] is False


def test_the_summary_is_sent_only_once_the_level_is_won():
    summary = Summary(attack="You did it.", practice="arpspoof", next="What now?", extra=(("Why", "Because."),))
    _, rs = play(replace(CLASSIC, summary=summary), POISON_VICTIM, "wait")
    assert snapshot(CLASSIC.new_session(), replace(CLASSIC, summary=summary))["summary"] is None
    assert [r["snapshot"]["summary"] is None for r in rs] == [True, False]
    assert rs[-1]["snapshot"]["summary"] == {"next": "What now?", "rows": [
        {"label": "Attack", "text": "You did it."}, {"label": "Why", "text": "Because."},
        {"label": "Defence", "text": "none"}, {"label": "Weakness type", "text": "none"},
        {"label": "Cost", "text": "none"}, {"label": "In practice", "text": "arpspoof"}]}


def test_the_commands_come_in_the_levels_order_with_their_templates():
    level = replace(CLASSIC, allowed=("wait", "help", "arp-reply"))
    commands = snapshot(level.new_session(), level)["level"]["commands"]
    assert [(c["name"], c["template"]) for c in commands] == [
        ("wait", "wait"), ("help", "help [command]"), ("arp-reply", "arp-reply --to <ip> --claim <ip>")]
    assert all(c["help"] for c in commands)
