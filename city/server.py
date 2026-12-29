"""Private development server. Do not bind to a public network."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sqlite3

from .core import Error, require
from .view import render


class CityServer(ThreadingHTTPServer):
    # Reconnecting workers can arrive in a burst before the accept loop catches up.
    # This is a pending connection queue, not a worker limit.
    request_queue_size = max(128, ThreadingHTTPServer.request_queue_size)


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, *args):
        # Never log request paths, payloads, or credentials.
        pass

    def reply(self, status, body, mime="application/json"):
        if mime == "application/json":
            body = json.dumps(body)
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; connect-src 'self'; style-src 'unsafe-inline'; "
                         "script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; "
                         "frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def trusted_host(self):
        host = self.headers.get("Host", "")
        port = host.removeprefix("127.0.0.1:")
        return (host.startswith("127.0.0.1:") and port.isascii() and port.isdigit()
                and self.headers.get("Origin", "http://" + host) == "http://" + host)

    def do_GET(self):
        if not self.trusted_host() or self.path != "/":
            return self.reply(404, {"error": "Open the printed loopback URL"})
        self.reply(200, render(), "text/html")

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            require(0 < length <= 204800, "Invalid request size", 413)
            # Drain bounded bodies before rejecting a request. Closing a socket
            # while the client is still sending can hide the JSON error.
            body = self.rfile.read(length)
            require(len(body) == length, "Incomplete body")
            require(self.trusted_host(), "Use the loopback URL", 403)
            require(self.path.startswith("/v1/"), "Unknown path", 404)
            require(self.headers.get_content_type() == "application/json", "Send JSON", 415)
            auth = self.headers.get("Authorization", "")
            require(auth.startswith("Bearer "), "Key required", 401)
            data = json.loads(body.decode())
            require(type(data) is dict and not {"action", "token"}.intersection(data),
                    "Expected an object with action fields")
            result = self.server.city.call(auth[7:], self.path[4:], **data)
        except Error as exc:
            return self.reply(exc.status, {"error": str(exc)})
        except (ValueError, RecursionError):
            return self.reply(400, {"error": "Invalid request"})
        except sqlite3.Error:
            return self.reply(503, {"error": "Storage unavailable. Check the board before retrying."})
        self.reply(200, result)


def serve(city, port):
    with CityServer(("127.0.0.1", port), Handler) as server:
        server.city = city
        print(f"Private city • http://127.0.0.1:{server.server_port} • Ctrl+C to stop", flush=True)
        server.serve_forever()
