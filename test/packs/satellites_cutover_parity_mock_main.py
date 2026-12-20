"""Tiny mock MAIN for the satellites cutover parity E2E.

Serves /livez on 127.0.0.1:<port> with a phase-driven version:
  phase A -> "0.32.108-mock" (mismatch vs the standalone's own 0.32.109 => stale)
  phase B -> "0.32.109"      (match => non-stale)
Phase is read from <phase_file> on every request so the harness can flip it.
"""
import http.server
import json
import os
import sys

PHASE_FILE = sys.argv[1]
PORT = int(sys.argv[2])
MATCH_VERSION = sys.argv[3]
MISMATCH_VERSION = "0.32.108-mock"


def _phase() -> str:
    try:
        return open(PHASE_FILE).read().strip().upper()
    except (OSError, ValueError):
        return "A"


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?")[0] != "/livez":
            self.send_response(404)
            self.end_headers()
            return
        phase = _phase()
        version = MATCH_VERSION if phase == "B" else MISMATCH_VERSION
        body = json.dumps({"status": "ok", "version": version}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args, **kwargs):  # quiet
        return


def main() -> None:
    http.server.ThreadingHTTPServer.allow_reuse_address = True
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), _Handler)
    srv.serve_forever()


if __name__ == "__main__":
    main()
