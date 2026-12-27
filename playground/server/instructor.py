"""Instructor Mode: the levels for a lecturer who demonstrates them in class.

It is off unless the server is started with ``PLAYGROUND_INSTRUCTOR=1``, because it gives the
solutions away, and it never goes with the study. A lecturer's server and a students' server
are two processes.

A lecturer's game is not a student's: it is kept in a store of its own and there is no log it
could write to. These routes do not look at a participant code, even if the page sends one.
"""

from __future__ import annotations

import os
import threading
from dataclasses import replace
from typing import Any, Dict, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from playground.engine.edits import Edit, edit_to_json
from playground.levels.defences import as_played, says
from playground.levels.level import Level
from playground.levels.registry import STUDY, Module, levels_json, playable
from playground.server.common import REPLACED, UNKNOWN_LEVEL, CommandIn, session_token
from playground.server.sessions import Sessions
from playground.server.view import run_line, snapshot
from playground.shell.session import Session

Json = Dict[str, Any]

SETTING = "PLAYGROUND_INSTRUCTOR"
EDITED = "Edited: the goal was written for the original level."


def switched_on(profile: str, wanted: Optional[bool] = None) -> bool:
    """Whether to offer Instructor Mode (default: the setting). With the study it is an error."""
    if wanted is None:
        setting = os.environ.get(SETTING, "")
        if setting not in ("", "0", "1"):
            raise ValueError(f"unknown {SETTING} {setting!r}: use 1 for on, or leave it out")
        wanted = setting == "1"
    if wanted and profile == STUDY:
        raise ValueError(f"{SETTING} gives the solutions away, so it cannot be used with the {STUDY} profile")
    return wanted


class InstructorGame:
    """A lecturer's live game: a level, the edits made to it, and the session.

    A lock keeps concurrent requests from interleaving. ``number`` is new on every restart, as
    in a student's game.
    """

    def __init__(self, levels: Dict[str, Level]) -> None:
        self.levels = levels
        self.lock = threading.Lock()
        self.number = 0
        self._start(next(iter(levels.values())))

    def _start(self, level: Level) -> None:
        self.level = level
        self.edits: Tuple[Edit, ...] = ()
        self.session: Session = level.new_session()
        self.number += 1

    @property
    def now(self) -> Level:
        """The level with the defences it has now, for everything that is said about it."""
        return as_played(self.level, self.session.network, self.session.scheduled)

    def check(self, game: Optional[int]) -> None:
        """Refuse a request made for a game that has since been replaced."""
        if game is not None and game != self.number:
            raise HTTPException(status_code=409, detail=REPLACED)

    def about(self) -> Json:
        """What every response says beside its own: which game it is, and what was edited."""
        return {
            "game": self.number, "level": self.level.id, "edited": bool(self.edits),
            "edits": [{**edit_to_json(e), "text": says(self.level, e)} for e in self.edits],
            "notice": EDITED if self.edits else None,
        }

    def _state(self, reveal: bool = False) -> Json:
        session = self.session
        if reveal:
            session = session.discover(*session.network.hosts)
        return {"snapshot": snapshot(session, self.now), **self.about()}

    def reset(self, level_id: Optional[str]) -> Json:
        """Start a level, or this one again, without any edits."""
        level = self.level if level_id is None else self.levels.get(level_id)
        if level is None:
            raise HTTPException(status_code=422, detail=UNKNOWN_LEVEL)
        with self.lock:
            self._start(level)
            return self._state()

    def state(self, reveal: bool) -> Json:
        """The game as it is. With ``reveal``, also the addresses nobody has found yet."""
        with self.lock:
            return self._state(reveal)

    def command(self, line: str, game: Optional[int]) -> Json:
        with self.lock:
            self.check(game)
            self.session, response = run_line(self.now, self.session, line)
            return {**response, **self.about()}


class LevelIn(BaseModel):
    """Start a level without edits; without a name, the one that is being played."""

    level: Optional[str] = Field(default=None, max_length=40)


def built(modules: Tuple[Module, ...]) -> Tuple[Module, ...]:
    """The modules with only the levels that can be played."""
    kept = (replace(m, levels=tuple(e for e in m.levels if e.level is not None)) for m in modules)
    return tuple(m for m in kept if m.levels)


def instructor_routes(modules: Tuple[Module, ...]) -> Tuple[APIRouter, Sessions[InstructorGame]]:
    """The routes under ``/api/instructor``, and the store with their games."""
    router = APIRouter(prefix="/api/instructor")
    levels = playable(modules)
    games: Sessions[InstructorGame] = Sessions(lambda token: InstructorGame(levels))

    def game_for(token: str = Depends(session_token)) -> InstructorGame:
        return games.get(token)

    @router.get("/levels")
    def level_list() -> Json:
        return levels_json(built(modules))

    @router.post("/reset")
    def reset(body: Optional[LevelIn] = None, game: InstructorGame = Depends(game_for)) -> Json:
        return game.reset(body.level if body else None)

    @router.get("/state")
    def state(reveal: bool = False, game: InstructorGame = Depends(game_for)) -> Json:
        return game.state(reveal)

    @router.post("/command")
    def command(body: CommandIn, game: InstructorGame = Depends(game_for)) -> Json:
        return game.command(body.line, body.game)

    return router, games
