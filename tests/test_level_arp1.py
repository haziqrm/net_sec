"""Tests for the ARP Level 1 data."""

from playground.engine.goals import check_goal
from playground.engine.scenarios import ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC
from playground.levels.arp_level1 import ARP_LEVEL_1 as LEVEL


def test_new_session_uses_level_scenario_and_allowed_commands():
    s = LEVEL.new_session()
    assert set(s.network.hosts) == set(LEVEL.layout) == set(LEVEL.roles)
    assert s.attacker == "attacker"
    assert s.allowed == LEVEL.allowed
    assert s.scheduled == LEVEL.scheduled
    assert s.network.host("victim").static_entries == {}


def test_allowed_commands_are_all_registered():
    from playground.shell.registry import COMMANDS

    assert LEVEL.allowed <= set(COMMANDS)


def test_goal_not_met_at_start():
    net = LEVEL.new_session().network
    assert not any(check_goal(net, step.spec) for step in LEVEL.goal_steps)


def test_recorded_solution_meets_every_goal_step():
    s = LEVEL.new_session()
    for line in LEVEL.solution:
        s.execute(line)
    assert all(check_goal(s.network, step.spec) for step in LEVEL.goal_steps)


def test_defence_locks_gateway_entry_and_blocks_solution():
    s = LEVEL.new_session(defence=True)
    assert s.network.host("victim").static_entries == {GATEWAY_IP: GATEWAY_MAC}
    for line in LEVEL.solution:
        s.execute(line)
    assert s.network.host("victim").arp_table[GATEWAY_IP] != ATTACKER_MAC
    assert not check_goal(s.network, LEVEL.goal_steps[-1].spec)


def test_sessions_are_independent():
    a, b = LEVEL.new_session(), LEVEL.new_session()
    a.execute(LEVEL.solution[2])
    assert b.network.host("victim").arp_table[GATEWAY_IP] == GATEWAY_MAC
