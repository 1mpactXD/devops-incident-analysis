"""Small HTTP service for a reproducible incident-analysis exercise."""

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from orders import VERSION, lookup
PORT = int(os.environ.get("PORT", "8080"))
BIND_HOST = os.environ.get("BIND_HOST", "0.0.0.0")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        started = time.perf_counter()
        path = urlparse(self.path).path

        if path == "/health":
            self._send(200, {"status": "ok"})
        elif path.startswith("/api/orders/"):
            try:
                status, body = lookup(path.split("/")[-1])
            except (TypeError, KeyError) as exc:
                print(json.dumps({"exception": repr(exc), "path": path}), flush=True)
                status, body = 500, {"error": "internal_server_error"}
            self._send(status, body)
        else:
            self._send(404, {"error": "route_not_found"})

        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        print(json.dumps({
            "method": "GET",
            "path": path,
            "status": self._last_status,
            "duration_ms": elapsed_ms,
        }), flush=True)

    def _send(self, status, body):
        payload = json.dumps(body).encode("utf-8")
        self._last_status = status
        self.send_response(status)
        self.send_header("X-Version", VERSION)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, _format, *_args):
        # Keep output as one structured JSON record per request.
        pass


class ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


if __name__ == "__main__":
    server = ReusableHTTPServer((BIND_HOST, PORT), Handler)
    print(json.dumps({"event": "service_started", "version": VERSION}), flush=True)
    server.serve_forever()
