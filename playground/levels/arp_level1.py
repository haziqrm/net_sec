"""ARP Level 1 as plain data, shaped like the YAML level files to come."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, FrozenSet, Mapping, Tuple

from playground.engine.actions import Action, SendTraffic, SetStaticEntry
from playground.engine.engine import run
from playground.engine.scenarios import (
    ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, VICTIM_IP, simple_lan,
)
from playground.engine.state import Network
from playground.shell.session import Session

LOGIN_PAYLOAD = "POST /login user=alice"


@dataclass(frozen=True)
class GoalStep:
    """One part of the goal: text for the student and a spec for ``check_goal``.

    ``hints`` are graded, most general first: a nudge, a pointer, then the shape of
    the command with no values filled in. They never contain the student's own
    addresses. Text between backticks is shown as code.
    """

    text: str
    spec: Mapping[str, Any]
    hints: Tuple[str, ...] = ()


@dataclass(frozen=True)
class WalkStep:
    """One step of the worked example.

    ``line`` is the shell line and ``title`` a short name for the step; ``caption``
    says why it matters and ``result`` (optional) what you know once it has run.
    ``notes`` explain parts of the typed command, as (part, meaning) pairs.
    ``packet_label`` replaces the label on the step's moving packets, and ``spot``
    names what the map outlines: host names, ``arp:victim`` (the victim's ARP card)
    or ``counter`` (your captured counter).
    """

    line: str
    caption: str
    result: str = ""
    title: str = ""
    notes: Tuple[Tuple[str, str], ...] = ()
    packet_label: str = ""
    spot: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Intro:
    """The scenario card shown before the level.

    ``beats`` are three short lines: who you are, what is happening, what the goal
    is. ``scene`` names the hosts the card draws, as icons only (no addresses).
    """

    beats: Tuple[str, str, str]
    scene: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Level:
    """Everything needed to play one level.

    ``goal_steps`` are checked in order; the level is done when the last one is met.
    ``solution`` is a recorded set of shell lines that wins the level, used as a
    fallback for the defended replay. ``defence`` is applied before the replay.
    ``layout`` places each host on the map; ``roles`` labels them.
    ``walkthrough`` is the worked example: the full solution, one captioned line at
    a time, run on its own undefended copy of the network.
    ``intro`` is the scenario card; ``tour_notes`` replace the text of interface-tour
    steps by step id, for things only this level has.
    """

    id: str
    title: str
    briefing: Tuple[str, ...]
    goal_text: str
    goal_steps: Tuple[GoalStep, ...]
    allowed: FrozenSet[str]
    scenario: Callable[[], Network]
    scheduled: Tuple[Action, ...]
    attacker: str
    roles: Mapping[str, str]
    layout: Mapping[str, Tuple[int, int]]
    solution: Tuple[str, ...]
    defence: Tuple[Action, ...]
    walkthrough: Tuple[WalkStep, ...] = ()
    intro: Intro = Intro(("", "", ""))
    tour_notes: Mapping[str, str] = field(default_factory=dict)

    def new_session(self, defence: bool = False) -> Session:
        """A fresh shell session for this level, optionally with the defence applied."""
        network = self.scenario()
        if defence:
            network, _ = run(network, self.defence)
        return Session(
            network, attacker=self.attacker, scheduled=self.scheduled, allowed=self.allowed
        )


ARP_LEVEL_1 = Level(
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
    layout={"victim": (160, 130), "gateway": (540, 130), "attacker": (350, 300)},
    solution=(
        "ip addr",
        "arp-scan -l",
        f"arpspoof -t {VICTIM_IP} --mac {ATTACKER_MAC} {GATEWAY_IP}",
        "wait",
        "tcpdump",
    ),
    defence=(SetStaticEntry(host="victim", ip=GATEWAY_IP, mac=GATEWAY_MAC),),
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
