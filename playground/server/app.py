"""FastAPI wrapper around the levels: one in-memory game per browser session.

Plain HTTP. Every request about a game carries the page's session token in the
``X-Session`` header, and each token has a game of its own (see sessions.py).
Each reset starts a new game with a new number. The page sends that number with its
commands, so a page whose game was replaced (by a copy of the tab, or because the
session was dropped) is told so (409) instead of silently carrying on in another game.

A page with a participant code sends it too, in ``X-Participant``, and what that session
does is then written to the event log (playground/logging). Without a code nothing is
logged. Nothing else about the request is ever looked at or stored.
Run with ``python -m playground.server`` (binds to 127.0.0.1 only).

The page itself is the React app in ``frontend/``. Build it once with
``npm ci && npm run build`` in that folder; this server then serves ``frontend/dist``.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional, Set, Tuple

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from playground.levels.arp_level1 import ARP_LEVEL_1
from playground.levels.level import Level
from playground.levels.registry import FULL, MODULES, Module, levels_json, offered, playable
from playground.logging.store import EventLog, valid_participant
from playground.server.sessions import Sessions, valid_token
from playground.server.view import build_example, build_replay, goal_json, run_line, snapshot
from playground.shell.session import Session

MAX_LINE = 200
NO_SESSION = "This page has no session. Reload it to start one."
NOT_DONE = "Finish the level first: this replay shows the winning commands."
NO_EXAMPLE = "This level has no worked example."
NO_HINT = "No more hints for that step."
BAD_PARTICIPANT = "A participant code is 4 to 10 capital letters and digits."
UNKNOWN_LEVEL = "No such level, or it is not available yet."
REPLACED = ("This game was restarted from another tab or window, so this page is out of date. "
            "Press Reset to start again here.")
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"

# Shown at / when the frontend has not been built yet.
BUILD_NEEDED = """<!doctype html><meta charset="utf-8"><title>Build the frontend</title>
<p>The page has not been built yet. In the project folder run:</p>
<pre>cd frontend
npm ci
npm run build</pre>
<p>then reload this page. See the README, "Run the demo".</p>"""


class CommandIn(BaseModel):
    line: str = Field(max_length=MAX_LINE)
    game: Optional[int] = None  # the game the page is showing; checked when given


class ResetIn(BaseModel):
    """Start a level again (ARP Level 1 by default), optionally with its defence on.

    ``reason`` is for the event log: the level was opened, its introduction ended and
    play begins (the clock starts again), or the player asked to restart it.
    """

    defence: bool = False
    level: str = Field(default="arp-1", max_length=40)
    reason: Literal["open", "begin", "restart"] = "open"


class ReplayIn(BaseModel):
    """Which walkthrough to play: the defended replay (default) or the worked example."""

    mode: Literal["defended", "example"] = "defended"
    game: Optional[int] = None


class HintIn(BaseModel):
    """Ask for the next hint for a goal step, counted from 1."""

    step: int = Field(ge=1)
    game: Optional[int] = None


class SessionIn(BaseModel):
    """The participant code typed on the start screen."""

    participant: str = Field(max_length=40)


class EventIn(BaseModel):
    """Something only the page knows about, for the event log."""

    type: Literal["tour_open"]


class Game:
    """One session's live game. A lock keeps concurrent requests from interleaving.

    ``levels`` are the levels a reset may start, by id; the game plays whichever was
    reset last (``level`` at first).
    """

    def __init__(self, level: Level, levels: Optional[Dict[str, Level]] = None, token: str = "",
                 log: Optional[EventLog] = None, now: Callable[[], float] = time.monotonic) -> None:
        self.level = level
        self.levels = {**(levels or {}), level.id: level}
        self.lock = threading.Lock()
        self.session: Session = level.new_session()
        # Whether the live game was started with the level's defence applied.
        self.defence = False
        # Hints opened in this game, in order, as {step, level}, both from 1.
        self.hints_used: List[Dict[str, int]] = []
        # Which game this is: a new number on every reset.
        self.number = 1
        self.token = token
        self.participant: Optional[str] = None
        self.log = log
        self.now = now
        # Goal steps met in this game, so each is logged once.
        self.met: Set[int] = set()
        self._start_counting()

    def _start_counting(self) -> None:
        """Time, commands and hints since the level was started; a restart keeps counting."""
        self.started = self.now()
        self.commands = 0
        self.hints = 0

    def join(self, participant: Optional[str]) -> None:
        """Use this code (or none) for the event log from now on."""
        with self.lock:
            if participant == self.participant:
                return
            self.participant = participant
            self.record("session_start", level=False)

    def record(self, event: str, level: bool = True, **payload: Any) -> None:
        if self.participant and self.log:
            self.log.write(self.participant, self.token, self.level.id if level else None, event, payload)

    def record_progress(self, goal: Dict[str, Any]) -> None:
        """Log goal steps met for the first time in this game, and the level's completion."""
        for i, step in enumerate(goal["steps"], start=1):
            if step["met"] and i not in self.met:
                self.met.add(i)
                self.record("goal_step_met", step=i)
                if i == len(goal["steps"]):
                    self.record("level_complete", seconds=round(self.now() - self.started, 1),
                                commands=self.commands, hints=self.hints)

    def check(self, game: Optional[int]) -> None:
        """Refuse a request made for a game that has since been replaced."""
        if game is not None and game != self.number:
            raise HTTPException(status_code=409, detail=REPLACED)

    def reset(self, defence: bool = False, level_id: Optional[str] = None,
              reason: str = "open") -> Dict[str, Any]:
        level = self.levels.get(self.level.id if level_id is None else level_id)
        if level is None:
            raise HTTPException(status_code=422, detail=UNKNOWN_LEVEL)
        with self.lock:
            self.level = level
            self.defence = defence
            self.session = self.level.new_session(defence=defence)
            self.hints_used = []
            self.met = set()
            self.number += 1
            if reason == "restart":
                self.record("level_reset", defence=defence)
            else:
                self._start_counting()
                if reason == "open":
                    self.record("level_start", defence=defence)
            return self._with_ids(snapshot(self.session, self.level, defence=defence))

    def _with_ids(self, snap: Dict[str, Any]) -> Dict[str, Any]:
        return {"snapshot": snap, "game": self.number, "level": self.level.id}

    def state(self) -> Dict[str, Any]:
        with self.lock:
            return self._with_ids(snapshot(self.session, self.level, defence=self.defence))

    def command(self, line: str, game: Optional[int] = None) -> Dict[str, Any]:
        with self.lock:
            self.check(game)
            self.session, response = run_line(self.level, self.session, line, defence=self.defence)
            if response["status"] != "empty":
                self.commands += 1
                self.record("command", line=line, status=response["status"])
                self.record_progress(response["snapshot"]["goal"])
            return response

    def hint(self, step: int, game: Optional[int] = None) -> Dict[str, Any]:
        """The next hint for goal step ``step``, which is recorded as used.

        Hints come in order, one at a time; there is no way to ask for a later one.
        """
        with self.lock:
            self.check(game)
            steps = self.level.goal_steps
            hints = steps[step - 1].hints if step <= len(steps) else ()
            level = sum(1 for h in self.hints_used if h["step"] == step) + 1
            if level > len(hints):
                raise HTTPException(status_code=422, detail=NO_HINT)
            self.hints_used.append({"step": step, "level": level})
            self.hints += 1
            self.record("hint_open", step=step, hint=level)
            return {"step": step, "level": level, "total": len(hints), "text": hints[level - 1]}

    def replay(self, mode: str = "defended", game: Optional[int] = None) -> Dict[str, Any]:
        """Frames for the walkthrough player. The live session is not changed.

        ``defended`` re-runs the winning lines against the defended network, so it is
        refused until this game has been won. ``example`` plays the level's worked
        example on an undefended copy, at any time, if the level has one.
        """
        if mode == "example":
            if not self.level.walkthrough:
                raise HTTPException(status_code=404, detail=NO_EXAMPLE)
            with self.lock:
                self.record("example_open")
            return build_example(self.level)
        with self.lock:
            self.check(game)
            if not goal_json(self.session.network, self.level)["met"]:
                raise HTTPException(status_code=403, detail=NOT_DONE)
            history = self.session.history
        return build_replay(self.level, history)


