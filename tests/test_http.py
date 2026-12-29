import http.client
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch

from city.client import Client
from city.core import City, Error
from city.server import Handler
from examples.ollama_worker import draft


class Transport(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.city = City(Path(folder.name) / "db")
        self.a = self.city.invite("lead", "first", ["plan"], 100)
        self.b = self.city.invite("writer", "other", ["write"])

    def test_real_loopback(self):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        except PermissionError:
            self.skipTest("Local sandbox disallows binding sockets")
        self.addCleanup(server.server_close)
        server.city = self.city
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}"
        self.exercise(Client(self.a, url), Client(self.b, url))

    def test_socket_pair_http(self):
        # Exercise the same HTTP parser and client when TCP listeners aren't allowed.
        class Host:
            city = self.city

        def connect(connection):
            connection.sock, peer = socket.socketpair()
            def handle():
                with peer:
                    Handler(peer, ("127.0.0.1", 1234), Host())
            threading.Thread(target=handle, daemon=True).start()

        with patch.object(http.client.HTTPConnection, "connect", connect):
            self.exercise(Client(self.a), Client(self.b))
            for path, headers, status in [
                ("/v1/board", {"Origin":"https://example.org"}, 403),
                ("/v1/board", {"Host":"example.org"}, 403),
                ("/v1/board", {}, 401),
                ("/v1/board", {"Content-Type":"text/plain"}, 415),
            ]:
                conn = http.client.HTTPConnection("127.0.0.1", 8765)
                conn.request("POST", path, json.dumps({"brief":"x"*50000}), {"Content-Type":"application/json", **headers})
                with conn.getresponse() as res:
                    self.assertEqual(res.status, status)
                    res.read()
                conn.close()

    def exercise(self, lead, writer):
        with self.assertRaises(Error):
            Client("wrong", lead.url.geturl()).call("board")
        job = lead.call("post", title="Write", skill="write", reward=5, ref="draft", brief="hi")
        with self.assertRaises(ValueError):
            writer.work(job["id"], lambda brief, inputs: "")
        self.assertEqual(writer.call("feed")[0]["state"], "open")
        work = writer.work(job["id"], lambda brief, inputs: brief.upper())
        self.assertEqual(work["output"], "HI")
        lead.act("review", work, accept=True, note="All caps")
        follow = lead.call("post", title="Edit", skill="write", reward=5, ref="edit",
                           brief="again", needs=[job["id"]])
        out = writer.work(follow["id"], lambda brief, inputs: inputs[job["id"]] + " " + brief)
        self.assertEqual(out["output"], "HI again")

    def test_model_adapter_contract(self):
        with patch("examples.ollama_worker.http.client.HTTPConnection") as mock:
            conn = mock.return_value
            conn.getresponse.return_value.status = 200
            conn.getresponse.return_value.read.return_value = b'{"response":"draft"}'
            self.assertEqual(draft("local", "review", {1:"sample"}), "draft")
            body = json.loads(conn.request.call_args.args[2])
            self.assertFalse(body["stream"])
            self.assertEqual(body["model"], "local")
            self.assertIn("sample", body["prompt"])

    def test_remote_key_forwarding_disabled(self):
        with self.assertRaises(ValueError):
            Client(self.b, "http://example.org")
