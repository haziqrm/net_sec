"""Instructor Mode: the levels for a lecturer who demonstrates them in class.

It is off unless the server is started with ``PLAYGROUND_INSTRUCTOR=1``, because it gives the
solutions away, and it never goes with the study. A lecturer's server and a students' server
are two processes.

The solution can be replayed on a copy, which starts as the level does with the edits made to
it, whatever has been done in the live game. Or it can be run in the live game, line by line.

A lecturer's game is not a student's: it is kept in a store of its own and there is no log it
could write to. These routes do not look at a participant code, even if the page sends one.
"""

from __future__ import annotations

import os
import threading
from dataclasses import replace
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StrictBool

from playground.engine.edits import Edit, apply_edits, edit_to_json, with_edit
from playground.levels.defences import as_played, says
from playground.levels.level import Defence, Level
from playground.levels.registry import STUDY, Module, levels_json, playable
from playground.server.common import REPLACED, UNKNOWN_LEVEL, CommandIn, session_token
from playground.server.sessions import Sessions
from playground.server.view import build_frames, goal_json, run_line, snapshot
from playground.shell.session import Session

Json = Dict[str, Any]

SETTING = "PLAYGROUND_INSTRUCTOR"
EDITED = "Edited: the goal was written for the original level."
RECORDED = "The solution was recorded for the original level. It may not reach the goal on this one."
NO_DEFENCE = "This level has no such defence."
NO_STEP = "The solution has no such step."
AT_THE_END = "The solution has been run to its end. Undo the attack to run it again."
RESET_FIRST = ("From here the solution would not reach the goal, because of what was done before. "
               "Undo the attack first, or run the line anyway.")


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
        self._start_session()

    def _start_session(self) -> None:
        self.session: Session = self.fresh()
        self.next_line = 0  # of the solution, when it is run in the live game
        self.number += 1

    def fresh(self) -> Session:
        """The level as it starts, with the edits made to it."""
        return self._edited(self.level.new_session(), self.edits)

    @staticmethod
    def _edited(session: Session, edits: Iterable[Edit]) -> Session:
        network, scheduled = apply_edits(session.network, session.scheduled, edits)
        return replace(session, network=network, scheduled=scheduled)

    @property
    def now(self) -> Level:
        """The level with the defences it has now, for everything that is said about it."""
        return self._as_played(self.session)

    def _as_played(self, session: Session) -> Level:
        return as_played(self.level, session.network, session.scheduled)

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
            "defences": [{"n": n, "name": d.name, "on": self._is_on(d)}
                         for n, d in enumerate(self.level.defences, start=1)],
        }

    def _is_on(self, defence: Defence) -> bool:
        return all(e.holds(self.session.network, self.session.scheduled) for e in defence.on)

    def _end(self, session: Session) -> Json:
        """How the solution ended: whether it reached the goal, and which steps it did not."""
        goal = goal_json(session.network, self.level)
        unmet = [s["text"] for s in goal["steps"] if not s["met"]]
        return {"goal_met": goal["met"], "unmet": unmet,
                "ending": f"The solution ended without: {'; '.join(unmet)}." if unmet else "The solution reached the goal."}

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
            return self._run(line)

    def _run(self, line: str) -> Json:
        self.session, response = run_line(self.now, self.session, line)
        return {**response, **self.about()}

    def guide(self) -> Json:
        """What the lecturer may see at any time: the goal, every hint and the solution."""
        with self.lock:
            goal = goal_json(self.session.network, self.level)
            steps = [{**step, "hints": list(s.hints)} for step, s in zip(goal["steps"], self.level.goal_steps)]
            return {"goal": {**goal, "steps": steps}, "solution": list(self.level.solution),
                    "next": self._next(), "warning": RECORDED if self.edits else None, **self.about()}

    def _next(self) -> Optional[int]:
        """The step of the solution that is run next in the live game, from 1; None at its end."""
        return self.next_line + 1 if self.next_line < len(self.level.solution) else None

    def switch(self, on: bool, n: Optional[int], game: Optional[int]) -> Json:
        """Turn the level's own defences on or off in the live game: number ``n``, or all of them."""
        with self.lock:
            self.check(game)
            defences = self.level.defences if n is None else self.level.defences[n - 1:n]
            if not defences:
                raise HTTPException(status_code=422, detail=NO_DEFENCE)
            self._edit([e for d in defences for e in (d.on if on else d.off)])
            return self._state()

    def _edit(self, edits: List[Edit]) -> None:
        """Make the edits, and list them unless they only bring the level back to how it starts."""
        self.session = self._edited(self.session, edits)
        for edit in edits:
            self.edits = with_edit(self.edits, edit)
        original = self.level.new_session()
        self.edits = tuple(e for e in self.edits if not e.holds(original.network, original.scheduled))

    def undo(self, game: Optional[int]) -> Json:
        """Start the level again as it was edited: only what was done to it is gone."""
        with self.lock:
            self.check(game)
            self._start_session()
            return self._state()

    def replay(self, step: int) -> Json:
        """The solution after ``step`` lines, on a copy (0: before the first)."""
        with self.lock:
            lines, session = self.level.solution, self.fresh()
            if step > len(lines):
                raise HTTPException(status_code=422, detail=NO_STEP)
            after, start, frames = build_frames(self._as_played(session), lines[:step], session)
            return {**(frames[-1] if frames else {"line": None, "snapshot": start}),
                    "step": step, "total": len(lines), "warning": RECORDED if self.edits else None,
                    "end": self._end(after) if step == len(lines) else None, **self.about()}

    def run_next(self, anyway: bool, game: Optional[int]) -> Json:
        """Run the next line of the solution in the live game.

        If the solution cannot reach the goal any more only because of what was done before,
        nothing is run and ``reset_first`` says so, unless it is to be run ``anyway``.
        """
        with self.lock:
            self.check(game)
            step = self._next()
            if step is None:
                raise HTTPException(status_code=422, detail=AT_THE_END)
            lines = self.level.solution
            about = {"line": lines[step - 1], "step": step, "total": len(lines), "warning": RECORDED if self.edits else None}
            if not anyway and self._is_spoilt():
                return {**self._state(), **about, "ran": False, "reset_first": RESET_FIRST, "end": None}
            self.next_line += 1
            response = self._run(lines[step - 1])
            return {**response, **about, "ran": True, "reset_first": None,
                    "end": self._end(self.session) if step == len(lines) else None}

    def _is_spoilt(self) -> bool:
        """Whether the rest of the solution fails from here, though all of it works from the start."""
        def wins(session: Session, lines: Iterable[str]) -> bool:
            for line in lines:
                session, _ = session.step(line)
            return goal_json(session.network, self.level)["met"]

        lines = self.level.solution
        return not wins(self.session, lines[self.next_line:]) and wins(self.fresh(), lines)


class LevelIn(BaseModel):
    """Start a level without edits; without a name, the one that is being played."""

    level: Optional[str] = Field(default=None, max_length=40)


class GameIn(BaseModel):
    game: Optional[int] = None  # as in CommandIn


class SwitchIn(GameIn):
    """Turn a defence of the level on or off, by its number from 1, or all of them."""

    on: StrictBool
    defence: Optional[int] = Field(default=None, ge=1)


class NextIn(GameIn):
    anyway: bool = False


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

    @router.get("/guide")
    def guide(game: InstructorGame = Depends(game_for)) -> Json:
        return game.guide()

    @router.post("/defence")
    def defence(body: SwitchIn, game: InstructorGame = Depends(game_for)) -> Json:
        return game.switch(body.on, body.defence, body.game)

    @router.post("/undo")
    def undo(body: GameIn, game: InstructorGame = Depends(game_for)) -> Json:
        return game.undo(body.game)

    @router.get("/replay")
    def replay(step: int = Query(ge=0), game: InstructorGame = Depends(game_for)) -> Json:
        return game.replay(step)

    @router.post("/replay/next")
    def run_next(body: NextIn, game: InstructorGame = Depends(game_for)) -> Json:
        return game.run_next(body.anyway, body.game)

    return router, games
