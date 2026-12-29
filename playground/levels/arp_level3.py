"""ARP Level 3 as plain data: the victim's entry is locked, so go round it."""

from __future__ import annotations

from playground.engine.actions import SendTraffic
from playground.engine.edits import LockEntry, UnlockEntry
from playground.engine.scenarios import GATEWAY_IP, GATEWAY_MAC, SERVER_IP, VICTIM_IP
from playground.levels.arp_office import COMMANDS_WITH_FORWARD, office_level
from playground.levels.level import PREVENT, Defence, GoalStep, Intro, Summary

DOWNLOAD = "GET /payroll.csv"
FILE = "200 OK payroll.csv: alice 4100, bob 3900"

ARP_LEVEL_3 = office_level(
    id="arp-3",
    title="ARP Level 3: Around the Lock",
    briefing="Static ARP entries. An administrator sets an address pair by hand, and the host then ignores "
             "any ARP reply that contradicts it. The victim now has one for the gateway.",
    intro=Intro(
        text="The office has locked the victim's entry for its gateway. Your Level 1 attack no longer works. "
             "The victim still downloads files from the server. Get hold of a server reply anyway.",
        scene=("victim", "gateway", "server", "attacker"),
    ),
    goal_text="Capture a server reply to the victim without changing the victim's table.",
    goal_steps=(
        GoalStep(
            "Capture a reply, the victim's table unchanged",
            {"type": "all_of", "goals": (
                {"type": "traffic_captured", "attacker": "attacker", "src": "server", "dest_ip": VICTIM_IP},
                {"type": "arp_entry_is", "host": "victim", "ip": GATEWAY_IP, "mac": GATEWAY_MAC},
            )},
            hints=(
                "Look at the type column of each host's table.",
                "Which host still has a dynamic entry for the victim?",
                "`arp-reply --to <gateway-ip> --claim <victim-ip>`",
            ),
        ),
    ),
    allowed=COMMANDS_WITH_FORWARD,
    static_entries=(("victim", GATEWAY_IP, GATEWAY_MAC),),
    defence=Defence(
        name="Static ARP entries",
        line="The victim's gateway entry is set by hand. ARP cannot change it.",
        label=PREVENT,
        status="Defended, the victim's gateway entry is locked",
        rejected="Rejected: the {host}'s entry for {ip} is static (locked), so it ignores your reply.",
        why="A static entry is set by hand. The host ignores any ARP reply that contradicts it.",
        on=(LockEntry("victim", "gateway"),),
        off=(UnlockEntry("victim", "gateway"),),
    ),
    scheduled=(SendTraffic("victim", SERVER_IP, DOWNLOAD, FILE),),
    traffic={"victim": "request", "server": "reply"},
    nothing_poisoned="You captured nothing: no traffic between the victim and the server has been sent your way "
                     "yet.",
    tour_notes={  # these levels have no worked example
        "keys": "Hint gives a nudge when you are stuck, a little more each time. Reset starts the level again.",
    },
    summary=Summary(
        attack="You poisoned the gateway's entry for the victim, the return path.",
        defence="Static entries (prevent).",
        weakness="Scope gap. The lock covers only the host it is set on.",
        cost="Entries must be set and kept current by hand on every host, and a static entry does not stop "
             "an attacker who spoofs a MAC address.",
        practice="`arp -s <ip> <mac>`",
        next="Setting entries on every host does not scale. Could software watch ARP traffic for you?",
    ),
    solution=(f"traceroute {SERVER_IP}", f"arp-reply --to {GATEWAY_IP} --claim {VICTIM_IP}", "wait"),
)