def create_app(level: Level = ARP_LEVEL_1, dist_dir: Path = FRONTEND_DIST,
               log: Optional[EventLog] = None, profile: Optional[str] = None,
               modules: Tuple[Module, ...] = MODULES) -> FastAPI:
    """The app. ``profile`` (default: the PLAYGROUND_PROFILE setting) limits the levels offered."""
    modules = offered(profile or os.environ.get("PLAYGROUND_PROFILE") or FULL, modules)
    app = FastAPI(title="Security playground", docs_url=None, redoc_url=None, openapi_url=None)
    log = log or EventLog()
    sessions = Sessions(lambda token: Game(level, playable(modules), token, log))
    app.state.sessions = sessions

    def checked(participant: str) -> str:
        if not valid_participant(participant):
            raise HTTPException(status_code=422, detail=BAD_PARTICIPANT)
        return participant

    def game_for(x_session: str = Header(default=""), x_participant: str = Header(default="")) -> Game:
        if not valid_token(x_session):
            raise HTTPException(status_code=400, detail=NO_SESSION)
        code = checked(x_participant) if x_participant else None
        game = sessions.get(x_session)
        game.join(code)
        return game

    @app.post("/api/session")
    def session(body: SessionIn, x_session: str = Header(default="")) -> Dict[str, Any]:
        """Check a participant code and attach it to this session."""
        code = checked(body.participant)
        game_for(x_session, code)
        return {"participant": code}

    @app.post("/api/event")
    def event(body: EventIn, game: Game = Depends(game_for)) -> Dict[str, Any]:
        with game.lock:
            game.record(body.type)
        return {}

    @app.get("/api/levels")
    def levels() -> Dict[str, Any]:
        return levels_json(modules)

    @app.post("/api/reset")
    def reset(body: Optional[ResetIn] = None, game: Game = Depends(game_for)) -> Dict[str, Any]:
        return game.reset(body.defence, body.level, body.reason) if body else game.reset()

    @app.get("/api/state")
    def state(game: Game = Depends(game_for)) -> Dict[str, Any]:
        return game.state()

    @app.post("/api/command")
    def command(body: CommandIn, game: Game = Depends(game_for)) -> Dict[str, Any]:
        return game.command(body.line, body.game)

    @app.post("/api/hint")
    def hint(body: HintIn, game: Game = Depends(game_for)) -> Dict[str, Any]:
        return game.hint(body.step, body.game)

    @app.post("/api/replay")
    def replay(body: Optional[ReplayIn] = None, game: Game = Depends(game_for)) -> Dict[str, Any]:
        return game.replay(body.mode if body else "defended", body.game if body else None)

    index_html = dist_dir / "index.html"

    @app.get("/", include_in_schema=False, response_model=None)
    def index() -> FileResponse | HTMLResponse:
        if index_html.is_file():
            return FileResponse(index_html)
        return HTMLResponse(BUILD_NEEDED, status_code=503)

    # Built JS/CSS (hashed file names). check_dir=False: the server starts before a build.
    app.mount("/assets", StaticFiles(directory=dist_dir / "assets", check_dir=False), name="assets")
    return app


app = create_app()
