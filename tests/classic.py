"""A small level for the tests: one victim, one gateway, one-way traffic, a worked example.

It uses the older commands (ip, arp-scan, arpspoof, tcpdump), which are still in the shell
but in none of the levels you can play. ``LOCKED`` is the same level against a defence.
"""

from __future__ import annotations

from dataclasses import replace

from playground.engine.actions import SendTraffic
from playground.engine.scenarios import (
    ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, VICTIM_IP, simple_lan,
)
from playground.levels.level import PREVENT, Defence, GoalStep, Intro, Level, WalkStep
from playground.server.app import create_app
from tests.client import new_client

LOGIN_PAYLOAD = "POST /login user=alice"


CLASSIC = Level(
    id="arp-1",
    title="ARP Level 1: Man in the middle",
    briefing=(
        "You are the attacker on a small office network with a victim and its gateway.",
        "Every few moments the victim logs in to a service through the gateway.",
        "ARP lets a host announce which MAC address owns an IP address, and nobody checks the claim.",
        "Find your own IP and MAC, find the other hosts, then convince the victim that "
        "the gateway's IP is at your MAC.",
        "Use wait to let time pass, then tcpdump to see what you captured.",
        "Type help for the commands. Nothing here touches a real network.",
    ),
    goal_text="Capture the victim's login traffic.",
    intro=Intro(
        beats=(
            "You are the attacker on a small office network.",
            "Every few moments the victim logs in to a service through the gateway.",
            "Your goal: capture that login without the victim noticing.",
        ),
        scene=("victim", "gateway", "attacker"),
    ),
    tour_notes={
        "arp-card": "The victim's address book: which MAC it uses for each IP. "
                    "Your attack changes it.",
    },
    goal_steps=(
        GoalStep(
            "Poison the victim's ARP entry for the gateway",
            {"type": "arp_poisoned", "victim": "victim", "ip": GATEWAY_IP, "attacker": "attacker"},
            hints=(
                "Before you can lie convincingly, you need to know who is on the network and who you are.",
                "Two commands show your own address and the other hosts. Run both and note the "
                "victim's and gateway's IPs.",
                "Send the victim a forged ARP reply claiming the gateway's IP belongs to your MAC. "
                "arpspoof takes a target, a MAC and an IP to claim; `help arpspoof` shows its usage.",
            ),
        ),
        GoalStep(
            "Capture the victim's traffic",
            {"type": "traffic_captured", "attacker": "attacker", "src": "victim"},
            hints=(
                "The victim only sends when it has something to send. How can you let time pass?",
                "`wait` lets the victim log in. Then check what you captured.",
                "Run `wait`, then `tcpdump`.",
            ),
        ),
    ),
    allowed=frozenset(
        {"help", "ip", "arp-scan", "arpspoof", "wait", "tcpdump", "show-arp", "explain"}
    ),
    scenario=simple_lan,
    scheduled=(SendTraffic(sender="victim", dest_ip=GATEWAY_IP, payload=LOGIN_PAYLOAD),),
    attacker="attacker",
    roles={"victim": "victim", "gateway": "gateway", "attacker": "attacker (you)"},
    layout={"victim": (158, 130), "gateway": (619, 130), "attacker": (386, 297)},
    # One shared cable from the victim to the gateway; yours joins it at the junction.
    junctions={"junction": (386, 105)},
    links=(
        ("victim-junction", "victim", "junction"),
        ("junction-gateway", "junction", "gateway"),
        ("junction-attacker", "junction", "attacker"),
    ),
    traffic={"victim": "login"},
    icons={"victim": "laptop", "gateway": "router", "attacker": "hood"},
    known=frozenset({"victim", "gateway"}),
    show_tables=frozenset({"victim", "gateway"}),
    solution=(
        "ip addr",
        "arp-scan -l",
        f"arpspoof -t {VICTIM_IP} --mac {ATTACKER_MAC} {GATEWAY_IP}",
        "wait",
        "tcpdump",
    ),
    walkthrough=(
        WalkStep("ip addr", "First find out who you are on this network: your own IP and MAC.",
                 result="Now you know your own address.",
                 title="Find your own address", spot=("attacker",)),
        WalkStep("arp-scan -l",
                 "Now list who else is here. You need the victim's and the gateway's addresses.",
                 result="Now you know the gateway's and the victim's addresses.",
                 title="Find the other hosts", spot=("gateway", "victim")),
        WalkStep("wait", "Time passes and the victim logs in. The traffic goes to the gateway as "
                         "normal. Nothing is wrong yet.",
                 title="Watch normal traffic", packet_label="login: goes to the gateway",
                 spot=("victim", "gateway")),
        WalkStep(f"arpspoof -t {VICTIM_IP} --mac {ATTACKER_MAC} {GATEWAY_IP}",
                 "Tell the victim: 'the gateway's IP is at my MAC.' ARP has no way to check, so "
                 "the victim believes it and updates its table.",
                 title="Forge a reply to the victim",
                 notes=((f"-t {VICTIM_IP}", "target: the victim"),
                        (f"--mac {ATTACKER_MAC}", "my MAC"),
                        (GATEWAY_IP, "the IP I am pretending to be")),
                 packet_label=f"I am {GATEWAY_IP}, really ..:{ATTACKER_MAC[-2:]}",
                 spot=("victim", "arp:victim")),
        WalkStep("wait", "The victim logs in again, but its table now points the gateway's IP at "
                         "you, so the login comes to you.",
                 title="The login now comes to you", packet_label="login: goes to the attacker",
                 spot=("victim", "attacker")),
        WalkStep("tcpdump", "Check what you captured: the victim's login.",
                 title="Read what you captured", spot=("attacker", "counter")),
    ),
)

LOCKED = replace(
    CLASSIC,
    static_entries=(("victim", GATEWAY_IP, GATEWAY_MAC),),
    defence=Defence(
        name="Test lock", line="The victim's entry cannot be changed.", label=PREVENT,
        status="Defended, the entry is locked",
        rejected="The {host} refused the reply: its entry for {ip} is locked.",
        why="A locked entry is never replaced.",
    ),
)


def classic_client(level: Level = CLASSIC, **kwargs):
    """A browser session on an app whose ARP Level 1 is this level."""
    return new_client(create_app(level), **kwargs)
