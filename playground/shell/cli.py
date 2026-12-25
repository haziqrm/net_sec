"""Terminal loop for the simulated shell, playing any level from the registry."""

from __future__ import annotations

from typing import Callable, List

from playground.levels.level import Level
from playground.shell.registry import EXIT_MARKER
from playground.shell.session import Session

PROMPT = "attacker# "


def banner(level: Level) -> List[str]:
    """Lines shown when the shell starts."""
    lines = [level.title,
             "This is a simulation: nothing touches your real network. Type help for commands."]
    for defence in level.defences:
        lines.append(f"Defence: {defence.name}. {defence.line}")
    return lines


def repl(
    session: Session,
    read: Callable[[str], str] = input,
    write: Callable[[str], None] = print,
) -> Session:
    """Read lines, run them, print output; stop on exit, end of input or Ctrl-C."""
    while True:
        try:
            line = read(PROMPT)
        except (EOFError, KeyboardInterrupt):
            write("")
            return session
        output = session.execute(line)
        for out in output:
            if out != EXIT_MARKER:
                write(out)
        if EXIT_MARKER in output:
            return session
