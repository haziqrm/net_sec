"""ARP Level 5 as plain data: the traffic is encrypted, so cut it if you cannot read it.

The plain text of the traffic is only here: the engine scrambles it before it goes anywhere.
"""

from __future__ import annotations

from playground.engine.actions import SendTraffic
from playground.engine.edits import SetEncryption
from playground.engine.scenarios import GATEWAY_IP, SERVER_IP, VICTIM_IP
from playground.levels.arp_office import COMMANDS_WITH_FORWARD, office_level
from playground.levels.level import PROTECT, Defence, GoalStep, Intro, Summary

SECRET_REQUEST = "GET /payroll session=91c2"
SECRET_REPLY = "200 OK payroll.csv: dana 5200, eli 4700"

ARP_LEVEL_5 = office_level(
    id="arp-5",
    title="ARP Level 5: Can't Read It",
    briefing="Encryption. The victim and the server now scramble their traffic with a key only they hold. "
             "Anyone in between sees data they cannot read.",
    intro=Intro(
        text="The office has moved to encrypted web traffic. Everything the victim sends to the server is now "
             "scrambled. You can still get in the middle. See what that gets you.",
        scene=("victim", "gateway", "server", "attacker"),
    ),
    goal_text="Capture the victim's traffic, then make its connection fail.",
    goal_steps=(
        GoalStep(
            "Capture the victim's traffic",
            {"type": "traffic_captured", "attacker": "attacker", "src": "victim", "dest_ip": SERVER_IP},
            hints=(
                "You know how to get in the middle. Start there.",
                "The victim sends its traffic to the gateway. Whose ARP table do you change?",
                "`arp-reply --to <victim-ip> --claim <router-ip>`, then `wait`",
            ),
        ),
        GoalStep(
            "Make the victim's connection fail",
            {"type": "connection_failed", "host": "victim"},
            hints=(
                "You cannot read it. What else can someone in the middle do?",
                "`forward` controls whether intercepted traffic is passed on.",
                "`forward off`, then `wait`",
            ),
        ),
    ),
    allowed=COMMANDS_WITH_FORWARD,
    defence=Defence(
        name="Encryption (HTTPS)",
        line="Traffic between the victim and the server is encrypted.",
        label=PROTECT,
        status="Protected, traffic between the victim and the server is encrypted",
        why="Encrypted traffic looks like random data to anyone without the key.",
        on=(SetEncryption("victim", True),),
        off=(SetEncryption("victim", False),),
    ),
    scheduled=(SendTraffic("victim", SERVER_IP, SECRET_REQUEST, SECRET_REPLY, encrypted=True, secret=True),),
    traffic={"victim": "request", "server": "reply"},
    tour_notes={  # these levels have no worked example
        "keys": "Hint gives a nudge when you are stuck, a little more each time. Reset starts the level again.",
    },
    summary=Summary(
        attack="You intercepted the victim's traffic and could not read it, but you still cut the connection.",
        defence="Encryption (protect).",
        weakness="Scope gap. Encryption protects what the attacker can read, not whether the attacker can "
                 "interrupt.",
        cost="Both ends must support it. It hides the content, not the fact that traffic is flowing.",
        practice="HTTPS (TLS) protects web traffic this way.",
        next="Every defence so far left something open. Real networks layer them, because each covers a gap "
             "the others leave.",
    ),
    solution=(
        f"traceroute {SERVER_IP}",
        f"arp-reply --to {VICTIM_IP} --claim {GATEWAY_IP}",
        "wait",
        "forward off",
        "wait",
    ),
)
