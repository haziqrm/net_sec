"""Command registry: each shell command as data plus a pure run function."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Collection, Dict, List, Tuple

if TYPE_CHECKING:
    from playground.shell.session import Session

# Output line a command returns to ask the CLI loop to stop.
EXIT_MARKER = "<<exit>>"

RunFn = Callable[["Session", List[str]], Tuple["Session", List[str]]]


class UsageError(Exception):
    """Raised when a command's arguments are wrong; shown as ``usage: <usage>``.

    A message, if there is one, says what is wrong and is shown after it on the same line.
    """


class CommandError(Exception):
    """Raised for a specific problem; its message is shown as one line."""


@dataclass(frozen=True)
class Command:
    """A shell command: its name, usage line, one-line help and run function.

    A ``listed_only`` command exists only in a level that lists it. Anywhere else it is an
    unknown command, not one that is "not available in this level".
    """

    name: str
    usage: str
    help_text: str
    run: RunFn
    listed_only: bool = False

    def usage_without(self, flags: Collection[str]) -> str:
        """The usage line, leaving out the optional ``flags``: ``[--from <ip>]``."""
        return re.sub(r" \[(--[\w-]+)[^\]]*\]", lambda m: "" if m[1] in flags else m[0], self.usage)


COMMANDS: Dict[str, Command] = {}


def register(command: Command) -> Command:
    """Add ``command`` to the registry (replacing any with the same name) and return it."""
    COMMANDS[command.name] = command
    return command
