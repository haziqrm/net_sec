"""The event log: written only with a participant code, private, and exported as CSV."""

import csv
import json
import re
import sqlite3

import pytest

from playground.logging.__main__ import main
from playground.levels.registry import playable
from playground.logging.store import COLUMNS, EventLog
from playground.server.app import STUDENT_NUMBER, Game, create_app
from tests.classic import CLASSIC as LEVEL
from tests.client import new_client

SPOOF = "arpspoof -t 10.0.0.5 --mac aa:aa:aa:aa:aa:09 10.0.0.1"
TOKEN = "session-token-for-tests"


@pytest.fixture
def log(tmp_path):
    return EventLog(tmp_path / "data" / "events.db")


@pytest.fixture
def app(log):
    return create_app(LEVEL, log=log)


def with_code(app, code="P001", **kwargs):
    client = new_client(app, TOKEN, **kwargs)
    client.headers["X-Participant"] = code
    return client


def events(log, **kwargs):
    """[(event, level, payload)] in the order they were written."""
    return [(row[4], row[3], json.loads(row[5])) for row in log.rows(**kwargs)]


def play(client):
    """Everything that is logged, once."""
    client.post("/api/reset", json={"level": "arp-1"})
    client.post("/api/event", json={"type": "tour_open"})
    client.post("/api/reset", json={"level": "arp-1", "reason": "begin"})
    for line in ("nmap", "   ", SPOOF):
        client.post("/api/command", json={"line": line})
    client.post("/api/hint", json={"step": 2})
    client.post("/api/example")
    client.post("/api/reset", json={"level": "arp-1", "reason": "restart"})
    for line in (SPOOF, "wait", "wait"):
        client.post("/api/command", json={"line": line})


def test_nothing_is_written_without_a_code(app, log):
    play(new_client(app))
    assert not log.path.exists()


def test_events_are_written_in_order_with_a_code(app, log):
    play(with_code(app))
    rows = events(log)
    seconds = rows[-2][2].pop("seconds")
    assert isinstance(seconds, float) and 0 <= seconds < 60
    assert rows == [
        ("session_start", None, {}),
        ("level_start", "arp-1", {}),
        ("tour_open", "arp-1", {}),
        ("command", "arp-1", {"line": "nmap", "status": "unknown", "outcome": []}),
        ("command", "arp-1", {"line": SPOOF, "status": "ok", "outcome": ["sent", "accepted"]}),
        ("goal_step_met", "arp-1", {"step": 1}),
        ("hint_open", "arp-1", {"step": 2, "hint": 1}),
        ("example_open", "arp-1", {}),
        ("level_reset", "arp-1", {}),
        ("command", "arp-1", {"line": SPOOF, "status": "ok", "outcome": ["sent", "accepted"]}),
        ("goal_step_met", "arp-1", {"step": 1}),
        ("command", "arp-1", {"line": "wait", "status": "ok", "outcome": ["intercepted"]}),
        ("goal_step_met", "arp-1", {"step": 2}),
        # Counted since the level was started, across the reset.
        ("level_complete", "arp-1", {"commands": 4, "hints": 1}),
        ("command", "arp-1", {"line": "wait", "status": "ok", "outcome": ["intercepted"]}),
    ]
    for timestamp, participant, session, *_ in log.rows():
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", timestamp)
        assert (participant, session) == ("P001", TOKEN)


def test_the_course_events_are_written(log):
    client = with_code(create_app(log=log))
    client.post("/api/reset", json={"level": "arp-3"})
    client.post("/api/event", json={"type": "briefing_open"})
    for line in ("arp-reply --to 10.0.0.5 --claim 10.0.0.1", "forward off", "forward", "forward on"):
        client.post("/api/command", json={"line": line})
    client.post("/api/event", json={"type": "summary_open"})
    assert events(log)[1:] == [
        ("level_start", "arp-3", {}),
        ("briefing_open", "arp-3", {}),
        ("command", "arp-3", {"line": "arp-reply --to 10.0.0.5 --claim 10.0.0.1", "status": "ok",
                              "outcome": ["sent", "rejected"]}),
        ("command", "arp-3", {"line": "forward off", "status": "ok", "outcome": ["forwarding"]}),
        ("forward_toggle", "arp-3", {"value": "off"}),
        ("command", "arp-3", {"line": "forward", "status": "usage", "outcome": []}),
        ("command", "arp-3", {"line": "forward on", "status": "ok", "outcome": ["forwarding"]}),
        ("forward_toggle", "arp-3", {"value": "on"}),
        ("summary_open", "arp-3", {}),
    ]


