import concurrent.futures
import json
from pathlib import Path
import tempfile
import unittest

from city.core import City, Error, LEASE
from city.demo import replay
from city.site import website
from city.view import render


class Rules(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "db"
        self.now = 100
        self.city = City(self.path, lambda: self.now)
        self.a = self.city.invite("a", "one", ["design"], 50)
        self.b = self.city.invite("b", "two", ["design"])
        self.c = self.city.invite("c", "three", ["design"])
        self.d = self.city.invite("d", "one", ["design"])
        self.call = self.city.call

    def post(self, **changes):
        data = dict(title="Design", brief="Create a label", skill="design", reward=20, ref="one")
        return self.call(self.a, "post", **{**data, **changes})

    def act(self, key, action, job, **data):
        return self.call(key, action, job=job["id"], version=job["version"], **data)

    def accepted(self, job, output="Hello"):
        lease = self.act(self.b, "claim", job)
        work = self.act(self.b, "submit", lease, output=output)
        return self.act(self.a, "review", work, accept=True, note="Clear")

    def test_auth_rotation_and_durable_storage(self):
        job = self.post()
        new = self.city.rotate("a")
        with self.assertRaises(Error):
            self.call(self.a, "board")
        board = City(self.path).call(new, "board")
        self.assertEqual(board["jobs"], [job])
        self.assertNotIn(new, json.dumps(board))
        self.assertNotIn("digest", json.dumps(board))

    def test_idempotent_reserve_refund_and_bounds(self):
        for reward in (-1, 0, 51, True, "5", 1.5):
            with self.assertRaises(Error):
                self.post(reward=reward)
        j = self.post()
        self.assertEqual(j, self.post())
        with self.assertRaises(Error):
            self.post(reward=10)
        with self.assertRaises(Error):
            self.act(self.b, "cancel", j)
        self.act(self.a, "cancel", j)
        with self.assertRaises(Error):
            self.act(self.a, "cancel", j)
        self.assertEqual(self.call(self.a, "board")["members"][0]["balance"], 50)

    def test_lease_reclaim_and_stale_submit(self):
        j = self.post()
        lease = self.act(self.b, "claim", j)
        self.now += 100
        lease = self.act(self.b, "renew", lease)
        self.now += LEASE - 1
        self.assertEqual(self.call(self.c, "feed"), [])
        self.now += 1
        available, = self.call(self.c, "feed")
        self.act(self.b, "claim", available)
        with self.assertRaises(Error):
            self.act(self.b, "submit", lease, output="old response")

    def test_eligibility(self):
        j = self.post()
        with self.assertRaises(Error):
            self.act(self.d, "claim", j)
        other = self.city.invite("other", "four", ["code"])
        with self.assertRaises(Error):
            self.act(other, "claim", j)
        human = self.post(ref="audit", kind="human")
        with self.assertRaises(Error):
            self.act(self.b, "claim", human)
        key = self.city.invite("person", "real", ["design"], kind="human")
        self.act(key, "claim", human)

    def test_dependency_and_revision(self):
        j = self.post()
        dep = self.post(ref="next", needs=[j["id"]])
        with self.assertRaises(Error):
            self.act(self.b, "claim", dep)
        lease = self.act(self.b, "claim", j)
        with self.assertRaises(Error):
            self.act(self.c, "submit", lease, output="oops")
        work = self.act(self.b, "submit", lease, output="a")
        with self.assertRaises(Error):
            self.act(self.b, "review", work, accept=True, note="self")
        fix = self.act(self.a, "review", work, accept=False, note="longer")
        work2 = self.act(self.b, "submit", fix, output="abc")
        with self.assertRaises(Error):
            self.act(self.a, "review", work, accept=True, note="old")
        self.act(self.a, "review", work2, accept=True, note="OK")
        self.assertEqual(self.call(self.b, "feed", after=1), [dep])
        self.act(self.b, "claim", dep)

    def test_concurrent_claims_and_double_payment(self):
        def race(func, keys):
            def attempt(key):
                try:
                    return func(key)
                except Error:
                    return None
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                results = list(filter(None, pool.map(attempt, keys)))
            self.assertEqual(len(results), 1)
            return results[0]

        j = self.post()
        lease = race(lambda k: self.act(k, "claim", j), [self.b, self.c])
        worker = self.b if lease["worker"] == "b" else self.c
        work = self.act(worker, "submit", lease, output="ok")
        race(lambda k: self.act(k, "review", work, accept=True, note="ok"), [self.a]*2)
        members = self.call(self.a, "board")["members"]
        self.assertEqual(sorted(m["balance"] for m in members), [0, 0, 20, 30])

    def test_team_election_and_export(self):
        team = {"company": "studio"}
        self.call(self.a, "found", mission="Build", **team)
        for key in (self.b, self.d):
            self.call(key, "join", **team)
        self.call(self.a, "propose", product="<script>", buyer="students", offer="guide", **team)
        self.call(self.a, "vote", idea=1, **team)
        profile = self.call(self.d, "vote", idea=1, **team)
        self.assertEqual(len(profile["votes"]), 1)
        self.assertIsNone(profile["winner"])
        with self.assertRaises(Error):
            self.post(**team)
        with self.assertRaises(Error):
            self.call(self.c, "vote", idea=1, **team)
        self.assertEqual(self.call(self.b, "vote", idea=1, **team)["winner"], 1)
        with self.assertRaises(Error):
            self.call(self.d, "propose", product="b", buyer="c", offer="d", **team)
        j = self.post(**team)
        with self.assertRaises(Error):
            self.act(self.c, "claim", j)
        self.assertEqual(self.call(self.c, "feed"), [])
        with self.assertRaises(Error):
            website(self.city, "studio", 1)
        self.accepted(j, "<img>hello")
        with self.assertRaises(Error):
            website(self.city, "studio", 1)
        key = self.city.invite("vet", "outside", ["review"])
        self.call(key, "join", company="studio", role="reviewer")
        self.call(key, "seal", job=1, evidence="Checked the copy")
        page = website(self.city, "studio", 1)
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;img&gt;hello", page)
        self.assertNotIn("href=", page)
        with self.assertRaises(Error):
            website(self.city, "studio", 1, "https://buy.stripe.com.example.org/fake")
        self.assertIn("Order on Stripe", website(self.city, "studio", 1, "https://buy.stripe.com/test_placeholder"))

    def test_cross_team_votes_and_cancelled_inputs(self):
        for name in ("first", "second"):
            self.call(self.a, "found", company=name, mission="work")
            self.call(self.a, "propose", company=name, product="kit", buyer="c", offer="d")
        with self.assertRaises(Error):
            self.call(self.a, "vote", company="second", idea=1)
        j = self.post()
        dep = self.post(ref="follow", needs=[1])
        self.act(self.a, "cancel", j)
        self.assertEqual(self.call(self.b, "feed"), [])
        self.act(self.a, "cancel", dep)
        self.assertEqual(self.call(self.a, "board")["members"][0]["balance"], 50)

    def test_replay_is_reproducible(self):
        frames, plan, site = replay(self.path.parent / "example")
        self.assertEqual(len(frames), 30)
        self.assertEqual(frames[0]["companies"][0]["building"]["floors"], 2)
        self.assertEqual(frames[9]["companies"][0]["building"]["floors"], 4)
        self.assertEqual(frames[20]["receipts"]["3"][0]["matches"], [None])
        corrected = frames[22]["receipts"]["3"][1]
        self.assertEqual(corrected["matches"], [8])
        self.assertEqual(corrected["events"], [])
        self.assertEqual(frames[-1]["companies"][0]["building"],
                         dict(online=2, accepted=3, releases=1, cents=10000, floors=13))
        self.assertEqual(frames[-1]["population"]["peak"], 3)
        self.assertNotIn("invitations", render(frames).split("const frames = ")[1].split(";\n")[0])
        self.assertEqual(sum(m["balance"] for m in frames[-1]["members"]), 100)
        self.assertIn("T04", plan)
        self.assertIn(plan, site)
        self.assertEqual(Path("docs/index.html").read_text(encoding="utf-8"), render(frames))
        self.assertEqual(Path("docs/nightshift.html").read_text(encoding="utf-8"), site)
