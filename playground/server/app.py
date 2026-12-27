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
from playground.logging.store import EventLog, is_student_number, valid_participant
from playground.server.common import REPLACED, UNKNOWN_LEVEL, CommandIn, session_token
from playground.server.instructor import instructor_routes, switched_on
from playground.server.sessions import Sessions
from playground.server.view import build_example, run_line, snapshot
from playground.shell.session import Session

NO_EXAMPLE = "This level has no worked example."
NO_HINT = "No more hints for that step."
BAD_PARTICIPANT = "A participant code is 4 to 10 capital letters and digits."
STUDENT_NUMBER = "That looks like a student number. Please use the code you were given."
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"

# Shown at / when the frontend has not been built yet.
BUILD_NEEDED = """<!doctype html><meta charset="utf-8"><title>Build the frontend</title>
<p>The page has not been built yet. In the project folder run:</p>
<pre>cd frontend
npm ci
npm run build</pre>
<p>then reload this page. See the README, "Run the demo".</p>"""


class ResetIn(BaseModel):
    """Start a level again (ARP Level 1 by default).

    ``reason`` is for the event log: the level was opened, its introduction ended and
    play begins (the clock starts again), or the player asked to restart it.
    """

    level: str = Field(default="arp-1", max_length=40)
    reason: Literal["open", "begin", "restart"] = "open"


class HintIn(BaseModel):
    """Ask for the next hint for a goal step, counted from 1."""

    step: int = Field(ge=1)
    game: Optional[int] = None


class SessionIn(BaseModel):
    """The participant code typed on the start screen."""

    participant: str = Field(max_length=40)


class EventIn(BaseModel):
    """Something only the page knows about, for the event log."""

    type: Literal["tour_open", "briefing_open", "summary_open"]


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
        # Hints opened in this game, in order, as {step, level}, both from 1.
        self.hints_used: List[Dict[str, int]] = []
        # Which game this is: a new number on every reset.
        self.number = 1
        self.token = token
        self.participant: Optional[str] = None
        self.log = log
        self.now = now
        # Goal steps met in this game, and whether it was won, so each is logged once.
        self.met: Set[int] = set()
        self.completed = False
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
        # The steps can be met in any order, so the last one listed is not the end by itself.
        if goal["met"] and not self.completed:
            self.completed = True
            self.record("level_complete", seconds=round(self.now() - self.started, 1),
                        commands=self.commands, hints=self.hints,
                        **({"bonus": self.session.bonus} if self.level.bonus else {}))

    def check(self, game: Optional[int]) -> None:
        """Refuse a request made for a game that has since been replaced."""
        if game is not None and game != self.number:
            raise HTTPException(status_code=409, detail=REPLACED)

    def reset(self, level_id: Optional[str] = None, reason: str = "open") -> Dict[str, Any]:
        level = self.levels.get(self.level.id if level_id is None else level_id)
        if level is None:
            raise HTTPException(status_code=422, detail=UNKNOWN_LEVEL)
        with self.lock:
            self.level = level
            self.session = self.level.new_session()
            self.hints_used = []
            self.met = set()
            self.completed = False
            self.number += 1
            if reason == "restart":
                self.record("level_reset")
            else:
                self._start_counting()
                if reason == "open":
                    self.record("level_start")
            return self._with_ids(snapshot(self.session, self.level))

    def _with_ids(self, snap: Dict[str, Any]) -> Dict[str, Any]:
        return {"snapshot": snap, "game": self.number, "level": self.level.id}

    def state(self) -> Dict[str, Any]:
        with self.lock:
            return self._with_ids(snapshot(self.session, self.level))

    def command(self, line: str, game: Optional[int] = None) -> Dict[str, Any]:
        with self.lock:
            self.check(game)
            before = self.session.network.monitor
            self.session, response = run_line(self.level, self.session, line)
            if response["status"] != "empty":
                self.commands += 1
                self.record("command", line=line, status=response["status"],
                            outcome=[e["kind"] for e in response["events"]])
                if any(e["kind"] == "forwarding" for e in response["events"]):
                    self.record("forward_toggle", value="on" if response["snapshot"]["forwarding"] else "off")
                if before is not None:
                    for alarm in self.session.network.monitor.alarms[len(before.alarms):]:
                        self.record("monitor_alarm", ip=alarm.ip, kind=alarm.kind)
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

    def example(self) -> Dict[str, Any]:
        """The worked example's frames, at any time, if the level has one.

        It runs on a copy of its own: the live game is not changed.
        """
        if not self.level.walkthrough:
            raise HTTPException(status_code=404, detail=NO_EXAMPLE)
        with self.lock:
            self.record("example_open")
        return build_example(self.level)


def create_app(level: Level = ARP_LEVEL_1, dist_dir: Path = FRONTEND_DIST,
               log: Optional[EventLog] = None, profile: Optional[str] = None,
               modules: Tuple[Module, ...] = MODULES, instructor: Optional[bool] = None) -> FastAPI:
    """The app. ``profile`` (default: the PLAYGROUND_PROFILE setting) limits the levels offered.

    ``instructor`` (default: the PLAYGROUND_INSTRUCTOR setting) adds the routes for a lecturer.
    """
    profile = profile or os.environ.get("PLAYGROUND_PROFILE") or FULL
    modules = offered(profile, modules)
    instructor = switched_on(profile, instructor)
    app = FastAPI(title="Security playground", docs_url=None, redoc_url=None, openapi_url=None)
    log = log or EventLog()
    sessions = Sessions(lambda token: Game(level, playable(modules), token, log))
    app.state.sessions = sessions

    def checked(participant: str) -> str:
        if is_student_number(participant):
            raise HTTPException(status_code=422, detail=STUDENT_NUMBER)
        if not valid_participant(participant):
            raise HTTPException(status_code=422, detail=BAD_PARTICIPANT)
        return participant

    def game_for(x_session: str = Header(default=""), x_participant: str = Header(default="")) -> Game:
        session_token(x_session)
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
        return {**levels_json(modules), **({"instructor": True} if instructor else {})}

    @app.post("/api/reset")
    def reset(body: Optional[ResetIn] = None, game: Game = Depends(game_for)) -> Dict[str, Any]:
        return game.reset(body.level, body.reason) if body else game.reset()

    @app.get("/api/state")
    def state(game: Game = Depends(game_for)) -> Dict[str, Any]:
        return game.state()

    @app.post("/api/command")
    def command(body: CommandIn, game: Game = Depends(game_for)) -> Dict[str, Any]:
        return game.command(body.line, body.game)

    @app.post("/api/hint")
    def hint(body: HintIn, game: Game = Depends(game_for)) -> Dict[str, Any]:
        return game.hint(body.step, body.game)

    @app.post("/api/example")
    def example(game: Game = Depends(game_for)) -> Dict[str, Any]:
        return game.example()

    if instructor:
        router, app.state.instructor_sessions = instructor_routes(modules)
        app.include_router(router)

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