def test_the_last_step_alone_does_not_complete_the_level(log):
    client = with_code(create_app(log=log))
    client.post("/api/reset", json={"level": "arp-2"})
    for line in ("arp-reply --to 10.0.0.5 --claim 10.0.0.1", "forward off", "wait"):
        snap = client.post("/api/command", json={"line": line}).json()["snapshot"]
    assert [s["met"] for s in snap["goal"]["steps"]] == [False, True]
    assert snap["goal"]["met"] is False and snap["summary"] is None
    assert "level_complete" not in [e for e, _, _ in events(log)]


@pytest.mark.parametrize("level_id", sorted(playable()))
def test_the_solution_logs_one_completion_when_the_player_is_told(log, tmp_path, level_id):
    client = with_code(create_app(log=log))
    client.post("/api/reset", json={"level": level_id})
    for line in (*playable()[level_id].solution, "wait"):  # and once more after winning
        snap = client.post("/api/command", json={"line": line}).json()["snapshot"]
        rows = [e for e, _, _ in events(log)].count("level_complete")
        assert rows == int(snap["goal"]["met"]) == int(snap["summary"] is not None), line
    assert rows == 1
    out = tmp_path / "events.csv"
    main(["export", "--out", str(out), "--db", str(log.path)])
    with open(out, newline="", encoding="utf-8") as f:
        assert [row["event"] for row in csv.DictReader(f)].count("level_complete") == 1


def test_a_level_is_complete_only_when_every_step_is_met(log):
    client = with_code(create_app(log=log))
    client.post("/api/reset", json={"level": "arp-2"})

    def play_lines(*lines):
        for line in lines:
            client.post("/api/command", json={"line": line})
        return [(e, p.get("step")) for e, _, p in events(log) if e in ("goal_step_met", "level_complete")]

    # The last step first: the connection is cut before any reply is captured.
    early = play_lines("arp-reply --to 10.0.0.5 --claim 10.0.0.1", "forward off", "wait")
    assert early == [("goal_step_met", 2)]
    won = play_lines("arp-reply --to 10.0.0.1 --claim 10.0.0.5", "forward on", "wait", "wait")
    assert won == [("goal_step_met", 2), ("goal_step_met", 1), ("level_complete", None)]
    assert [p["commands"] for e, _, p in events(log) if e == "level_complete"] == [6]
    # A new game can be completed again.
    client.post("/api/reset", json={"level": "arp-2", "reason": "restart"})
    again = play_lines("arp-reply --to 10.0.0.1 --claim 10.0.0.5", "wait", "forward off", "wait")
    assert again[3:] == [("goal_step_met", 1), ("goal_step_met", 2), ("level_complete", None)]


def test_seconds_run_from_the_start_of_the_level(log):
    clock = [100.0]
    game = Game(LEVEL, token=TOKEN, log=log, now=lambda: clock[0])
    game.join("P001")
    game.reset(reason="open")
    clock[0] += 50  # reading the scenario card
    game.reset(reason="begin")
    clock[0] += 30
    game.reset(reason="restart")
    clock[0] += 12.5
    game.command(SPOOF)
    game.command("wait")
    assert events(log)[-1] == ("level_complete", "arp-1", {"seconds": 42.5, "commands": 2, "hints": 0})


def test_no_row_says_anything_about_the_person_or_their_machine(app, log):
    client = with_code(app, client=("203.0.113.77", 50000))
    client.headers.update({"User-Agent": "Tell-Tale/1.0", "X-Forwarded-For": "198.51.100.23",
                           "Referer": "http://lab-pc-14.example/", "Host": "lab-pc-14.example"})
    play(client)
    stored = log.path.read_bytes()
    for private in (b"203.0.113.77", b"198.51.100.23", b"Tell-Tale", b"lab-pc-14"):
        assert private not in stored
    # The only addresses are the simulated network's, in the commands the player typed.
    for row in log.rows():
        if row[4] == "command":
            row = (*row[:5], "")
        assert not re.search(r"\d+\.\d+\.\d+\.\d+", " ".join(map(str, row)))


