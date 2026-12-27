"""ARP Levels 1 to 6 and TCP Levels 1 to 3 must keep answering exactly as they do now, whatever is added beside them.

Every sequence of three commands from a fixed list, the recorded solutions, the hints and the
worked example are played, and the responses are compared, byte for byte, with the digests in
``pinned_responses.json``. The level list (``/api/levels``) is left out: it grows with each module.

A failure means that something a player of these levels gets has changed. If that is on
purpose, write the digests again and commit them together with the change:

    python -m tests.test_pinned_responses
"""

import hashlib
import json
from pathlib import Path

import pytest

from playground.levels.arp_level6 import QUIET_SOLUTION
from playground.levels.registry import playable
from playground.levels.tcp_level2 import CUSTOMER_SOLUTION
from playground.levels.tcp_level3 import OLD_FLOOD
from playground.server.app import create_app
from playground.server.view import run_line
from tests.client import new_client

PINS = Path(__file__).with_name("pinned_responses.json")

OFFICE = (
    "arp-reply --to 10.0.0.5 --claim 10.0.0.1",
    "arp-reply --to 10.0.0.1 --claim 10.0.0.5",
    "arp-reply --to 10.0.0.5 --claim 203.0.113.7",
    "wait",
    "forward off",
    "explain",
    "traceroute 203.0.113.7",
    "ping 10.0.0.1",
)
WHOLE_OFFICE = (
    "nmap -sn 10.0.0.0/24",
    "arp-reply --to 10.0.0.13 --claim 10.0.0.1",
    "arp-reply --to 10.0.0.1 --claim 10.0.0.11",
    "arp-reply --to 10.0.0.12 --claim 10.0.0.1",
    "arp-reply --to 10.0.0.11 --claim 10.0.0.1",
    "wait",
    "forward off",
    "explain",
)
SHOP = (
    "send-syn --to 203.0.113.7 --port 80 --count 12",
    "send-syn --to 203.0.113.7 --port 80 --count 3",
    "send-syn --to 203.0.113.7 --port 443 --count 12",
    "send-syn --to 203.0.113.30 --port 80",
    "connect --to 203.0.113.7 --port 80",
    "connect --to 203.0.113.7 --port 443",
    "wait",
    "explain",
)
BLOCKLIST_SHOP = (
    "send-syn --to 203.0.113.7 --port 80 --from random --count 12",
    "send-syn --to 203.0.113.7 --port 80 --from 203.0.113.30 --count 5",
    "send-syn --to 203.0.113.7 --port 80 --count 12",
    "send-syn --to 203.0.113.7 --port 80 --count 3",
    "send-syn --to 203.0.113.7 --port 443 --from random --count 12",
    "connect --to 203.0.113.7 --port 80",
    "wait",
    "explain",
)
AMPLIFIER_SHOP = (
    "send-ping --to 198.51.100.255 --from 203.0.113.7",
    "send-ping --to 198.51.100.255",
    "send-ping --to 198.51.100.3 --from 203.0.113.7 --count 3",
    "send-ping --to 198.51.100.255 --from random --count 2",
    "send-syn --to 203.0.113.7 --port 80 --from random --count 12",
    "connect --to 203.0.113.7 --port 80",
    "wait",
    "explain",
)
MOVES = {"tcp-1": SHOP, "tcp-2": BLOCKLIST_SHOP, "tcp-3": AMPLIFIER_SHOP, **{f"arp-{n}": OFFICE for n in range(1, 6)}, "arp-6": WHOLE_OFFICE}

# Said once each: help, mistakes, and commands that only other levels have or may get.
SINGLE = (
    "", "help", "help wait", "help nmap", "help connect", "exit", "arp -a", "arp", "forward on", "wait 3", "nope",
    'ping "10.0.0.1', "ping 10.0.0.77", "ping 203.0.113.7", "arp-reply --to 10.0.0.1", "arpspoof", "tcpdump",
    "nmap -sn 10.0.0.0/24", "nmap -sn 192.168.0.0/24", "connect --to 203.0.113.7 --port 80",
    "send-syn --to 203.0.113.7 --port 80 --count 12", "send-ack", "send-data", "send-ping",
)

# And on a level with TCP commands, how they are written.
SINGLE_TCP = (
    "help send-syn", "send-syn", "send-syn --to 203.0.113.7", "send-syn --to 203.0.113.7 --port 80 --from random",
    "send-syn --to 203.0.113.7 --port 80 --from 203.0.113.30 --count 5", "send-syn --to 192.0.2.9 --port 80",
    "send-syn --to 203.0.113.99 --port 80", "connect --to 203.0.113.99 --port 80", "connect --to 203.0.113.7 --port 0",
)


def digest(responses):
    # Key order counts too, so the keys are not sorted.
    text = "\n".join(json.dumps(r, ensure_ascii=False) for r in responses)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def played(level, session, moves, depth):
    """The responses to every sequence of ``depth`` moves; a shared beginning is played once."""
    if depth:
        for line in moves:
            after, response = run_line(level, session, line)
            yield response
            yield from played(level, after, moves, depth - 1)


def over_the_api(level_id, lines):
    """The level from its start through these lines, as the page gets it."""
    client = new_client(create_app(profile="full"))
    yield client.post("/api/reset", json={"level": level_id}).json()
    for line in lines:
        yield client.post("/api/command", json={"line": line}).json()
    yield client.get("/api/state").json()
    for step in range(1, 5):
        for _ in range(4):  # one more of each than there are
            yield client.post("/api/hint", json={"step": step}).json()
    yield client.post("/api/example").json()


def digests(level_id):
    """What to compare: one digest for each part, so that a failure says where to look."""
    level = playable()[level_id]
    out = {"solution": digest(over_the_api(level_id, level.solution))}
    if level_id == "arp-6":
        out["quiet solution"] = digest(over_the_api(level_id, QUIET_SOLUTION))
    if level_id == "tcp-2":
        out["customer solution"] = digest(over_the_api(level_id, CUSTOMER_SOLUTION))
    if level_id == "tcp-3":
        out["old flood"] = digest(over_the_api(level_id, OLD_FLOOD))
    for line in (*SINGLE, *(SINGLE_TCP if level_id.startswith("tcp-") else ())):
        out[f"only: {line}"] = digest([run_line(level, level.new_session(), line)[1]])
    for line in MOVES[level_id]:
        after, response = run_line(level, level.new_session(), line)
        out[f"first: {line}"] = digest([response, *played(level, after, MOVES[level_id], 2)])
    return out


@pytest.mark.parametrize("level_id", MOVES)
def test_the_level_answers_as_it_always_did(level_id):
    pinned = json.loads(PINS.read_text(encoding="utf-8"))[level_id]
    now = digests(level_id)
    assert now.keys() == pinned.keys()
    changed = [part for part in now if now[part] != pinned[part]]
    assert not changed, f"{level_id} answers differently: {changed}"


if __name__ == "__main__":
    PINS.write_text(json.dumps({level_id: digests(level_id) for level_id in MOVES}, indent=1) + "\n",
                    encoding="utf-8", newline="\n")
    print(f"wrote {PINS}")
