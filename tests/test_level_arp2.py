"""ARP Level 2, "In the Middle", played through the server's view of it."""

import pytest

from playground.engine.scenarios import GATEWAY_IP, VICTIM_IP
from playground.levels.arp_level2 import ARP_LEVEL_2 as LEVEL
from tests.course import met, play

FOOL_VICTIM = f"arp-reply --to {VICTIM_IP} --claim {GATEWAY_IP}"
FOOL_GATEWAY = f"arp-reply --to {GATEWAY_IP} --claim {VICTIM_IP}"


def kinds(r):
    return [(e["kind"], e["src"]) for e in r["events"]]


def test_the_recorded_solution_meets_the_steps_one_by_one():
    rs = play(LEVEL, *LEVEL.solution)
    assert [met(r) for r in rs] == [[False, False]] * 3 + [[True, False]] * 2 + [[True, True]]
    assert kinds(rs[3]) == [("intercepted", "victim"), ("forwarded", "attacker"),
                            ("intercepted", "server"), ("forwarded", "attacker")]
    assert kinds(rs[5]) == [("intercepted", "victim"), ("timeout", "victim")]


def test_forwarding_is_on_at_the_start_and_the_victim_notices_nothing():
    rs = play(LEVEL, FOOL_VICTIM, FOOL_GATEWAY, "wait")
    assert rs[0]["snapshot"]["forwarding"] is True
    assert rs[-1]["feedback"]["message"] == (
        "You captured the victim's request and the server's reply and passed them on.")
    assert rs[-1]["feedback"]["hint"] == "Nobody noticed anything this time."


def test_the_reply_alone_is_enough_for_both_steps():
    rs = play(LEVEL, FOOL_GATEWAY, "wait", "forward off", "wait")
    assert met(rs[1]) == [True, False] and met(rs[-1]) == [True, True]
    assert rs[-1]["feedback"]["message"] == (
        "You captured the server's reply and did not pass it on. Goal complete!")
    assert rs[-1]["feedback"]["hint"] == "The victim's connection timed out."


def test_the_steps_can_be_met_in_the_other_order():
    rs = play(LEVEL, FOOL_VICTIM, "forward off", "wait", FOOL_GATEWAY, "forward on", "wait")
    assert met(rs[2]) == [False, True] and rs[2]["snapshot"]["goal"]["met"] is False
    assert met(rs[-1]) == [True, True] and rs[-1]["snapshot"]["goal"]["met"] is True


@pytest.mark.parametrize("lines, message", [
    ([FOOL_VICTIM, "wait"], "You captured the victim's request and passed it on."),
    (["forward off", "wait"],
     "The victim's traffic went to the real gateway. You captured nothing. Redirect it first."),
    (["forward"], "forward is written like this: forward on|off"),
])
def test_what_is_not_enough_says_what_happened(lines, message):
    r = play(LEVEL, *lines)[-1]
    assert r["feedback"]["message"] == message and not any(met(r))
