"""TCP Level 3 as plain data (A3, Past the Cookies): the server keeps nothing while it waits.

SYN cookies protect the server's memory, but not its link. Yours carries less than the
server's, so the way past them is a network that answers one ping with many replies.
The cookies are always on here, which is a simplification: real servers use them when the
queue is full. Links count packets, not bytes.
"""

from __future__ import annotations

from playground.engine.edits import SetTcp
from playground.levels.level import PREVENT, Defence, GoalStep, Intro, Summary
from playground.levels.tcp_shop import SERVER_IP, shop_level

UPLINK, DOWNLINK = 3, 6  # packets a tick: what you can send, and what can reach the server
AMPLIFIER = {"network": "198.51.100.0/24", "broadcast": "198.51.100.255", "count": 8}

# What won Level 2. For the tests: here it is how the level opens.
OLD_FLOOD = (f"send-syn --to {SERVER_IP} --port 80 --from random --count 12", "wait")

TCP_LEVEL_3 = shop_level(
    cookies=True,
    uplink=UPLINK,
    downlink=DOWNLINK,
    amplifier=AMPLIFIER,
    id="tcp-3",
    title="TCP Level 3: Past the Cookies",
    source="Textbook pp256 to 259",
    allowed=("help", "connect", "send-syn", "send-ping", "wait", "explain"),
    briefing="SYN cookies. The server answers each SYN without storing anything. It hides what it needs in the reply, "
             "and rebuilds the connection from the final ACK.",
    intro=Intro(
        text="The server now survives your flood. Its memory is safe, but its link has a limit, and yours is "
             "smaller. Find a way to send it more than you can.",
        scene=("customer", "server", "attacker"),
    ),
    goal_text="Make the customer's connection fail.",
    goal_steps=(
        GoalStep(
            "Make the customer's connection fail",
            {"type": "connection_refused", "host": "customer", "reason": "link"},
            hints=(
                "The server no longer stores anything while it waits, so it cannot run out of room. What else has a "
                "limit?",
                f"Your link carries only {UPLINK} packets a tick. Some networks answer a ping sent to their broadcast "
                f"address, {AMPLIFIER['broadcast']}, with one reply from every host.",
                f"`send-ping --to {AMPLIFIER['broadcast']} --from <server-ip>`, then `wait`",
            ),
        ),
    ),
    defence=Defence(
        name="SYN cookies",
        line="The server keeps nothing for a half-open connection.",
        label=PREVENT,
        status="Defended, the server keeps no records",
        rejected="{host} answered without keeping a record.",
        why="The server hides what it needs in the number of its answer. Only a final ACK with that number opens a "
            "connection, so there is nothing to remember and no queue to fill.",
        on=(SetTcp("server", "cookies", True),),
        off=(SetTcp("server", "cookies", False),),
    ),
    summary=Summary(
        attack="A ping to a broadcast address with the server as the claimed source. Every host on that network "
               "answered the server, so one packet from you became eight.",
        defence="SYN cookies (prevent, for memory only).",
        weakness="Scope gap. Cookies protect the server's memory, not its bandwidth.",
        cost="Only eight maximum segment sizes can be encoded in a cookie, and TCP options are lost.",
        practice="Administrators configure hosts and routers to ignore broadcast echo requests and not to forward "
                 "broadcasts.",
        also="Some systems keep a separate half-open queue instead of cookies.",
        next="Flooding only stops a server. Could you make it do what you say?",
    ),
    solution=(f"send-ping --to {AMPLIFIER['broadcast']} --from {SERVER_IP} --count 1", "wait"),
)
