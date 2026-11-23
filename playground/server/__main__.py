"""Entry point: ``python -m playground.server``. Serves on 127.0.0.1 only."""

from __future__ import annotations

import uvicorn

HOST = "127.0.0.1"
PORT = 8000


def main() -> None:
    uvicorn.run("playground.server.app:app", host=HOST, port=PORT, access_log=False)


if __name__ == "__main__":
    main()
