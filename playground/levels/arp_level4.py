"""ARP Level 4 as plain data: a monitor watches ARP and reports, but the attack still works.

Type: Break the defence. Source: Textbook 2.3 names arpwatch as ARP-inspecting software;
behaviour from its manual page.

This is a lesson level, not a puzzle: the attack that worked in Level 1 still works here, on
purpose. The monitor detects and does not prevent, so do not "fix" it into blocking. What is
simplified about it is listed in playground/engine/monitor.py.
"""

from __future__ import annotations

from playground.engine.actions import SendTraffic
from playground.engine.edits import SetMonitor
from playground.engine.scenarios import (
    ATTACKER_IP, ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, SERVER_IP, VICTIM_IP, VICTIM_MAC,
)
from playground.levels.arp_level1 import ARP_LEVEL_1
from playground.levels.arp_office import COMMANDS_WITH_FORWARD, office_level
from playground.levels.level import DETECT, Defence, GoalStep, Intro, Summary

REPORT = "GET /reports/october session=2b7e"
REPORT_FILE = "200 OK october.pdf: 14 pages"

ARP_LEVEL_4 = office_level(
    id="arp-4",
    title="ARP Level 4: Stored Records",
    briefing="Address monitoring. A monitor listens to all ARP traffic on the network and keeps a record of "
             "which MAC address belongs to each IP. If a pairing changes, it raises an alarm for the "
             "administrator.",
    intro=Intro(
        text="The office now runs an address monitor. The victim (10.0.0.5) still sends traffic to the server "
             "(203.0.113.7) every few moments. Capture it. The monitor is watching.",
        scene=("victim", "gateway", "server", "attacker"),
    ),
    goal_text="Capture the victim's traffic while the monitor is watching.",
    goal_steps=(
        GoalStep(
            "Capture the victim's traffic",
            {"type": "traffic_captured", "attacker": "attacker", "src": "victim"},
            hints=(
                "You already know how to get in the middle. Does the monitor change that?",
                "The victim sends its traffic to the gateway. Whose ARP table do you change?",
                "`arp-reply --to <victim-ip> --claim <router-ip>`, then `wait`",
            ),
        ),
    ),
    allowed=COMMANDS_WITH_FORWARD,
    monitor_records=((GATEWAY_IP, GATEWAY_MAC), (VICTIM_IP, VICTIM_MAC), (ATTACKER_IP, ATTACKER_MAC)),
    defence=Defence(
        name="Address monitor",
        line="Watches ARP traffic and raises an alarm when a recorded pairing changes.",
        label=DETECT,
        status="Monitored, victim talking to server",
        alarmed="Alarm",
        why="The monitor compares every ARP reply with its records. This one names a different MAC.",
        on=(SetMonitor(True),),
        off=(SetMonitor(False),),
    ),
    scheduled=(SendTraffic("victim", SERVER_IP, REPORT, REPORT_FILE),),
    traffic={"victim": "request", "server": "reply"},
    wrong_replies=ARP_LEVEL_1.wrong_replies,
    tour_notes={  # these levels have no worked example
        "keys": "Hint gives a nudge when you are stuck, a little more each time. Reset starts the level again.",
    },
    summary=Summary(
        attack="You poisoned the victim's gateway entry and captured its traffic while the monitor was watching.",
        defence="Address monitor (detect).",
        weakness="Cost or adoption gap. It reports changes but does not stop them. The alarm helps only if "
                 "someone reads it and acts before the traffic is taken.",
        cost="Needs a person or a process watching and responding. Busy networks produce many legitimate "
             "changes, which have to be filtered by hand.",
        practice="arpwatch keeps a database of address pairings and reports changes by syslog and email. It "
                 "does not block anything.",
        next="Detection tells you after the fact. Could the traffic itself be made useless to an attacker?",
    ),
    solution=(f"traceroute {SERVER_IP}", f"arp-reply --to {VICTIM_IP} --claim {GATEWAY_IP}", "wait"),
)
