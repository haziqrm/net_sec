"""TCP Level 2 as plain data (A2, Spoofed Sources): the server blocks greedy addresses.

A blocklist goes by source address, and a source address is only what the packet says. So the
flood of Level 1 works again with a different source for every packet, and the list can also be
turned on the customer. A block never expires here, which is a simplification.
"""

from __future__ import annotations

from playground.engine.edits import SetTcp
from playground.levels.level import PREVENT, Bonus, Defence, GoalStep, Intro, Summary
from playground.levels.tcp_shop import CUSTOMER_IP, SERVER_IP, shop_level

SOURCE_LIMIT = 4  # half-open connections one address may hold

# Gets the customer blocked instead of filling the queue. For the tests.
CUSTOMER_SOLUTION = (f"send-syn --to {SERVER_IP} --port 80 --from {CUSTOMER_IP} --count 5", "wait")

TCP_LEVEL_2 = shop_level(
    source_limit=SOURCE_LIMIT,
    id="tcp-2",
    title="TCP Level 2: Spoofed Sources",
    source="Textbook p256, p258",
    briefing="Source blocklist. The server counts half-open connections for each source address. A source with "
             "too many gets blocked, and its packets are dropped.",
    intro=Intro(
        text="The server now blocks any address that sends too many half-open connections. Your last attack runs "
             "into it. Make the server refuse the next customer anyway.",
        scene=("customer", "server", "attacker"),
    ),
    goal_text="Make the customer's connection fail.",
    goal_steps=(
        GoalStep(
            "Make the customer's connection fail",
            {"type": "connection_refused", "host": "customer", "reason": ("queue", "blocked")},
            hints=(
                "The server blocks addresses, not machines. What decides the address on a packet?",
                "`send-syn` can name a source with `--from`. What if every packet came from a different one?",
                "`send-syn --to <server-ip> --port 80 --from random --count 12`, then `wait`",
            ),
        ),
    ),
    bonus=Bonus(
        label="Not blocked",
        spec={"type": "address_not_blocked", "host": "attacker"},
        yes="Yes. Your address was never blocked.",
        no="No. The server blocked your address.",
    ),
    defence=Defence(
        name="Source blocklist",
        line="The server blocks an address that holds too many half-open connections.",
        label=PREVENT,
        status="Defended, the server blocks greedy addresses",
        rejected="{host} has blocked {ip} and drops every packet from it.",
        why=f"The server lets one address hold {SOURCE_LIMIT} half-open connections. If it asks for another, the "
            "server blocks the address and drops every later packet from it.",
        on=(SetTcp("server", "source_limit", SOURCE_LIMIT),),
        off=(SetTcp("server", "source_limit", None),),
    ),
    summary=Summary(
        attack="You gave every packet a different source address, so no address ever held too many half-open "
               "connections.",
        defence="Source blocklist (prevent).",
        weakness="Trust assumption. A source address is only a claim in the packet, so a list that goes by address "
                 "can be avoided, or turned against an innocent host.",
        cost="The server must keep a count for every address it sees.",
        practice="Ingress filtering at network edges stops packets with false source addresses leaving a network, "
                 "but only where it is deployed. This is beyond the course.",
        next="The server could stop keeping anything while it waits. Would that save it?",
    ),
    solution=(f"send-syn --to {SERVER_IP} --port 80 --from random --count 12", "wait"),
)
