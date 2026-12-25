"""TCP Level 1 as plain data (A1, The Half-Open Door): fill the server's half-open queue.

A server keeps a record of every connection request it has answered and waits for the last
ACK. A client that never sends it fills the queue, and the next customer is refused.
"""

from __future__ import annotations

from functools import partial

from playground.engine.actions import Connect
from playground.engine.scenarios import build_network
from playground.levels.level import COURSE, GoalStep, Intro, Level, Summary

SERVER_IP, CUSTOMER_IP, ATTACKER_IP = "203.0.113.7", "203.0.113.30", "192.0.2.9"

NETWORK = {
    "attacker": {"ip": ATTACKER_IP, "mac": "aa:aa:aa:aa:aa:09", "on_lan": False},
    "customer": {"ip": CUSTOMER_IP, "mac": "aa:aa:aa:aa:aa:30", "on_lan": False},
    "server": {"ip": SERVER_IP, "mac": "aa:aa:aa:aa:aa:07", "on_lan": False,
               "tcp": {"ports": (80,), "queue_size": 8, "lifetime": 3}},
}

TCP_LEVEL_1 = Level(
    id="tcp-1",
    title="TCP Level 1: The Half-Open Door",
    tier=COURSE,
    source="Textbook p258",
    intro=Intro(
        text=f"The shop's web server ({SERVER_IP}) serves customers. Make it refuse the next customer. "
             "The connect command shows how a normal connection starts.",
        scene=("customer", "server", "attacker"),
    ),
    goal_text="Make the customer's connection fail.",
    goal_steps=(
        GoalStep(
            "Make the customer's connection fail",
            {"type": "connection_refused", "host": "customer", "reason": "queue"},
            hints=(
                "A server answers every connection request, and then it has to wait. What does it have to keep "
                "while it waits?",
                "`connect` shows the three packets of a normal handshake. What if you sent only the first one, "
                "many times?",
                "`send-syn --to <server-ip> --port 80 --count 12`, then `wait`",
            ),
        ),
    ),
    allowed=("help", "connect", "send-syn", "wait", "explain"),
    hidden_flags=frozenset({"--from"}),  # claiming another source is for the next level
    scenario=partial(build_network, NETWORK),
    scheduled=(Connect("customer", SERVER_IP, 80),),
    attacker="attacker",
    roles={"customer": "Customer", "server": "Server", "attacker": "You"},
    # Everyone meets on the internet: one shared cable, with yours joining it from below.
    layout={"customer": (156, 112), "server": (664, 112), "attacker": (410, 280)},
    junctions={"internet": (410, 87)},
    links=(
        ("customer-internet", "customer", "internet"),
        ("internet-server", "internet", "server"),
        ("internet-attacker", "internet", "attacker"),
    ),
    icons={"customer": "laptop", "server": "server", "attacker": "laptop"},
    known=frozenset({"customer", "server"}),
    show_tcp=frozenset({"server"}),
    tour_notes={  # this level has no worked example
        "keys": "Hint gives a nudge when you are stuck, a little more each time. Reset starts the level again.",
    },
    summary=Summary(
        attack="You sent more connection requests than the server has room for, and never finished them. "
               "The customer was refused.",
        practice="Servers limit half-open connections for this reason.",
        next="What if the server blocked any address that sends too many?",
    ),
    solution=(f"send-syn --to {SERVER_IP} --port 80 --count 12", "wait"),
)
