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
from city.worker import Assignment, run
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

        lead.act("review", out, accept=True, note="Input used")
        self.reconnect(lead, writer)

    def reconnect(self, lead, writer):
        original = lead.call("post", title="Return", skill="write", reward=9, ref="resume",
                             brief="Continue after interruption", needs=[1])
        old = []

        def first(packet, save):
            self.assertEqual(packet["inputs"], {"1": "HI"})
            self.assertEqual(writer.call("population")["online"], 1)
            old.append(packet["job"])
            save("draft kept across processes")
            raise RuntimeError("Simulated interruption")

        with self.assertRaisesRegex(RuntimeError, "interruption"):
            run(writer, {"write": first})
        self.assertEqual(lead.call("population")["online"], 0)
        self.assertNotIn("draft kept", json.dumps(lead.call("board")))
        resumed = Client(self.b, writer.url.geturl())

        def second(packet, save):
            self.assertEqual(packet["reason"], "resume")
            self.assertEqual(packet["job"]["id"], original["id"])
            self.assertEqual(packet["checkpoint"]["note"], "draft kept across processes")
            self.assertNotIn(self.b, json.dumps(packet))
            with self.assertRaises(Error):
                writer.act("submit", old[0], output="late")
            save("revised")
            return "One accepted delivery"

        self.assertEqual(run(resumed, {"write": second}), 1)
        self.assertEqual(lead.call("status")["reviews"], [original["id"]])
        completed = lead.call("board")["jobs"][-1]
        self.assertEqual(completed["output"], "One accepted delivery")
        lead.act("review", completed, accept=True, note="Verified")
        self.assertEqual(run(writer, {"write": first}), 0)
        self.assertEqual(lead.call("board")["members"][1]["balance"], 19)

    def test_worker_stops_on_uncertain_lease(self):
        from unittest.mock import Mock
        client = Mock()
        client.call.side_effect = OSError("Connection interrupted")
        work = Assignment(client, {"job": {"id": 1, "version": 2}})
        work.stopped = Mock()
        work.stopped.wait.return_value = False
        work.maintain()
        with self.assertRaises(OSError):
            work.update("submit", output="late")
        client.act.assert_not_called()

    def test_unsupported_board_never_gets_a_claim(self):
        from unittest.mock import Mock
        client = Mock()
        client.call.return_value = {"protocol": "v1", "actions": {"dispatch": {}}}
        with self.assertRaises(ValueError):
            run(client, {"write": lambda *_: "hello"})
        client.call.assert_called_once_with("capabilities")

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