@pytest.mark.parametrize("code", ["", "ABC", "ABCDEFGHIJK", "p001", "P 01", "P-001", "P001\n", "PÉ01", "٣٣٣٣"])
def test_an_invalid_code_is_rejected(app, log, code):
    client = new_client(app)
    assert client.post("/api/session", json={"participant": code}).status_code == 422
    with pytest.raises(ValueError):
        log.write(code, TOKEN, None, "session_start", {})
    assert not log.path.exists()


def test_an_invalid_code_in_the_header_is_refused_too(app, log):
    assert with_code(app, "p001").get("/api/state").status_code == 422
    assert not log.path.exists()


@pytest.mark.parametrize("code", ["S1234567", "s1234567", "S0000000"])
def test_a_student_number_is_refused_and_not_repeated(app, log, code):
    client = new_client(app, TOKEN)
    typed = client.post("/api/session", json={"participant": code})
    client.headers["X-Participant"] = code  # and from a page that sends it anyway
    seen = [typed, client.get("/api/state"), client.post("/api/reset", json={"level": "arp-1"}),
            client.post("/api/command", json={"line": "help"}), client.post("/api/event", json={"type": "tour_open"})]
    for r in seen:
        assert (r.status_code, r.json()) == (422, {"detail": STUDENT_NUMBER})
        assert code[1:] not in r.text and code[1:] not in str(r.headers)
    with pytest.raises(ValueError) as refused:
        log.write(code, TOKEN, None, "session_start", {})
    assert code[1:] not in str(refused.value)
    assert not log.path.exists()
    assert STUDENT_NUMBER == "That looks like a student number. Please use the code you were given."


# The last seven are close to a student number: too short, too long, or not an S and digits.
@pytest.mark.parametrize("code", ["P001", "ABCD", "ABCDEFGHIJ", "2026", "0123456789", "S123456", "S12345678",
                                  "S123456789", "1234567", "SS123456", "S123456A", "P1234567"])
def test_a_valid_code_starts_a_session_once(app, log, code):
    client = new_client(app, TOKEN)
    assert client.post("/api/session", json={"participant": code}).json() == {"participant": code}
    client.headers["X-Participant"] = code
    client.get("/api/state")
    assert events(log) == [("session_start", None, {})]


def test_only_known_page_events_are_accepted(app, log):
    assert with_code(app).post("/api/event", json={"type": "level_complete"}).status_code == 422


def test_a_log_that_cannot_be_written_does_not_stop_the_game(tmp_path, capsys):
    (tmp_path / "data").write_text("a file where the folder should be")
    client = with_code(create_app(LEVEL, log=EventLog(tmp_path / "data" / "events.db")))
    assert client.post("/api/command", json={"line": "help"}).status_code == 200
    assert "could not record a command event" in capsys.readouterr().err


# ----- export --------------------------------------------------------------

def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.reader(f))


def test_export_has_the_expected_columns_and_rows(app, log, tmp_path):
    play(with_code(app))
    out = tmp_path / "exports" / "events.csv"
    main(["export", "--out", str(out), "--db", str(log.path)])
    header, *rows = read_csv(out)
    assert header == list(COLUMNS) == ["timestamp", "participant", "session", "level", "event", "payload"]
    assert len(rows) == 15 and json.loads(rows[4][5]) == {"line": SPOOF, "status": "ok", "outcome": ["sent", "accepted"]}


def test_export_can_be_limited_to_one_participant(log, tmp_path):
    for code in ("P001", "P002", "P001"):
        log.write(code, TOKEN, "arp-1", "tour_open", {})
    out = tmp_path / "one.csv"
    main(["export", "--out", str(out), "--participant", "P001", "--db", str(log.path)])
    assert [row[1] for row in read_csv(out)[1:]] == ["P001", "P001"]


def test_what_an_older_log_has_under_a_student_number_can_still_be_exported(log, tmp_path):
    log.write("P001", TOKEN, None, "session_start", {})
    with sqlite3.connect(log.path) as db:
        db.execute("UPDATE events SET participant = 'S1234567'")
    db.close()
    out = tmp_path / "one.csv"
    main(["export", "--out", str(out), "--participant", "S1234567", "--db", str(log.path)])
    assert [row[1] for row in read_csv(out)[1:]] == ["S1234567"]


def test_export_without_a_log_says_so_and_makes_nothing(tmp_path, capsys):
    with pytest.raises(SystemExit):
        main(["export", "--out", str(tmp_path / "x.csv"), "--db", str(tmp_path / "none.db")])
    assert "no event log" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []
