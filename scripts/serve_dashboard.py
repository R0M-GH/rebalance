#!/usr/bin/env python3
"""Serve the local dashboard over HTTP (fetch works; file:// does not)."""

from __future__ import annotations

import argparse
import http.server
import socketserver
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIR = ROOT / "output" / "notify"


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve rebalance dashboard locally.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()

    directory = args.dir.resolve()
    if not (directory / "index.html").exists():
        raise SystemExit(
            f"No dashboard at {directory / 'index.html'}. "
            "Run: python -m rebalance.main_notify --once"
        )

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(directory), **kw)

    url = f"http://127.0.0.1:{args.port}/index.html"
    print(f"Serving {directory}")
    print(f"Open {url}")
    if not args.no_open:
        webbrowser.open(url)

    with socketserver.TCPServer(("127.0.0.1", args.port), Handler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()
