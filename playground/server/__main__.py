"""Entry point: ``python -m playground.server [--port N]``. Serves on 127.0.0.1 only.

The UI checks (tools/capture.py) use their own server on port 8002, so they never
get in the way of anyone playing on the default port.
"""

from __future__ import annotations

import argparse

import uvicorn

HOST = "127.0.0.1"
PORT = 8000
CHECKS_PORT = 8002


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the browser demo on 127.0.0.1.")
    parser.add_argument("--port", type=int, default=PORT, help=f"port (default {PORT}; the UI checks use {CHECKS_PORT})")
    args = parser.parse_args()
    uvicorn.run("playground.server.app:app", host=HOST, port=args.port, access_log=False)


if __name__ == "__main__":
    main()
