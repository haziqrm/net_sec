"""Sequence numbers and SYN cookies in Instructor Mode: only in the frames the player's own card saw."""

import pytest

from playground.engine.protocols.tcp import CLIENT_SEQ, cookie
from playground.levels.registry import playable
from tests.lecturer import Lecturer
from tests.test_view_tcp import whole_numbers

LEVELS = {i: level for i, level in playable().items() if i.startswith("tcp-")}
SERVER = "203.0.113.7"
CONNECT, SYNS = f"connect --to {SERVER} --port 80", f"send-syn --to {SERVER} --port 80 --count 2"


def numbers(frames):
    return {n for f in frames if f.segment for n in (f.segment.seq, f.segment.ack) if n and n > 1}


def check(response, network):
    """``response`` tells of ``network`` only what the player's card saw. Returns the numbers seen, and the others."""
    stack = network.host("server").tcp
    cookies = {cookie(network, h.ip, port) + more for h in network.hosts.values() for port in stack.ports for more in (0, 1)}
    mine = numbers(f for f in network.frames if "attacker" in f.seen_by)
    others = (numbers(network.frames) | cookies | {stack.next_isn, stack.isn_step}) - mine
    shown = whole_numbers(response["snapshot"].pop("frames")) if "snapshot" in response else set()
    assert not shown & others
    assert not whole_numbers(response) & (mine | others | {CLIENT_SEQ})
    return shown & mine, others


@pytest.mark.parametrize("level_id", LEVELS)
def test_a_number_is_only_in_the_frames_you_saw(level_id):
    t, level = Lecturer(), LEVELS[level_id]
    game = lambda: t.game.session.network  # noqa: E731
    check(t.open(level_id), game())
    seen, others = set(), set()

    def look(response, network=None):
        mine, rest = check(response, network or game())
        seen.update(mine)
        others.update(rest)

    for on in (True, False, True) if level.defences else (None,):
        if on is not None:
            look(t.post("/defence", on=on))
        for line in (CONNECT, "explain", SYNS, "wait", "explain", "nonsense", *level.solution, "explain", "wait", "explain"):
            look(t.run(line))
        look(t.get("/guide"))
        look(t.get("/state"))
        look(t.get("/state", reveal=True))
        for step in range(len(level.solution) + 1):
            copy = t.game.fresh()  # the replay's own network, and its own card
            for line in level.solution[:step]:
                copy, _ = copy.step(line)
            look(t.get("/replay", step=step), copy.network)
        look(t.post("/undo"))
        for _ in level.solution:
            look(t.post("/replay/next", anyway=True))
            look(t.run("explain"))
    look(t.post("/reset"))
    assert seen and len(others) > 5  # so there was something to find
