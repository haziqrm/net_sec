"""Sentences of the ARP levels, in the states where what they used to say was false."""

from dataclasses import replace

import pytest

from playground.engine.scenarios import GATEWAY_IP, SERVER_IP, VICTIM_IP
from playground.levels.registry import playable
from playground.server.view import build_example, flow_states, run_line
from tests.course import play

LEVELS = playable()
FOOL_VICTIM = f"arp-reply --to {VICTIM_IP} --claim {GATEWAY_IP}"
FOOL_GATEWAY = f"arp-reply --to {GATEWAY_IP} --claim {VICTIM_IP}"
OFFICE = ["arp-1", "arp-2", "arp-3", "arp-4", "arp-5"]
RECEPTION_IP, ACCOUNTS_IP, INTRANET_IP = "10.0.0.11", "10.0.0.12", "10.0.0.13"
SCAN = "nmap -sn 10.0.0.0/24"
EMPTY = "Your ARP table is empty: nothing you have done has added an entry yet."


def last(level_id, *lines):
    return play(LEVELS[level_id], *lines)[-1]


def said(response):
    return response["feedback"]["message"], response["feedback"]["hint"]


def whys(response, kind):
    return [e["why"] for e in response["events"] if e["kind"] == kind]


# ----- the terminal ----------------------------------------------------------

@pytest.mark.parametrize("level_id, before", [
    *((i, [FOOL_GATEWAY]) for i in OFFICE), *((i, [FOOL_GATEWAY, "wait"]) for i in OFFICE), ("arp-6", [SCAN]),
])
def test_an_empty_arp_table_does_not_say_you_did_nothing(level_id, before):
    # You have sent a reply, or nmap has shown you every MAC.
    assert last(level_id, *before, "arp -a")["output"] == [EMPTY]


@pytest.mark.parametrize("level_id", [*OFFICE, "arp-6"])
def test_claiming_your_own_address_does_not_say_whose_to_claim(level_id):
    scan = [SCAN] if level_id == "arp-6" else []
    r = last(level_id, *scan, f"arp-reply --to {GATEWAY_IP} --claim 10.0.0.9")
    assert r["feedback"]["message"] == "10.0.0.9 is your own address. Claim another host's address instead."


# ----- Level 2's card, hints and summary -------------------------------------

def test_level_2_can_be_won_in_one_direction_and_its_summary_fits():
    r = last("arp-2", FOOL_GATEWAY, "wait", "forward off", "wait")
    assert r["snapshot"]["goal"]["met"] is True
    assert {c["host"] for c in play(LEVELS["arp-2"], FOOL_GATEWAY)[0]["changes"]} == {"gateway"}
    summary = LEVELS["arp-2"].summary
    assert summary.attack == "Man in the middle: you put yourself on the path and decided what reached the victim."
    assert summary.extra == (
        ("Passive (forwarding on)", "The victim notices nothing."),
        ("Active (forwarding off)", "Denial of service."),
        ("Both directions", "Poison the victim and the gateway to sit on the path in both directions."))


def test_level_2_starts_with_nothing_redirected_and_its_card_fits():
    level = LEVELS["arp-2"]
    assert all(f["state"] == "normal" for f in flow_states(level.new_session().network, level))
    assert level.intro.text.startswith(
        "In Level 1 you went after what the victim sends. The server's replies come back by another route. ")


def test_level_2s_hints_fit_when_you_already_drop_the_traffic():
    replies, breaking = LEVELS["arp-2"].goal_steps
    # Step 2 is open while forwarding is off, and step 1 while no reply is sent at all.
    r = last("arp-2", FOOL_GATEWAY, "wait", "forward off")
    assert [s["met"] for s in r["snapshot"]["goal"]["steps"]] == [True, False] and not r["snapshot"]["forwarding"]
    assert breaking.hints[0] == "What if you didn't pass on what you intercept?"
    r = last("arp-2", FOOL_VICTIM, "forward off", "wait")
    assert not r["snapshot"]["goal"]["steps"][0]["met"] and "server" not in [e["src"] for e in r["events"]]
    assert replies.hints[0].startswith("Normally the reply travels server, gateway, victim. ")


# ----- the coach card --------------------------------------------------------

@pytest.mark.parametrize("level_id", ["arp-2", "arp-5"])
def test_fooling_the_gateway_does_not_promise_a_reply(level_id):
    rs = play(LEVELS[level_id], FOOL_VICTIM, "forward off", FOOL_GATEWAY, "wait")
    assert said(rs[2]) == ("The gateway now believes the victim is at your MAC.",
                           "Replies meant for the victim will now come to you. `wait` lets the victim send something.")
    assert [e["src"] for e in rs[3]["events"]] == ["victim", "victim"]  # it sends, and gets no answer


