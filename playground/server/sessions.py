"""One game per browser session, kept in memory by the token the page sends.

The page makes a random token when it first loads and sends it with every request. A
session nobody has used for ``IDLE_SECONDS`` is dropped, and when there are more than
``MAX_SESSIONS`` the one unused for longest goes first. A page whose session was dropped
gets a new game, and is told its old one is gone (see ``Game.check``).
"""

from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from typing import Callable, Generic, Tuple, TypeVar

IDLE_SECONDS = 4 * 60 * 60
MAX_SESSIONS = 500
TOKEN = re.compile(r"[A-Za-z0-9_-]{16,64}")

T = TypeVar("T")


def valid_token(token: str) -> bool:
    return TOKEN.fullmatch(token) is not None


class Sessions(Generic[T]):
    """Games by token, oldest use first. ``now`` can be replaced in tests."""

    def __init__(self, new_game: Callable[[str], T], idle: float = IDLE_SECONDS,
                 limit: int = MAX_SESSIONS, now: Callable[[], float] = time.monotonic) -> None:
        self._new_game = new_game
        self._idle = idle
        self._limit = limit
        self._now = now
        self._lock = threading.Lock()
        self._games: "OrderedDict[str, Tuple[float, T]]" = OrderedDict()

    def get(self, token: str) -> T:
        """The token's game, started if there is none, marked as used just now."""
        with self._lock:
            now = self._now()
            while self._games:
                oldest, (used, _) = next(iter(self._games.items()))
                if now - used <= self._idle:
                    break
                del self._games[oldest]
            _, game = self._games.pop(token, (now, None))
            if game is None:
                game = self._new_game(token)
            self._games[token] = (now, game)
            while len(self._games) > self._limit:
                self._games.popitem(last=False)
            return game

    def __len__(self) -> int:
        return len(self._games)

    def __contains__(self, token: str) -> bool:
        return token in self._games
