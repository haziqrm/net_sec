"""TCP Level 1 as plain data (A1, The Half-Open Door): fill the server's half-open queue.

A server keeps a record of every connection request it has answered and waits for the last
ACK. A client that never sends it fills the queue, and the next customer is refused.
"""

from __future__ import annotations

from playground.levels.level import GoalStep, Intro, Summary
from playground.levels.tcp_shop import SERVER_IP, shop_level

TCP_LEVEL_1 = shop_level(
    id="tcp-1",
    title="TCP Level 1: The Half-Open Door",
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
    hidden_flags=frozenset({"--from"}),  # claiming another source is for the next level
    summary=Summary(
        attack="You sent more connection requests than the server has room for, and never finished them. "
               "The customer was refused.",
        practice="Servers limit half-open connections for this reason.",
        next="What if the server blocked any address that sends too many?",
    ),
    solution=(f"send-syn --to {SERVER_IP} --port 80 --count 12", "wait"),
)