def test_fooling_the_gateway_in_level_3_says_the_same():
    assert last("arp-3", FOOL_GATEWAY)["feedback"]["hint"] == (
        "Replies meant for the victim will now come to you. `wait` lets the victim send something.")


def test_fooling_the_gateway_in_level_6_does_not_say_whose_turn_it_is():
    r, after = play(LEVELS["arp-6"], SCAN, f"arp-reply --to {GATEWAY_IP} --claim {ACCOUNTS_IP}", "wait")[1:]
    assert r["feedback"]["hint"] == (
        "Replies meant for Accounts will now come to you. Each `wait` is the next workstation's turn.")
    assert after["events"][0]["src"] == "reception"


def test_nobody_noticed_anything_is_about_this_time():
    rs = play(LEVELS["arp-2"], FOOL_VICTIM, FOOL_GATEWAY, "forward off", "wait", "forward on", "wait")
    assert rs[3]["feedback"]["hint"] == "The victim's connection timed out."
    assert rs[5]["feedback"]["hint"] == "Nobody noticed anything this time."


def test_a_traceroute_is_about_your_own_traffic():
    # The victim's traffic to the server goes through you.
    r = last("arp-1", FOOL_VICTIM, f"traceroute {SERVER_IP}")
    assert r["feedback"]["message"] == f"Your traffic to {SERVER_IP} goes through {GATEWAY_IP} first."


@pytest.mark.parametrize("level_id", LEVELS)
def test_explain_with_nothing_to_explain_says_so(level_id):
    r = last(level_id, "explain")
    assert r["output"] == ["nothing to explain yet"]
    assert r["feedback"]["message"] == "Teaching view: there is no event to explain yet."


def test_explain_with_something_to_explain_is_as_before():
    assert last("arp-1", FOOL_VICTIM, "explain")["feedback"]["message"] == (
        "Teaching view: the checks behind the last event.")


@pytest.mark.parametrize("before, answered", [
    ([], False), ([FOOL_VICTIM], False), ([f"ping {GATEWAY_IP}"], False),
    # The victim or the server answers you, so something of theirs was sent your way.
    ([f"ping {VICTIM_IP}"], True), ([f"ping {SERVER_IP}"], True), ([f"traceroute {SERVER_IP}"], True),
])
def test_level_3s_nothing_captured_is_about_their_traffic_to_each_other(before, answered):
    r = last("arp-3", *before, "wait")
    assert r["feedback"]["message"] == (
        "You captured nothing: no traffic between the victim and the server has been sent your way yet.")
    ends = {VICTIM_IP, SERVER_IP}
    frames = r["snapshot"]["frames"]
    assert any(f["src"] in ends for f in frames) is answered
    assert not any({f["src"], f["dst"]} == ends for f in frames)


def test_level_3_says_what_you_captured_as_soon_as_the_gateway_is_fooled():
    fooled, waited = play(LEVELS["arp-3"], FOOL_GATEWAY, "wait")
    assert "captured nothing" not in str(fooled["feedback"])  # nothing has used it yet
    assert waited["feedback"]["message"] == "You captured the server's reply and passed it on. Goal complete!"


def test_only_level_3_leaves_out_the_advice_to_redirect_it():
    for level_id in ("arp-1", "arp-2"):
        assert last(level_id, "wait")["feedback"]["message"] == (
            "The victim's traffic went to the real gateway. You captured nothing. Redirect it first.")


@pytest.mark.parametrize("fool, hint", [
    (FOOL_GATEWAY, "The victim's login went past you, to the server."),
    (FOOL_VICTIM, "The server's reply went past you, to the victim."),
])
def test_traffic_through_the_gateway_does_not_go_straight(fool, hint):
    assert last("arp-1", fool, "wait")["feedback"]["hint"] == hint


def test_the_level_1_example_does_not_say_straight():
    caption = build_example(LEVELS["arp-1"])["frames"][-1]["caption"]
    assert caption.endswith("The server's reply still reaches the victim without passing you.")


# ----- the event log ---------------------------------------------------------

def test_a_repeated_reply_is_believed_but_updates_nothing():
    r = last("arp-1", FOOL_VICTIM, FOOL_VICTIM)
    assert r["changes"] == []
    assert whys(r, "accepted") == ["ARP has no authentication, so the host believed the reply."]


VICTIMS = "The victim is the sender, and its ARP table decided where it went."
GATEWAYS = "The gateway's ARP table decided where it went."


@pytest.mark.parametrize("before", [[], [FOOL_VICTIM], [FOOL_GATEWAY], [FOOL_VICTIM, FOOL_GATEWAY]])
def test_the_event_log_names_whose_table_decided(before):
    r = last("arp-2", *before, "wait")
    there, back = [e for e in r["events"] if e["kind"] in ("delivered", "intercepted")]
    assert (there["src"], there["why"]) == ("victim", VICTIMS)
    assert (back["src"], back["why"]) == ("server", GATEWAYS)
    # The checks of the same event ask that machine's table.
    assert any(s["check"].startswith("victim has an ARP entry") for s in there["trace"])
    assert any(s["check"].startswith("gateway has an ARP entry") for s in back["trace"])


