"""Shell session: holds the simulated network and turns typed lines into output."""

from __future__ import annotations

import shlex
from dataclasses import dataclass, fields, replace
from typing import Collection, FrozenSet, List, Optional, Tuple

import playground.shell.commands  # noqa: F401  (registers the commands)
from playground.engine.actions import Action
from playground.engine.events import Event
from playground.engine.state import Network
from playground.shell.registry import COMMANDS, CommandError, UsageError

# Commands a level can never take away, so a student is never stuck.
ALWAYS_ALLOWED = frozenset({"help", "exit"})

# How ``Session.step_with_status`` handled a line.
STATUS_OK = "ok"
STATUS_EMPTY = "empty"
STATUS_PARSE = "parse"
STATUS_UNKNOWN = "unknown"
STATUS_NOT_ALLOWED = "not_allowed"
STATUS_USAGE = "usage"
STATUS_ERROR = "error"


@dataclass
class Session:
    """The student's shell: current network, who they are, and what has happened.

    Every field holds an immutable value. Commands never change a session; they
    return a new one built with ``dataclasses.replace``. ``step`` is pure;
    ``execute`` is the one place that adopts the new values, for the CLI loop.
    ``last_events`` holds the events from the most recent command that caused any,
    so ``explain`` still works after another command in between.
    ``discovered`` names the hosts whose addresses the player has found out.
    ``bonus`` is whether the level's bonus was met when the level was completed (None until
    then, and on a level without one). ``unseen`` stands in for the contents of traffic the
    attacker did not capture; without it, `wait` shows what every packet says.
    ``allowed`` limits the commands a level offers, in the order to list them (None means
    all of them), and ``hidden_flags`` the options of theirs that it does not have.
    """

    network: Network
    attacker: str = "attacker"
    scheduled: Tuple[Action, ...] = ()
    history: Tuple[str, ...] = ()
    last_events: Tuple[Event, ...] = ()
    allowed: Optional[Collection[str]] = None
    discovered: FrozenSet[str] = frozenset()
    bonus: Optional[bool] = None
    unseen: str = ""
    hidden_flags: FrozenSet[str] = frozenset()

    def discover(self, *names: str) -> Session:
        """A copy in which the player has found the addresses of these hosts."""
        return replace(self, discovered=self.discovered.union(names))

    def is_allowed(self, name: str) -> bool:
        """True if command ``name`` may be used in this level."""
        if self.allowed is None:
            return not (name in COMMANDS and COMMANDS[name].listed_only)
        return name in self.allowed or name in ALWAYS_ALLOWED

    def lists(self, name: str) -> bool:
        """True if this level names ``name`` among its commands."""
        return self.allowed is not None and name in self.allowed

    def offers(self) -> str:
        """The commands there are, for a message: "You can use: help, ping, ..."."""
        names = sorted(n for n in COMMANDS if n != "exit" and self.is_allowed(n)) if self.allowed is None else list(self.allowed)
        return "You can use: " + ", ".join(dict.fromkeys(["help", *names])) + "."

    def refusal(self, name: str) -> Tuple[str, str]:
        """Why ``name`` cannot be run, and the status for it; ("", ok) if it can."""
        if name not in COMMANDS or (COMMANDS[name].listed_only and not self.is_allowed(name)):
            return f"{name} is not a command. {self.offers()}", STATUS_UNKNOWN
        if not self.is_allowed(name):
            return f"{name} is not available in this level. {self.offers()}", STATUS_NOT_ALLOWED
        return "", STATUS_OK

    def step(self, line: str) -> Tuple[Session, List[str]]:
        """Run one typed line and return the new session and output, without mutating."""
        new, output, _ = self.step_with_status(line)
        return new, output

    def step_with_status(self, line: str) -> Tuple[Session, List[str], str]:
        """Like ``step``, plus a status saying how the line was handled.

        Status is one of: ``ok``, ``empty``, ``parse`` (could not split the line),
        ``unknown`` (no such command), ``not_allowed`` (not in this level),
        ``usage`` (wrong arguments) or ``error`` (a specific problem, e.g. bad MAC).
        """
        try:
            words = shlex.split(line)
        except ValueError as exc:  # e.g. an unclosed quote
            base = replace(self, history=(*self.history, line))
            return base, [f"could not parse line: {exc}"], STATUS_PARSE
        if not words:
            return self, [], STATUS_EMPTY

        base = replace(self, history=(*self.history, line))
        name, args = words[0], words[1:]
        refused, status = base.refusal(name)
        if refused:
            return base, [refused], status
        command = COMMANDS[name]
        try:
            hidden = next((a for a in args if a in self.hidden_flags), None)
            if hidden:
                raise UsageError(f"There is no {hidden} here.")
            new, output = command.run(base, args)
        except UsageError as exc:
            return base, [f"usage: {command.usage_without(self.hidden_flags)}" + (f". {exc}" if exc.args else "")], STATUS_USAGE
        except (CommandError, ValueError) as exc:  # ValueError: the engine rejected input
            return base, [str(exc)], STATUS_ERROR
        return new, output, STATUS_OK

    def execute(self, line: str) -> List[str]:
        """Run one typed line, adopt the resulting session, and return output lines."""
        new, output = self.step(line)
        for f in fields(self):
            setattr(self, f.name, getattr(new, f.name))
        return output
