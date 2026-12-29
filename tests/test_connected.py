from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from tempfile import TemporaryDirectory
import json
import sqlite3
import unittest
from unittest.mock import patch

from city.client import Client
from city.core import City, Error
from city.server import CityServer
from examples.connected import benchmark, timing


class Connected(unittest.TestCase):
    def test_one_team_and_multiple_teams_use_identical_work(self):
        self.assertGreaterEqual(CityServer.request_queue_size, 128)
        with TemporaryDirectory() as folder, patch.dict("os.environ", {
                "CITY_HOME": folder, "CITY_KEY": "unused-test-value",
                "CITY_URL": "http://example.invalid"}):
            for teams in (1, 2):
                with self.subTest(teams=teams):
                    try:
                        result = benchmark(4, teams)
                    except PermissionError:
                        self.skipTest("Sandbox disallows loopback sockets")
                    self.assertTrue(result["ok"], result)
                    self.assertEqual(result["requests"], 46)
                    self.assertEqual(result["recovered"], {"resume": 2, "reclaim": 2})
                    self.assertEqual(result["phases"]["stale_submit"]["outcomes"], {"409": 4})
                    self.assertEqual(result["audit"]["accepted"], 4)
                    self.assertEqual(result["audit"]["final_credits"], 40)
                    self.assertEqual(result["audit"]["held"], 0)
                    self.assertEqual(result["audit"]["online"], 0)
                    self.assertNotIn("unused-test-value", json.dumps(result))
                    self.assertEqual(list(Path(folder).iterdir()), [])

    def test_failed_phase_stops_and_reports_balances(self):
        with patch.object(Client, "call", side_effect=TimeoutError):
            try:
                result = benchmark(2, 1, 5, sqlite_only=True)
            except PermissionError:
                self.skipTest("Sandbox disallows loopback sockets")
        self.assertFalse(result["ok"])
        self.assertEqual(result["failures"], {"TimeoutError": 2})
        self.assertEqual(result["stopped_at"], "heartbeat")
        self.assertEqual(result["audit"]["jobs"], 0)
        self.assertEqual(result["audit"]["final_credits"], 20)
        self.assertEqual(result["audit"]["held"], 0)

    def test_local_queue_wait_is_bounded(self):
        with TemporaryDirectory() as folder:
            city = City(Path(folder) / "board")
            with patch.object(city, "_transaction_lock") as gate:
                gate.acquire.return_value = False
                with self.assertRaises(sqlite3.OperationalError):
                    with city.transaction():
                        self.fail("Transaction started after timeout")
                gate.acquire.assert_called_once_with(timeout=10)
                gate.release.assert_not_called()

    def test_two_server_instances_still_pay_only_once(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "shared"
            left, right = City(path), City(path)
            lead = left.invite("lead", "north", ["write"], 10)
            worker = left.invite("worker", "south", ["write"])
            job = left.call(lead, "post", ref="one", title="Line", brief="Write one line",
                            skill="write", reward=10)
            lease = right.call(worker, "claim", job=job["id"], version=job["version"])
            work = right.call(worker, "submit", job=job["id"], version=lease["version"], output="Done")
            start = Barrier(2, timeout=10)

            def approve(city):
                start.wait()
                try:
                    return city.call(lead, "review", job=job["id"], version=work["version"],
                                     accept=True, note="Verified")["state"]
                except Error as exc:
                    return exc.status

            with ThreadPoolExecutor(2) as pool:
                self.assertCountEqual(pool.map(approve, [left, right]), ["accepted", 409])
            board = right.call(lead, "board")
            self.assertEqual([m["balance"] for m in board["members"]], [0, 10])
            self.assertEqual(sum(e["action"] == "accepted" for e in board["events"]), 1)

    def test_limits_and_nearest_rank(self):
        for n, companies, backlog in [(1, 1, None), (101, 1, None), (8, 3, None),
                                      (8, 8, None), (4, 1, 0), (4, 1, 129)]:
            with self.assertRaises(ValueError):
                benchmark(n, companies, backlog)
        self.assertEqual(timing([i / 1000 for i in range(100, 0, -1)]),
                         dict(p50=50, p95=95, p99=99, p100=100))
