"""ARP Level 6 as plain data: one office, three workstations, each protected differently.

Type: synthesis. Source: the lectures; Textbook 2.3 and 3.4; CW1 for nmap and Wireshark.

This is the module's puzzle. It departs from "one new idea per level" on purpose: the idea
is to combine Levels 1 to 5, so there is no briefing card and nothing new to type but
``nmap -sn``. The plain text of Accounts' traffic is only here: the engine scrambles it
before it goes anywhere.
"""

from __future__ import annotations

from playground.engine.actions import SendTraffic
from playground.engine.edits import LockEntry, SetEncryption, UnlockEntry
from playground.engine.scenarios import (
    ACCOUNTS_IP, GATEWAY_IP, GATEWAY_MAC, INTRANET_IP, RECEPTION_IP, SERVER_IP, whole_office,
)
from playground.levels.arp_level5 import ARP_LEVEL_5
from playground.levels.level import (
    PREVENT, PROTECT, Bonus, Defence, GoalStep, Intro, Level, MapPlan, Summary,
)

VISITORS = "GET /visitors"
VISITOR_COUNT = "200 OK visitors today: 3"
LOGIN = "POST /login user=sam pw=blue42"
WELCOME = "200 OK welcome sam"
SECRET_REQUEST = "GET /payroll/q4 session=7d1e"
SECRET_REPLY = "200 OK q4.csv: total 18400"

SCAN = "nmap -sn 10.0.0.0/24"
FOOL_INTRANET = f"arp-reply --to {INTRANET_IP} --claim {GATEWAY_IP}"
FOOL_GATEWAY = f"arp-reply --to {GATEWAY_IP} --claim {RECEPTION_IP}"
FOOL_ACCOUNTS = f"arp-reply --to {ACCOUNTS_IP} --claim {GATEWAY_IP}"

# Cuts Accounts off before touching the others, so the bonus is met too. For the tests.
QUIET_SOLUTION = (
    SCAN, FOOL_ACCOUNTS, "forward off", "wait", "wait", "wait",
    "forward on", FOOL_INTRANET, FOOL_GATEWAY, "wait", "wait",
)

