"""Entry point: ``python -m playground.shell [LEVEL] [--defence]``."""

from __future__ import annotations

import argparse
from typing import List, Optional

from playground.levels.registry import playable
from playground.shell.cli import banner, repl


def main(argv: Optional[List[str]] = None) -> None:
    """Parse the command line and start the shell."""
    parser = argparse.ArgumentParser(
        prog="python -m playground.shell",
        description="Play the attacker on a simulated LAN. Nothing touches your real network.",
    )
    levels = playable()
    parser.add_argument("level", nargs="?", default="arp-1", choices=sorted(levels), metavar="LEVEL",
                        help=f"the level to play: {', '.join(sorted(levels))} (default arp-1)")
    parser.add_argument(
        "--defence",
        action="store_true",
        help="start with the level's defence applied",
    )
    args = parser.parse_args(argv)
    level = levels[args.level]
    for line in banner(level, args.defence):
        print(line)
    repl(level.new_session(defence=args.defence))


if __name__ == "__main__":
    main()
