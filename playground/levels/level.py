"""The shape of a level: everything the engine, the server and the page need to play it.

A level is plain data. Nothing here knows about a particular attack: which hosts talk to
each other comes from ``scheduled``, who has to be fooled from ``goal_steps``, and how the
hosts are wired from ``links``.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Callable, FrozenSet, Mapping, Optional, Tuple

from playground.engine.actions import Action, Connect, SendTraffic
from playground.engine.edits import Edit
from playground.engine.protocols.icmp import next_hop
from playground.engine.state import Monitor, Network
from playground.shell.session import Session


# Level tiers, in the order the level-select screen shows them.
COURSE = "course"
BEYOND = "beyond"
TIERS = (COURSE, BEYOND)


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

    ``text`` says what the situation is and what to do. ``scene`` names the hosts the
    card draws, as icons only.
    """

    text: str = ""
    scene: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Summary:
    """The card at the end of a level: what you did and what it says about the defence.

    ``extra`` are rows only this level has, as (label, text), shown under the attack, and
    ``also`` is a second row about practice, if there is more to say.
    ``next`` leads on to the next level.
    """

    attack: str
    defence: str = "none"
    weakness: str = "none"
    cost: str = "none"
    practice: str = "none"
    next: str = ""
    extra: Tuple[Tuple[str, str], ...] = ()
    also: str = ""


# What a defence does about an attack.
PREVENT, DETECT, PROTECT = "prevent", "detect", "protect"


@dataclass(frozen=True)
class Defence:
    """The defence a level is played against, in words. The rules are in the engine.

    ``name``, ``line`` (one line on what it does) and ``label`` (prevent, detect or
    protect) are shown for the whole level. ``status`` is the line under the map while
    nothing is attacked. ``why`` is the reason in an event's details, for the events the defence
    decides: a forged reply it stopped, or traffic it kept you from reading. ``rejected`` is
    the message when it stops a forged reply, with ``{host}`` and ``{ip}`` filled in; a
    defence that never does leaves it empty. ``alarmed`` goes in front of the line under the
    map once a monitor has raised an alarm. ``unread`` is a pointer for the player who has
    captured encrypted traffic and passed it on. ``on`` are the edits that turn it on, which hold
    for as long as it is in force, and ``off`` those that turn it off.
    """

    name: str
    line: str
    label: str
    status: str
    why: str
    rejected: str = ""
    alarmed: str = ""
    unread: str = ""
    on: Tuple[Edit, ...] = ()
    off: Tuple[Edit, ...] = ()


@dataclass(frozen=True)
class Bonus:
    """Something extra to aim for. It is never needed to complete the level.

    ``spec`` is checked once, at the moment the level is completed, and the result is kept.
    The summary then has a row ``label`` with ``yes`` or ``no``.
    """

    label: str
    spec: Mapping[str, Any]
    yes: str
    no: str


@dataclass(frozen=True)
class MapPlan:
    """A map for more hosts than the usual one has room for.

    ``width`` and ``height`` are its size in map units, and ``cards`` where each ARP card's
    top left corner goes; a card then has one line for each entry, still with its type.
    ``label`` is the strip that is free for the label of a moving packet, as (left, right, y).
    """

    width: int
    height: int
    cards: Mapping[str, Tuple[int, int]]
    label: Tuple[int, int, int]


def possessive(name: str) -> str:
    """"victim" to "victim's", and "Accounts" to "Accounts'"."""
    return name + ("'" if name.endswith("s") else "'s")


@dataclass(frozen=True)
class Flow:
    """Traffic in one direction, from ``src`` to ``dst``.

    ``via`` is the host whose ARP table decides where it goes on the LAN, and ``hop`` the
    address it looks up there. ``answers`` marks the way back of a connection.
    ``port`` is set on a TCP connection, from a client to a server; no ARP table is in it, so
    ``via`` is empty and ``hop`` is the server's address.
    """

    src: str
    dst: str
    via: str
    hop: str
    answers: bool = False
    port: Optional[int] = None