ARP_LEVEL_6 = Level(
    id="arp-6",
    title="ARP Level 6: The Whole Office",
    intro=Intro(
        text="The office has grown. Three workstations share the network and each is protected differently. "
             "You don't know their addresses yet. Read what the server sends back to Reception, read the "
             "Intranet's login, and cut Accounts off.",
        scene=("reception", "intranet", "accounts", "attacker"),
    ),
    goal_text="Read Reception's replies and the Intranet's login, then cut Accounts off.",
    goal_steps=(
        GoalStep(
            "Read what the server sends back to Reception",
            {"type": "traffic_captured", "attacker": "attacker", "src": "server", "dest_ip": RECEPTION_IP},
            hints=(
                "One workstation has a lock on its gateway entry. Look at the type column of each table.",
                "The gateway's own table has an entry for that workstation. Is it locked too?",
                "`arp-reply --to <gateway-ip> --claim <reception-ip>`",
            ),
        ),
        GoalStep(
            "Read the Intranet's login",
            {"type": "traffic_captured", "attacker": "attacker", "src": "intranet", "dest_ip": SERVER_IP},
            hints=(
                "Which workstation has nothing protecting it?",
                "You did this in Level 1.",
                "`arp-reply --to <intranet-ip> --claim <router-ip>`, then `wait`",
            ),
        ),
        GoalStep(
            "Cut Accounts off",
            {"type": "connection_failed", "host": "accounts"},
            hints=(
                "Capture Accounts' traffic. Can you read it?",
                "You cannot read it. Level 5 showed what else you can do.",
                "`forward off`, then `wait`",
            ),
        ),
    ),
    bonus=Bonus(
        label="Quiet",
        spec={"type": "all_of", "goals": (
            {"type": "connection_ok", "host": "reception"},
            {"type": "connection_ok", "host": "intranet"},
        )},
        yes="Yes. Reception and the Intranet never lost a connection.",
        no="No. Reception or the Intranet lost a connection, and someone may have noticed.",
    ),
    allowed=("help", "nmap", "ping", "arp", "traceroute", "arp-reply", "forward", "wait", "explain"),
    scenario=whole_office,
    attacker="attacker",
    static_entries=(("reception", GATEWAY_IP, GATEWAY_MAC),),
    # One host's turn on each wait, in this order, round and round.
    scheduled=(
        SendTraffic("reception", SERVER_IP, VISITORS, VISITOR_COUNT),
        SendTraffic("intranet", SERVER_IP, LOGIN, WELCOME),
        SendTraffic("accounts", SERVER_IP, SECRET_REQUEST, SECRET_REPLY, encrypted=True, secret=True),
    ),
    traffic={"reception": "request", "intranet": "login", "accounts": "request", "server": "reply"},
    defence=Defence(
        name="Static ARP entries",
        line="Reception has a locked entry for the gateway.",
        label=PREVENT,
        status="Reception's gateway entry is locked.",
        rejected="Rejected: Reception's entry for {ip} is static (locked), so it ignores your reply.",
        why="A static entry is set by hand. The host ignores any ARP reply that contradicts it.",
        on=(LockEntry("reception", "gateway"),),
        off=(UnlockEntry("reception", "gateway"),),
    ),
    more_defences=(
        Defence(
            name="Encryption (HTTPS)",
            line="Accounts' traffic to the server is encrypted.",
            label=PROTECT,
            status="",  # the line under the map is the first defence's
            why="Encrypted traffic looks like random data to anyone without the key.",
            unread=ARP_LEVEL_5.goal_steps[1].hints[0],
            on=(SetEncryption("accounts", True),),
            off=(SetEncryption("accounts", False),),
        ),
    ),
    wrong_replies={
        ("gateway", "intranet"): "The gateway now sends replies for the Intranet to you. The login goes the other "
                                 "way. Whose table decides where that goes?",
    },
    nothing_poisoned="Everyone's traffic went to the real gateway. You captured nothing. Redirect some first.",
    not_redirected="{whose} traffic went past you, to the real gateway. Each `wait` is the next workstation's turn.",
    unseen="unseen traffic",
    find_tip="Try nmap -sn <network>.",
    names={"reception": "Reception", "intranet": "the Intranet", "accounts": "Accounts"},
    roles={"reception": "Reception", "intranet": "Intranet", "accounts": "Accounts", "gateway": "Gateway",
           "server": "Server", "attacker": "You"},
    icons={"reception": "laptop", "intranet": "laptop", "accounts": "laptop", "gateway": "router",
           "server": "server", "attacker": "hood"},
    known=frozenset({"server"}),
    show_tables=frozenset({"reception", "intranet", "accounts", "gateway"}),
    # The workstations hang from one cable; you and the gateway join it from below. The
    # server is on the other side of the gateway.
    layout={"reception": (150, 118), "intranet": (480, 118), "accounts": (810, 118),
            "attacker": (150, 318), "gateway": (420, 318), "server": (884, 318)},
    junctions={"tap-reception": (150, 222), "tap-gateway": (420, 222), "tap-intranet": (480, 222),
               "tap-accounts": (810, 222)},
    links=(
        ("reception-tap", "reception", "tap-reception"),
        ("intranet-tap", "intranet", "tap-intranet"),
        ("accounts-tap", "accounts", "tap-accounts"),
        ("attacker-tap", "tap-reception", "attacker"),
        ("bus-left", "tap-reception", "tap-gateway"),
        ("bus-middle", "tap-gateway", "tap-intranet"),
        ("bus-right", "tap-intranet", "tap-accounts"),
        ("gateway-tap", "tap-gateway", "gateway"),
        ("gateway-server", "gateway", "server"),
    ),
    plan=MapPlan(
        width=960, height=392,
        cards={"reception": (5, 2), "intranet": (335, 2), "accounts": (665, 2), "gateway": (508, 304)},
        label=(456, 950, 254),
    ),
    tour_notes={  # these levels have no worked example
        "keys": "Hint gives a nudge when you are stuck, a little more each time. Reset starts the level again.",
    },
    summary=Summary(
        attack="You matched a technique to each host: the Level 1 attack on the unprotected one, the Level 3 "
               "route around the lock for Reception, and the Level 5 cut for the encrypted one.",
        defence="Static entries (prevent) and encryption (protect).",
        weakness="Each defence covered one host or one risk, and you chose the gap.",
        cost="Protecting every host against every risk takes every defence on every host.",
        practice="`nmap -sn` finds the hosts, `arpspoof` poisons them and Wireshark reads what you capture, the "
                 "same toolkit as CW1.",
        next="Every defence here was set up by hand. How do real networks make protection the default?",
    ),
    solution=(
        SCAN, FOOL_INTRANET, FOOL_GATEWAY, FOOL_ACCOUNTS,
        "wait", "wait", "wait", "forward off", "wait", "wait", "wait",
    ),
)