@pytest.mark.parametrize("turn, name", [(0, "Reception"), (1, "The Intranet"), (2, "Accounts")])
def test_the_event_log_names_the_workstation_in_level_6(turn, name):
    r = play(LEVELS["arp-6"], *["wait"] * 3)[turn]
    assert whys(r, "delivered") == [f"{name} is the sender, and its ARP table decided where it went.", GATEWAYS]


@pytest.mark.parametrize("ip, machines", [(VICTIM_IP, 1), (SERVER_IP, 2)])
def test_both_traceroute_lines_are_true_of_every_hop(ip, machines):
    r = last("arp-1", f"traceroute {ip}")
    # An earlier hop is on the way, and the last one is the address itself.
    assert [e["ip"] for e in r["events"] if e["kind"] == "hop_reply"] == ([VICTIM_IP] if machines == 1 else [GATEWAY_IP, SERVER_IP])
    assert whys(r, "hop") == ["A probe lives for a set number of hops. The machine where it runs out, or the address "
                              "itself if it gets that far, answers."] * machines
    assert whys(r, "hop_reply") == ["That machine is on the way to the address, or is the address itself."] * machines


# ----- the status line and the map: what was done with the captured traffic ---

def shown(response):
    snap = response["snapshot"]
    mine = next(l for l in snap["links"] if l["id"] in ("junction-attacker", "attacker-tap"))
    return snap["status"]["text"].removeprefix("Goal reached, ").lower(), mine["label"]


FLOWS = {
    "arp-2": [([FOOL_VICTIM], "victim's traffic", "victim's traffic"),
              ([FOOL_GATEWAY], "server's traffic", "server's traffic"),
              ([FOOL_VICTIM, FOOL_GATEWAY], "both directions", "victim's traffic")],
    "arp-3": [([FOOL_GATEWAY], "server's traffic", "server's traffic")],
}


@pytest.mark.parametrize("level_id, fool, passed, kept", [(i, *row) for i, rows in FLOWS.items() for row in rows])
def test_the_status_follows_what_was_done_with_the_traffic(level_id, fool, passed, kept):
    """``passed`` and ``kept`` are whose traffic is captured with forwarding on and off: a
    request that you keep gets no reply."""
    on, off = (f"{passed} captured, passed on", "intercepted"), (f"{kept} captured, not forwarded", "not forwarded")
    rs = play(LEVELS[level_id], *fool, "wait", "forward off", "explain", "wait", "forward on", "explain", "wait")
    assert [shown(r) for r in rs[len(fool):]] == [on, on, on, off, off, off, on]
    # And the other way round: off first.
    rs = play(LEVELS[level_id], *fool, "forward off", "wait", "forward on", "wait", "forward off", "wait")
    assert [shown(r) for r in rs[len(fool) + 1:]] == [off, off, on, on, off]


def test_the_cables_agree_with_the_status():
    kept = {"junction-gateway": "bypassed", "gateway-server": "bypassed"}
    passed = {"junction-gateway": "normal", "gateway-server": "normal"}
    rs = play(LEVELS["arp-2"], FOOL_VICTIM, "wait", "forward off", "wait", "forward on", "wait")
    seen = [{l["id"]: l["state"] for l in r["snapshot"]["links"] if l["id"] in kept} for r in rs[1:]]
    assert seen == [passed, passed, kept, kept, passed]


def test_before_anything_is_captured_the_status_is_as_before():
    r = last("arp-2", FOOL_VICTIM, "forward off")
    assert shown(r) == ("victim poisoned, its server traffic now comes to you", "poisoned")


def test_different_fates_are_only_called_captured():
    fool = [f"arp-reply --to {ip} --claim {GATEWAY_IP}" for ip in (INTRANET_IP, ACCOUNTS_IP)]
    rs = play(LEVELS["arp-6"], SCAN, *fool, "wait", "wait", "forward off", "wait", "wait", "wait")[1:]
    assert shown(rs[3]) == shown(rs[4]) == ("intranet's traffic captured, passed on", "intercepted")
    assert shown(rs[5]) == ("traffic of 2 hosts captured", "intercepted")
    assert shown(rs[7]) == ("traffic of 2 hosts captured, not forwarded", "not forwarded")


def test_without_a_recorded_fate_the_status_only_says_captured():
    level = LEVELS["arp-2"]
    session = level.new_session()
    for line in (FOOL_VICTIM, "wait"):
        session, _ = run_line(level, session, line)
    net = session.network
    bare = replace(session, network=replace(net, frames=tuple(replace(f, fate="") for f in net.frames)))
    assert shown(run_line(level, bare, "help")[1]) == ("victim's traffic captured", "intercepted")