@dataclass(frozen=True)
class Level:
    """Everything needed to play one level.

    ``goal_steps`` are shown in order; the level is done when all of them are met.
    ``solution`` is a recorded set of shell lines that wins the level. ``defence``
    describes what the player is up against, if anything, and ``more_defences`` any others
    there are beside it. ``bonus`` is something extra to aim for.
    ``static_entries`` are ARP entries locked from the start, as (host, ip, mac).
    ``monitor_records`` are the (ip, mac) pairs an address monitor has on record at the start;
    without any, the network has no monitor.
    ``briefing`` introduces something new (such as a defence) on a card of its own, once,
    before the level; most levels have none. ``summary`` is the card at the end.
    ``allowed`` are the commands, in the order the page lists them. ``hidden_flags`` are
    options of theirs that this level neither shows nor takes.
    ``wrong_replies`` are messages for forged replies that work but do not help, by
    (host fooled, host claimed). ``nothing_poisoned`` replaces the message for traffic that
    went past you when you have redirected nothing, and ``not_redirected`` the one for when
    you have, but not this; ``{whose}`` is the host it belongs to ("Reception's").
    ``unseen`` is said in place of the contents of traffic you did not capture.
    ``names`` say how to name a host in a sentence, without an entry "the victim".
    ``layout`` places each host on the map; ``roles`` labels them. ``links`` are the
    cables, as (id, end, end); an end is a host or one of ``junctions``, the points
    where cables meet. ``traffic`` says what each host's scheduled traffic is called
    in the feedback ("login"); without an entry it is just "traffic".
    ``known`` are the hosts whose addresses the player knows from the start, besides
    their own; the others have to be found.
    ``icons`` are the hosts' drawings (laptop, router, server or hood; laptop if not given) and
    ``show_tables`` the hosts whose ARP table is shown on the map. ``show_tcp`` are the servers
    whose half-open connections are shown. ``source`` is where the material comes from; the
    page is not told. ``tier`` groups the
    level on the level-select screen: ``course`` or ``beyond``. ``plan`` lays out a map
    with more hosts than usual, and ``find_tip`` is shown for a host not discovered yet.
    ``walkthrough`` is the worked example: the full solution, one captioned line at
    a time, run on its own copy of the network.
    ``intro`` is the scenario card; ``tour_notes`` replace the text of interface-tour
    steps by step id, for things only this level has.
    """

    id: str
    title: str
    goal_text: str
    goal_steps: Tuple[GoalStep, ...]
    allowed: Tuple[str, ...]
    scenario: Callable[[], Network]
    scheduled: Tuple[Action, ...]
    attacker: str
    roles: Mapping[str, str]
    layout: Mapping[str, Tuple[int, int]]
    solution: Tuple[str, ...]
    defence: Optional[Defence] = None
    more_defences: Tuple[Defence, ...] = ()
    bonus: Optional[Bonus] = None
    static_entries: Tuple[Tuple[str, str, str], ...] = ()
    monitor_records: Tuple[Tuple[str, str], ...] = ()
    links: Tuple[Tuple[str, str, str], ...] = ()
    junctions: Mapping[str, Tuple[int, int]] = field(default_factory=dict)
    traffic: Mapping[str, str] = field(default_factory=dict)
    icons: Mapping[str, str] = field(default_factory=dict)
    known: FrozenSet[str] = frozenset()
    show_tables: FrozenSet[str] = frozenset()
    tier: str = COURSE
    walkthrough: Tuple[WalkStep, ...] = ()
    intro: Intro = Intro()
    briefing: str = ""
    summary: Optional[Summary] = None
    wrong_replies: Mapping[Tuple[str, str], str] = field(default_factory=dict)
    tour_notes: Mapping[str, str] = field(default_factory=dict)
    nothing_poisoned: str = ""
    not_redirected: str = ""
    unseen: str = ""
    names: Mapping[str, str] = field(default_factory=dict)
    plan: Optional[MapPlan] = None
    find_tip: str = ""
    show_tcp: FrozenSet[str] = frozenset()
    source: str = ""
    hidden_flags: FrozenSet[str] = frozenset()

    @property
    def defences(self) -> Tuple[Defence, ...]:
        """Every defence of the level, in the order to show them."""
        return ((self.defence,) if self.defence else ()) + self.more_defences

    def say(self, name: str) -> str:
        """A host's name in a sentence: "the victim", or what the level calls it."""
        return self.names.get(name, f"the {name}")

    def whose(self, name: str) -> str:
        """The same, as an owner: "the victim's", "Accounts'"."""
        return possessive(self.say(name))

    def new_session(self) -> Session:
        """A fresh shell session for this level."""
        network = self.scenario()
        for host, ip, mac in self.static_entries:
            network = network.with_host(network.host(host).with_static(ip, mac))
        if self.monitor_records:
            network = replace(network, monitor=Monitor(dict(self.monitor_records)))
        return Session(
            network, attacker=self.attacker, scheduled=self.scheduled, allowed=self.allowed,
            unseen=self.unseen, hidden_flags=self.hidden_flags, discovered=self.known | {self.attacker},
        )

    def flows(self) -> Tuple[Flow, ...]:
        """The traffic of this level, most important first: what the goal asks you to
        redirect, then the rest. A connection is two flows, there and back."""
        net = self.scenario()
        out = []
        for a in self.scheduled:
            if isinstance(a, Connect):
                server = net.host_by_ip(a.dest_ip)
                if server is not None:
                    out.append(Flow(a.client, server.name, "", a.dest_ip, port=a.port))
            if not isinstance(a, SendTraffic):
                continue
            hop, dest = next_hop(net, a.sender, a.dest_ip), net.host_by_ip(a.dest_ip)
            out.append(Flow(a.sender, dest.name, a.sender, hop))
            if a.reply is not None:
                router = net.host_by_ip(hop)
                out.append(Flow(dest.name, a.sender, router.name, net.host(a.sender).ip, answers=True))
        wanted = [(s.spec["victim"], s.spec["ip"]) for s in self.goal_steps
                  if s.spec["type"] == "arp_poisoned"]
        for via, hop in wanted:
            if not any((f.via, f.hop) == (via, hop) for f in out):
                out.append(Flow(via, net.host_by_ip(hop).name, via, hop))
        return tuple(sorted(dict.fromkeys(out), key=lambda f: (f.via, f.hop) not in wanted))
