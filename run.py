"""Start the one-server local app and open the browser."""
from __future__ import annotations

import threading
import webbrowser

import uvicorn

from backend.config import api_host, api_port
from backend.main import app


def main() -> None:
    url = f"http://{api_host()}:{api_port()}"
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=api_host(), port=api_port(), log_level="warning")


if __name__ == "__main__":
    main()
