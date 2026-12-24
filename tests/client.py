"""A test client that is one browser session, as the page is."""

import secrets

from fastapi.testclient import TestClient

from playground.server.app import create_app


def new_client(app=None, token=None, **kwargs):
    """A client with a session token of its own, on ``app`` (a new one by default)."""
    return TestClient(app or create_app(), headers={"X-Session": token or secrets.token_hex(16)}, **kwargs)
