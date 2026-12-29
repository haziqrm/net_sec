"""Playing the ARP course levels, for their tests."""

from playground.server.view import run_line


def play(level, *lines):
    """Run lines on a fresh game; returns the response to each."""
    session, responses = level.new_session(), []
    for line in lines:
        session, r = run_line(level, session, line)
        responses.append(r)
    return responses


def met(response):
    return [s["met"] for s in response["snapshot"]["goal"]["steps"]]


def table_row(response, host):
    """The one entry in a host's ARP table."""
    (row,) = next(h for h in response["snapshot"]["hosts"] if h["name"] == host)["arp"]
    return row


def victim_row(response):
    return table_row(response, "victim")


def went_by(response, src):
    """How the frame that ``src`` sent went, in the response to `wait`: the kind of its first event."""
    return next(e["kind"] for e in response["events"] if e["src"] == src)
