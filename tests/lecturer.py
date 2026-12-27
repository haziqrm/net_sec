"""A test client that is a lecturer's page, on a server with Instructor Mode on."""

from playground.levels.registry import playable
from playground.server.app import create_app
from tests.client import new_client

BASE = "/api/instructor"
LEVELS = playable()
ROUTES = {
    ("GET", "/levels"), ("GET", "/state"), ("POST", "/command"), ("POST", "/reset"),
    ("GET", "/guide"), ("POST", "/defence"), ("POST", "/undo"), ("GET", "/replay"), ("POST", "/replay/next"),
}


class Lecturer:
    """Asks the instructor routes and keeps every response in ``seen``."""

    def __init__(self, app=None, **kwargs):
        self.app = app or create_app(instructor=True, profile="full")
        self.client = new_client(self.app, **kwargs)
        self.seen = []

    def ask(self, method, path, status=200, **kwargs):
        r = self.client.request(method, BASE + path, **kwargs)
        self.seen.append(r)
        assert r.status_code == status, (path, r.text)
        return r.json()

    def get(self, path, **params):
        return self.ask("GET", path, params=params)

    def post(self, path, status=200, **body):
        return self.ask("POST", path, status, json=body)

    def open(self, level):
        return self.post("/reset", level=level)

    def run(self, *lines):
        for line in lines:
            r = self.post("/command", line=line)
        return r

    @property
    def game(self):
        """The game itself, on the server."""
        return self.app.state.instructor_sessions.get(self.client.headers["X-Session"])


def play_everything(teacher, level_id):
    """Every instructor route, on one level."""
    level = LEVELS[level_id]
    teacher.get("/levels")
    teacher.open(level_id)
    for on in (True, False):  # as it is, then without its defences
        teacher.post("/defence", 200 if level.defences else 422, on=on)
        teacher.get("/guide")
        for step in range(len(level.solution) + 1):
            teacher.get("/replay", step=step)
        for _ in level.solution:
            teacher.post("/replay/next", anyway=True)
        teacher.run("explain")
        teacher.post("/undo")
    teacher.open(level_id)
    teacher.run(*LEVELS[level_id].solution, "explain", "nonsense", "   ")
    teacher.get("/state")
    teacher.get("/state", reveal=True)
    teacher.post("/reset")
