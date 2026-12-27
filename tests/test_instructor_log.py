"""Instructor Mode writes nothing to the event log, whatever is played and whatever the page sends."""

import pytest

from playground.logging.store import EventLog
from playground.server.app import create_app
from tests.client import new_client
from tests.lecturer import BASE, LEVELS, ROUTES, Lecturer, play_everything

TOKEN = "session-token-for-tests"


def asked(teacher):
    """The instructor routes this lecturer has used."""
    return {(r.request.method, r.request.url.path.removeprefix(BASE)) for r in teacher.seen}


@pytest.mark.parametrize("code", ["P001", "not a code"])
def test_no_log_is_ever_created(tmp_path, code):
    log = EventLog(tmp_path / "data" / "events.db")
    t = Lecturer(create_app(log=log, instructor=True, profile="full"))
    t.client.headers["X-Participant"] = code
    for level_id in LEVELS:
        play_everything(t, level_id)
    assert asked(t) == ROUTES
    assert not log.path.exists() and list(tmp_path.iterdir()) == []


def test_an_existing_log_gets_no_new_row(tmp_path):
    log = EventLog(tmp_path / "events.db")
    app = create_app(log=log, instructor=True, profile="full")
    student = new_client(app, TOKEN)
    student.headers["X-Participant"] = "P001"
    student.post("/api/reset", json={"level": "arp-1"})
    before, size = list(log.rows()), log.path.stat().st_size
    assert before  # so the log was really written
    t = Lecturer(app, token=TOKEN)
    t.client.headers["X-Participant"] = "P001"
    for level_id in LEVELS:
        play_everything(t, level_id)
    assert list(log.rows()) == before and log.path.stat().st_size == size
