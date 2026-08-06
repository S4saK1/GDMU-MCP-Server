"""AcademicCopilot desktop launcher.

Starts the local API/static server and opens the browser dashboard.
Used by the Windows installer (RC-5); no Docker required.
"""

from __future__ import annotations
import http.server
import socketserver
import threading
import webbrowser
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PORT = 8787


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, fmt, *args):
        print(f"[ade] {self.address_string()} - {fmt % args}")


def main() -> int:
    os_ = socketserver.TCPServer
    with os_(("127.0.0.1", PORT), Handler) as httpd:
        print(f"ADE running at http://127.0.0.1:{PORT}")
        print(f"  Playground: http://127.0.0.1:{PORT}/playground/index.html")
        print(f"  Benchmark : http://127.0.0.1:{PORT}/benchmark/index.html")
        webbrowser.open(f"http://127.0.0.1:{PORT}/playground/index.html")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nADE stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
