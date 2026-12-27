"""The event log's storage: one SQLite file, one table, one row per event."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping, Optional, Tuple

# The folder the log is kept in; PLAYGROUND_DATA moves it (for example to a backed-up disk).
DATA_DIR = Path(os.environ.get("PLAYGROUND_DATA") or Path(__file__).resolve().parents[2] / "data")
DEFAULT_PATH = DATA_DIR / "events.db"

PARTICIPANT = re.compile(r"[A-Z0-9]{4,10}")
STUDENT_NUMBER = re.compile(r"[Ss][0-9]{7}")  # a University student number, which names a person
COLUMNS = ("timestamp", "participant", "session", "level", "event", "payload")
SCHEMA = """CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    timestamp TEXT NOT NULL,
    participant TEXT NOT NULL,
    session TEXT NOT NULL,
    level TEXT,
    event TEXT NOT NULL,
    payload TEXT NOT NULL
)"""


def is_student_number(code: str) -> bool:
    return STUDENT_NUMBER.fullmatch(code) is not None


def valid_participant(code: str) -> bool:
    return PARTICIPANT.fullmatch(code) is not None and not is_student_number(code)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class EventLog:
    """Writes events to ``path``. The file and its folder are made on the first write."""

    def __init__(self, path: Path = DEFAULT_PATH) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def write(self, participant: str, session: str, level: Optional[str], event: str,
              payload: Mapping[str, Any]) -> None:
        """Add one row. A failure is reported on the server's terminal, not to the player."""
        if not valid_participant(participant):
            raise ValueError("invalid participant code")
        row = (utc_now(), participant, session, level, event, json.dumps(payload, ensure_ascii=False))
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with closing(sqlite3.connect(self.path)) as db, db:
                    db.execute(SCHEMA)
                    db.execute(f"INSERT INTO events ({', '.join(COLUMNS)}) VALUES (?, ?, ?, ?, ?, ?)", row)
        except (sqlite3.Error, OSError) as exc:
            print(f"EVENT LOG: could not record a {event} event: {exc}", file=sys.stderr, flush=True)

    def rows(self, participant: Optional[str] = None) -> Iterator[Tuple[Any, ...]]:
        """Every row in the order it was written, as ``COLUMNS``; one participant's if given."""
        query = f"SELECT {', '.join(COLUMNS)} FROM events"
        args: Tuple[str, ...] = ()
        if participant is not None:
            query, args = query + " WHERE participant = ?", (participant,)
        with closing(sqlite3.connect(self.path)) as db:
            yield from db.execute(query + " ORDER BY id", args)
