"""ARP Level 1 as plain data: answer for the gateway and read the victim's traffic."""

from __future__ import annotations

from playground.engine.actions import SendTraffic
from playground.engine.scenarios import ATTACKER_MAC, GATEWAY_IP, SERVER_IP, VICTIM_IP
from playground.levels.arp_office import COMMANDS, office_level
from playground.levels.level import GoalStep, Intro, Summary, WalkStep

LOGIN = "POST /login user=alice password=tulip"
WELCOME = "200 OK welcome alice"
ATTACK = f"arp-reply --to {VICTIM_IP} --claim {GATEWAY_IP}"

ARP_LEVEL_1 = office_level(
    id="arp-1",
    title="ARP Level 1: Who's the Router?",
    intro=Intro(
        text="You've plugged into a small office network. The victim (10.0.0.5) sends traffic to a web "
             "server on the internet (203.0.113.7) every few moments. Redirect it through your machine "
             "and capture the login.",
        scene=("victim", "gateway", "server", "attacker"),
    ),
    goal_text="Redirect the victim's traffic through your machine and capture the login.",
    goal_steps=(
        GoalStep(
            "Point the victim's gateway entry at your MAC",
            {"type": "arp_poisoned", "victim": "victim", "ip": GATEWAY_IP, "attacker": "attacker"},
            hints=(
                "The victim sends internet traffic to one machine on its own network. `traceroute` shows which.",
                "To send to it, the victim needs its MAC address, which it learns with ARP. "
                "What if you answered instead?",
                "`arp-reply --to <victim-ip> --claim <router-ip>`",
            ),
        ),
        GoalStep(
            "Capture the victim's login",
            {"type": "traffic_captured", "attacker": "attacker", "src": "victim"},
            hints=("Nothing arrives until the victim sends something: `wait`.",),
        ),
    ),
    allowed=COMMANDS,
    scheduled=(SendTraffic("victim", SERVER_IP, LOGIN, WELCOME),),
    traffic={"victim": "login", "server": "reply"},
    wrong_replies={
        ("gateway", "victim"): "The gateway now sends replies meant for the victim to you. That command did "
                               "not change where the victim sends its own traffic. Whose traffic do you want "
                               "to see?",
    },
    tour_notes={
        "arp-card": "The victim's address book: which MAC it uses for each IP. Your attack changes it.",
    },
    summary=Summary(
        attack="ARP spoofing: you answered for the router.",
        extra=(("Why it worked", "ARP replies are not authenticated."),),
        practice="`arpspoof` (dsniff) automates this.",
        next="You see what the victim sends. What about the replies coming back?",
    ),
    solution=(f"traceroute {SERVER_IP}", f"ping {GATEWAY_IP}", "arp -a", ATTACK, "wait"),
    walkthrough=(
        WalkStep(f"traceroute {SERVER_IP}",
                 "The server is on the internet, so the victim's traffic has to leave this network "
                 "somewhere. Ask which machines lead to it.",
                 result=f"The first hop is {GATEWAY_IP}: the gateway, this network's router.",
                 title="Find the way out", spot=("gateway",)),
        WalkStep(f"ping {GATEWAY_IP}",
                 "Check that the gateway answers. To send to it, your machine needs its MAC address too, "
                 "and gets it with ARP.",
                 result="It is there.",
                 title="Check that it answers", spot=("gateway",)),
        WalkStep("arp -a",
                 "Your own ARP table now has the gateway in it. The victim has a table just like it.",
                 result="A dynamic entry is one learned from an ARP reply. The next reply can change it.",
                 title="Look at your own table", spot=("attacker",)),
        WalkStep(ATTACK,
                 "Send the victim an ARP reply nobody asked for: 'the gateway's IP is at my MAC.' ARP has "
                 "no way to check, so the victim updates its table.",
                 title="Answer for the gateway",
                 notes=((f"--to {VICTIM_IP}", "who gets the reply: the victim"),
                        (f"--claim {GATEWAY_IP}", "the IP I say is mine: the gateway")),
                 packet_label=f"I am {GATEWAY_IP}, at ..:{ATTACKER_MAC[-2:]}",
                 spot=("victim", "arp:victim")),
        WalkStep("wait",
                 "The victim logs in. Its table points the gateway's IP at you, so the login comes to you, "
                 "and your machine passes it on. The server's reply still reaches the victim without passing you.",
                 result="The login is in the packet list, password and all.",
                 title="The login comes to you", spot=("attacker", "counter")),
    ),
)
