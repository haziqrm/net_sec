"""ARP Level 2 as plain data: intercept both directions, then break the connection."""

from __future__ import annotations

from playground.engine.actions import SendTraffic
from playground.engine.scenarios import GATEWAY_IP, SERVER_IP, VICTIM_IP
from playground.levels.arp_office import COMMANDS_WITH_FORWARD, office_level
from playground.levels.level import GoalStep, Intro, Summary

ORDERS = "GET /orders session=7f3a"
ORDER_LIST = "200 OK order 1182: 40 laptops"

ARP_LEVEL_2 = office_level(
    id="arp-2",
    title="ARP Level 2: In the Middle",
    intro=Intro(
        text="In Level 1 you went after what the victim sends. The server's replies come back by another route. "
             "Intercept both directions, then decide what to do with the position you hold.",
        scene=("victim", "gateway", "server", "attacker"),
    ),
    goal_text="Capture a reply to the victim, then make the victim's connection fail.",
    goal_steps=(
        GoalStep(
            "Capture a server reply to the victim",
            {"type": "traffic_captured", "attacker": "attacker", "src": "server", "dest_ip": VICTIM_IP},
            hints=(
                "Normally the reply travels server, gateway, victim. Which machine decides where it goes next?",
                "The gateway has its own ARP table. Whose address does it need to look up?",
                "`arp-reply --to <gateway-ip> --claim <victim-ip>`",
            ),
        ),
        GoalStep(
            "Make the victim's connection fail",
            {"type": "connection_failed", "host": "victim"},
            hints=(
                "What if you didn't pass on what you intercept?",
                "`forward` controls whether intercepted traffic is passed on.",
                "`forward off`, then `wait`",
            ),
        ),
    ),
    allowed=COMMANDS_WITH_FORWARD,
    scheduled=(SendTraffic("victim", SERVER_IP, ORDERS, ORDER_LIST),),
    traffic={"victim": "request", "server": "reply"},
    tour_notes={  # these levels have no worked example
        "keys": "Hint gives a nudge when you are stuck, a little more each time. Reset starts the level again.",
    },
    summary=Summary(
        attack="Man in the middle: you put yourself on the path and decided what reached the victim.",
        extra=(("Passive (forwarding on)", "The victim notices nothing."),
               ("Active (forwarding off)", "Denial of service."),
               ("Both directions", "Poison the victim and the gateway to sit on the path in both directions.")),
        practice="`arpspoof -r` poisons both directions.",
        next="Can the victim protect itself?",
    ),
    solution=(
        f"traceroute {SERVER_IP}",
        f"arp-reply --to {VICTIM_IP} --claim {GATEWAY_IP}",
        f"arp-reply --to {GATEWAY_IP} --claim {VICTIM_IP}",
        "wait",
        "forward off",
        "wait",
    ),
)
