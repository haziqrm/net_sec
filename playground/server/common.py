"""What the student's and the lecturer's routes share: how a request is written and refused."""

from __future__ import annotations

from typing import Optional

from fastapi import Header, HTTPException
from pydantic import BaseModel, Field

from playground.server.sessions import valid_token

MAX_LINE = 200
NO_SESSION = "This page has no session. Reload it to start one."
UNKNOWN_LEVEL = "No such level, or it is not available yet."
REPLACED = ("This game was restarted from another tab or window, so this page is out of date. "
            "Press Reset to start again here.")


class CommandIn(BaseModel):
    line: str = Field(max_length=MAX_LINE)
    game: Optional[int] = None  # the game the page is showing; checked when given


def session_token(x_session: str = Header(default="")) -> str:
    """The token of the page's session, or a refusal if it has none."""
    if not valid_token(x_session):
        raise HTTPException(status_code=400, detail=NO_SESSION)
    return x_session
