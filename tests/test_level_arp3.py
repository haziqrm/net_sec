"""ARP Level 3, "Around the Lock", played through the server's view of it."""

from playground.engine.scenarios import ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, VICTIM_IP
from playground.levels.arp_level1 import ATTACK as LEVEL_1_ATTACK
from playground.levels.arp_level3 import ARP_LEVEL_3 as LEVEL, FILE
from tests.course import met, play, table_row, victim_row


def test_the_recorded_solution_captures_the_reply_and_leaves_the_victims_table_alone():
    rs = play(LEVEL, *LEVEL.solution)
    assert [met(r) for r in rs] == [[False], [False], [True]]
    assert victim_row(rs[-1])["mac"] == GATEWAY_MAC and victim_row(rs[-1])["locked"] is True
    assert table_row(rs[-1], "gateway")["mac"] == ATTACKER_MAC
    assert rs[-1]["snapshot"]["frames"][-1]["payload"] == FILE


def test_only_the_victims_entry_is_locked():
    r = play(LEVEL, *LEVEL.solution[:1])[-1]
    assert (victim_row(r)["locked"], table_row(r, "gateway")["locked"]) == (True, False)


def test_the_level_1_attack_is_rejected_and_says_why():
    rs = play(LEVEL, LEVEL_1_ATTACK, "wait")
    r = rs[0]
    assert r["feedback"]["message"] == (
        "Rejected: the victim's entry for 10.0.0.1 is static (locked), so it ignores your reply.")
    rejected = r["events"][-1]
    assert rejected["kind"] == "rejected"
    assert {"check": "entry is static (locked)", "result": True} in rejected["trace"]
    assert r["changes"] == [] and [a["outcome"] for a in r["animations"]] == ["rejected"]
    # And the traffic still goes past you.
    assert rs[1]["feedback"]["message"] == (
        "You captured nothing: no traffic between the victim and the server has been sent your way yet.")
    assert met(rs[1]) == [False]


def test_the_briefing_is_the_agreed_text():
    assert LEVEL.briefing == (
        "Static ARP entries. An administrator sets an address pair by hand, and the host then ignores any ARP "
        "reply that contradicts it. The victim now has one for the gateway.")


def test_the_defence_does_not_give_the_gateways_address_away():
    level = play(LEVEL, "help")[0]["snapshot"]["level"]
    assert level["defence"]["label"] == "prevent" and level["defence"]["name"] == "Static ARP entries"
    assert GATEWAY_IP not in str(level) and VICTIM_IP not in str(level["defence"])
