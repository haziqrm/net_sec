"""FastAPI wrapper around one in-memory shell session for ARP Level 1.

Plain HTTP, one session shared by whoever opens the page, nothing stored on disk.
Run with ``python -m playground.server`` (binds to 127.0.0.1 only).
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from playground.levels.arp_level1 import ARP_LEVEL_1, Level
from playground.server.view import build_replay, run_line, snapshot
from playground.shell.session import Session

MAX_LINE = 200
STATIC_DIR = Path(__file__).resolve().parent / "static"


class CommandIn(BaseModel):
    line: str = Field(max_length=MAX_LINE)


class Game:
    """The single live session. A lock keeps concurrent requests from interleaving."""

    def __init__(self, level: Level) -> None:
        self.level = level
        self.lock = threading.Lock()
        self.session: Session = level.new_session()

    def reset(self) -> Dict[str, Any]:
        with self.lock:
            self.session = self.level.new_session()
            return {"snapshot": snapshot(self.session, self.level)}

    def state(self) -> Dict[str, Any]:
        with self.lock:
            return {"snapshot": snapshot(self.session, self.level)}

    def command(self, line: str) -> Dict[str, Any]:
        with self.lock:
            self.session, response = run_line(self.level, self.session, line)
            return response

    def replay(self) -> Dict[str, Any]:
        """Replay against the defended network. The live session is not changed."""
        with self.lock:
            history = self.session.history
        return build_replay(self.level, history)


def create_app(level: Level = ARP_LEVEL_1) -> FastAPI:
    app = FastAPI(title="Security playground", docs_url=None, redoc_url=None, openapi_url=None)
    game = Game(level)
    app.state.game = game

    @app.post("/api/reset")
    def reset() -> Dict[str, Any]:
        return game.reset()

    @app.get("/api/state")
    def state() -> Dict[str, Any]:
        return game.state()

    @app.post("/api/command")
    def command(body: CommandIn) -> Dict[str, Any]:
        return game.command(body.line)

    @app.post("/api/replay")
    def replay() -> Dict[str, Any]:
        return game.replay()

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


app = create_app()
