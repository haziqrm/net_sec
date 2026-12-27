"""Export the event log: ``python -m playground.logging export --out exports/events.csv``."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import List, Optional

from playground.logging.store import COLUMNS, DEFAULT_PATH, PARTICIPANT, EventLog


def export(log: EventLog, out: Path, participant: Optional[str] = None) -> int:
    """Write the log to ``out`` as CSV and return the number of rows."""
    out.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with open(out, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        for row in log.rows(participant):
            writer.writerow(row)
            count += 1
    return count


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m playground.logging")
    commands = parser.add_subparsers(dest="command", required=True)
    ex = commands.add_parser("export", help="write the event log to a CSV file")
    ex.add_argument("--out", type=Path, required=True, help="the CSV file to write")
    ex.add_argument("--participant", metavar="CODE", help="only this participant's events")
    ex.add_argument("--db", type=Path, default=DEFAULT_PATH, help=f"the log to read (default {DEFAULT_PATH})")
    args = parser.parse_args(argv)
    # A student number is refused as a new code, but an older log may have one.
    if args.participant is not None and not PARTICIPANT.fullmatch(args.participant):
        parser.error("a participant code is 4 to 10 capital letters and digits")
    if not args.db.is_file():
        parser.error(f"there is no event log at {args.db}")
    count = export(EventLog(args.db), args.out, args.participant)
    print(f"{count} events written to {args.out}")


if __name__ == "__main__":
    main()
