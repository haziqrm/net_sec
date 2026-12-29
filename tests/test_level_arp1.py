"""ARP Level 1, "Who's the Router?", played through the server's view of it."""

from pathlib import Path

import pytest

from playground.engine.scenarios import ATTACKER_MAC, GATEWAY_IP, SERVER_IP, VICTIM_IP
from playground.levels.arp_level1 import ARP_LEVEL_1 as LEVEL, LOGIN
from playground.server.view import build_example
from tests.course import met, play, victim_row, went_by

TOUR = Path(__file__).parents[1] / "frontend" / "src" / "tour" / "steps.js"
ATTACK = f"arp-reply --to {VICTIM_IP} --claim {GATEWAY_IP}"
SWAPPED = f"arp-reply --to {GATEWAY_IP} --claim {VICTIM_IP}"


def test_the_recorded_solution_meets_the_steps_one_by_one():
    rs = play(LEVEL, *LEVEL.solution)
    assert [met(r) for r in rs] == [[False, False]] * 3 + [[True, False], [True, True]]
    assert victim_row(rs[-1])["mac"] == ATTACKER_MAC
    login = rs[-1]["snapshot"]["frames"][-1]
    assert (login["src"], login["dst"], login["payload"], login["fate"]) == (
        VICTIM_IP, SERVER_IP, LOGIN, "forwarded")


def test_the_victim_notices_nothing():
    r = play(LEVEL, *LEVEL.solution)[-1]
    assert [e["kind"] for e in r["events"]] == ["intercepted", "forwarded", "delivered"]
    assert r["feedback"]["message"] == "You captured the victim's login and passed it on. Goal complete!"
    assert r["feedback"]["hint"] == "The server's reply went past you, straight to the victim."


def test_the_worked_example_is_the_solution_and_wins():
    example = build_example(LEVEL)
    assert example["lines"] == list(LEVEL.solution) and example["goal_met"] is True


@pytest.mark.parametrize("lines, message", [
    ([SWAPPED], "The gateway now sends replies meant for the victim to you. That command did not change where "
                "the victim sends its own traffic. Whose traffic do you want to see?"),
    ([f"arp-reply --to {VICTIM_IP} --claim 10.0.0.9"],
     "10.0.0.9 is your own address. To intercept the victim you have to claim someone else's, the machine "
     "it sends its traffic to."),
    (["wait"], "The victim's traffic went to the real gateway. You captured nothing. Redirect it first."),
    (["ping 10.0.0.77"], "No host answers at 10.0.0.77. `ping` and `traceroute` help find hosts."),
    (["traceroute 10.0.0.77"], "No host answers at 10.0.0.77. `ping` and `traceroute` help find hosts."),
    (["arp-reply --to 10.0.0.77 --claim 10.0.0.1"],
     "No host answers at 10.0.0.77. `ping` and `traceroute` help find hosts."),
    (["forward off"], "forward is not available in this level. You can use: help, ping, arp, traceroute, "
                      "arp-reply, wait, explain."),
    (["arpspoof"], "arpspoof is not available in this level. You can use: help, ping, arp, traceroute, "
                   "arp-reply, wait, explain."),
    (["arp-reply 10.0.0.5 10.0.0.1"], "arp-reply is written like this: arp-reply --to <ip> --claim <ip>"),
])
def test_a_wrong_try_says_what_is_wrong(lines, message):
    r = play(LEVEL, *lines)[-1]
    assert r["feedback"]["message"] == message
    assert not any(met(r))


def test_the_swapped_direction_captures_the_reply_but_not_the_goal():
    r = play(LEVEL, SWAPPED, "wait")[-1]
    assert r["feedback"]["message"] == "You captured the server's reply and passed it on."
    assert r["feedback"]["hint"] == "The victim's login went past you, straight to the server."
    assert met(r) == [False, False]


@pytest.mark.parametrize("before, went", [((), "delivered"), ((ATTACK,), "intercepted")])
def test_the_swapped_direction_says_only_what_it_did(before, went):
    # The victim's own traffic comes to you if its table was changed before, and not otherwise.
    # The message is the same, so it must not say which.
    rs = play(LEVEL, *before, SWAPPED, "wait")
    message = rs[-2]["feedback"]["message"]
    assert message == ("The gateway now sends replies meant for the victim to you. That command did not change "
                       "where the victim sends its own traffic. Whose traffic do you want to see?")
    assert "still" not in message and "straight" not in message
    assert rs[-2]["feedback"]["hint"] is None
    assert [c["host"] for c in rs[-2]["changes"]] == ["gateway"]
    assert went_by(rs[-1], "victim") == went and went_by(rs[-1], "server") == "intercepted"


def test_claiming_the_server_is_ignored_and_says_why():
    r = play(LEVEL, f"arp-reply --to {VICTIM_IP} --claim {SERVER_IP}")[-1]
    assert r["feedback"]["message"].startswith(f"The victim has no entry for {SERVER_IP}")
    assert "not on this network" in r["feedback"]["hint"]


def test_the_tour_does_not_put_the_server_on_your_network():
    # The map shows the server too, and the level says that it is not on this network.
    r = play(LEVEL, f"arp-reply --to {SERVER_IP} --claim {VICTIM_IP}")[-1]
    assert r["feedback"]["message"].startswith(f"{SERVER_IP} is not on your network.")
    assert "server" in [h["id"] for h in r["snapshot"]["topology"]["hosts"]]
    tour = TOUR.read_text(encoding="utf-8")
    assert "The machines and the cables between them." in tour
    assert "on this network" not in tour
