"""Every module and level the playground knows about, playable or not.

The menus are built from this list (``GET /api/levels``). The ones that
cannot be played yet are shown as "Coming soon". Titles and descriptions that are
not written yet are ``PLACEHOLDER``: the API sends them as null, so the page has
nothing to show by mistake.

A profile limits what is offered. ``full`` is everything; ``study`` is only the levels
the study uses, whatever else has been built. No TCP level is in the study.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Dict, Optional, Tuple

from playground.levels.arp_level1 import ARP_LEVEL_1
from playground.levels.arp_level2 import ARP_LEVEL_2
from playground.levels.arp_level3 import ARP_LEVEL_3
from playground.levels.arp_level4 import ARP_LEVEL_4
from playground.levels.arp_level5 import ARP_LEVEL_5
from playground.levels.arp_level6 import ARP_LEVEL_6
from playground.levels.level import COURSE, Level
from playground.levels.tcp_level1 import TCP_LEVEL_1
from playground.levels.tcp_level2 import TCP_LEVEL_2
from playground.levels.tcp_level3 import TCP_LEVEL_3

AVAILABLE = "available"
COMING_SOON = "coming_soon"
FULL = "full"
STUDY = "study"
PROFILES = (FULL, STUDY)
STUDY_LEVELS = frozenset({"arp-1", "arp-2", "arp-3"})
PLACEHOLDER = "[placeholder: from the level design doc]"


@dataclass(frozen=True)
class LevelEntry:
    """One level on the level-select screen. ``level`` is set only when it can be played.

    ``planned_tier`` places a level that is not built yet; a built one has its own.
    """

    id: str
    number: int
    title: str
    blurb: str
    level: Optional[Level] = None
    planned_tier: str = COURSE

    @property
    def tier(self) -> str:
        return self.level.tier if self.level is not None else self.planned_tier

    @property
    def status(self) -> str:
        return AVAILABLE if self.level is not None else COMING_SOON


@dataclass(frozen=True)
class Module:
    """One tile on the module-select screen, with its levels in order."""

    id: str
    title: str
    blurb: str
    order: int
    levels: Tuple[LevelEntry, ...]

    @property
    def status(self) -> str:
        return AVAILABLE if any(e.level for e in self.levels) else COMING_SOON


def _soon(module: str, number: int) -> LevelEntry:
    return LevelEntry(f"{module}-{number}", number, PLACEHOLDER, PLACEHOLDER)


MODULES: Tuple[Module, ...] = (
    Module("arp", "ARP", "Who owns which address on a local network.", 1, (
        LevelEntry("arp-1", 1, "Who's the Router?",
                   "Answer for the gateway and read what the victim sends.", ARP_LEVEL_1),
        LevelEntry("arp-2", 2, "In the Middle",
                   "Intercept both directions, then cut the connection.", ARP_LEVEL_2),
        LevelEntry("arp-3", 3, "Around the Lock",
                   "The victim's entry is locked. Get a reply anyway.", ARP_LEVEL_3),
        LevelEntry("arp-4", 4, "Stored Records",
                   "A monitor watches every ARP reply. Capture the traffic anyway.", ARP_LEVEL_4),
        LevelEntry("arp-5", 5, "Can't Read It",
                   "Intercept encrypted traffic. What can you still do?", ARP_LEVEL_5),
        LevelEntry("arp-6", 6, "The Whole Office",
                   "Three workstations, each protected differently. Get past them all.", ARP_LEVEL_6),
    )),
    Module("dns", "DNS", PLACEHOLDER, 2, (_soon("dns", 1),)),
    Module("tcp", "TCP", "How connections open, and how they are attacked.", 3, (
        LevelEntry("tcp-1", 1, "The Half-Open Door",
                   "Fill the server's queue and refuse the next customer.", TCP_LEVEL_1),
        LevelEntry("tcp-2", 2, "Spoofed Sources", "The server blocks greedy sources. Fill it anyway.", TCP_LEVEL_2),
        LevelEntry("tcp-3", 3, "Past the Cookies",
                   "The server survives a flood. Find another way to overload it.", TCP_LEVEL_3),
        LevelEntry("tcp-4", 4, "Guess the Number", "The server trusts one machine. Pretend to be it."),
        LevelEntry("tcp-5", 5, "Random Numbers", "The numbers are random now. Take over a session anyway."),
    )),
    Module("firewall", "Firewall", PLACEHOLDER, 4, (_soon("firewall", 1),)),
)


def offered(profile: str = FULL, modules: Tuple[Module, ...] = MODULES) -> Tuple[Module, ...]:
    """The modules and levels a profile offers; a module left with no levels is dropped."""
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}: use one of {', '.join(PROFILES)}")
    if profile == FULL:
        return modules
    kept = (replace(m, levels=tuple(e for e in m.levels if e.id in STUDY_LEVELS)) for m in modules)
    return tuple(m for m in kept if m.levels)


def playable(modules: Tuple[Module, ...] = MODULES) -> Dict[str, Level]:
    """The levels that can be played, by id."""
    return {e.id: e.level for m in modules for e in m.levels if e.level is not None}


def _text(s: str) -> Optional[str]:
    return None if s == PLACEHOLDER else s


def levels_json(modules: Tuple[Module, ...] = MODULES) -> Dict[str, Any]:
    """The list for the menus. Placeholder text is sent as null."""
    return {"modules": [
        {"id": m.id, "title": m.title, "blurb": _text(m.blurb), "order": m.order, "status": m.status,
         "levels": [{"id": e.id, "number": e.number, "title": _text(e.title), "blurb": _text(e.blurb),
                     "status": e.status, "tier": e.tier} for e in m.levels]}
        for m in sorted(modules, key=lambda m: m.order)
    ]}
