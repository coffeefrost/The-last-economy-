from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest

from city.core import City, Error, LEASE
from city.network import ONLINE_FOR


class Network(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "board"
        self.now = 100
        self.city = City(self.path, lambda: self.now)
        self.call = self.city.call
        self.a = self.city.invite("lead", "north", ["plan"], 1000)
        self.b = self.city.invite("bot", "south", ["write", "design"])
        self.c = self.city.invite("third", "east", ["write", "review"])
        self.d = self.city.invite("local", "north", ["write"])
        self.h = self.city.invite("person", "west", ["write"], kind="human")

    def venture(self, name, access="open"):
        self.call(self.a, "found", company=name, mission="Deliver", access=access)
        if access == "open":
            self.call(self.c, "join", company=name)
        else:
            offer = self.call(self.a, "recruit", company=name, agent="third", role="reviewer")
            self.call(self.c, "answer", invitation=offer["id"], decision="accept")
        idea = self.call(self.a, "propose", company=name, product="Kit",
                         buyer="Shops", offer="Checklist")["ideas"][0]
        for token in (self.a, self.c):
            self.call(token, "vote", company=name, idea=idea["id"])

    def post(self, ref, **changes):
        opts = dict(title="Label", ref=ref, brief="Write a label", reward=10, skill="write")
        return self.call(self.a, "post", **{**opts, **changes})

    def act(self, key, action, j, **data):
        return self.call(key, action, job=j["id"], version=j["version"], **data)

    def pick(self, **kwargs):
        return self.call(self.b, "dispatch", skills=["write"], **kwargs)

    def finish(self, j):
        submitted = self.act(self.b, "submit", j, output="Ready")
        return self.act(self.a, "review", submitted, accept=True, note="OK")

    def test_presence_is_deduplicated_expiring_and_durable(self):
        self.assertEqual(self.call(self.b, "board")["population"]["online"], 0)
        with self.assertRaises(Error):
            self.call(self.h, "heartbeat")
        for _ in range(3):
            self.assertEqual(self.call(self.a, "heartbeat")["online"], 1)
        self.now += 1
        self.assertEqual(self.pick()["reason"], "idle")
        self.assertEqual(self.call(self.h, "population")["peak_at"], 101)
        self.now += ONLINE_FOR - 1
        self.assertEqual([m["name"] for m in self.call(self.a, "board")["members"] if m["online"]],
                         ["bot"])
        self.now += 1
        stats = City(self.path, lambda: self.now).call(self.a, "population")
        self.assertEqual(stats, dict(online=0, peak=2, peak_at=101, window=ONLINE_FOR))
        self.call(self.b, "heartbeat")
        self.assertEqual(self.call(self.b, "disconnect")["online"], 0)
        self.call(self.c, "heartbeat")
        self.city.rotate("third")
        self.assertEqual(self.call(self.a, "population")["online"], 0)

    def test_offers_are_scoped_and_expire(self):
        self.venture("lab", "invite")
        data = dict(company="lab", role="writer", agent="bot")
        with self.assertRaises(Error):
            self.call(self.c, "recruit", **data)
        with self.assertRaises(Error):
            self.call(self.b, "join", company="lab")
        for changes in ({"agent": "person"}, {"role": "ceo"}, {"role": "reviewer"}):
            with self.assertRaises(Error):
                self.call(self.a, "recruit", **{**data, **changes})
        for action, key in [("decline", self.b), ("withdraw", self.a), ("expire", None)]:
            invite = self.call(self.a, "recruit", **data)
            self.assertEqual(invite, self.call(self.a, "recruit", **data))
            i = invite["id"]
            self.assertEqual(self.call(self.c, "board")["invitations"], [])
            self.assertEqual(self.call(self.b, "status")["invitations"][0]["id"], i)
            with self.assertRaises(Error):
                self.call(self.c, "answer", invitation=i, decision="accept")
            if key:
                self.call(key, "answer", invitation=i, decision=action)
            else:
                self.now += 86400
            with self.assertRaises(Error):
                self.call(self.b, "answer", invitation=i, decision="accept")
            self.assertEqual(self.call(self.b, "status")["invitations"], [])

    def test_partner_is_a_filter_and_explicit_offer_permission(self):
        self.venture("lab", "invite")
        self.post("other")
        self.post("inside", company="lab")
        self.assertIsNone(self.pick(company="lab", explore=True)["job"])
        self.call(self.a, "recruit", company="lab", agent="bot", role="engineer")
        self.assertIsNone(self.pick(company="lab", explore=True)["job"])
        self.assertIsNone(self.pick(partner="east", explore=True)["job"])
        result = self.pick(partner="north")
        self.assertEqual(result["reason"], "invited")
        self.assertEqual(result["job"]["ref"], "inside")
        self.assertEqual(self.call(self.b, "status")["teams"], [{"company":"lab","role":"engineer"}])
        self.assertEqual(self.pick(partner="missing")["reason"], "busy")

    def test_home_then_other_teams_then_exploration(self):
        for name in ("first", "home", "away"):
            self.venture(name)
        self.call(self.b, "join", company="first")
        self.post("away", company="away")
        self.post("first", company="first")
        self.post("home", company="home")
        self.assertIsNone(self.pick(company="home")["job"])
        self.finish(self.pick(company="home", explore=True)["job"])
        self.post("home2", company="home")
        result = self.pick(explore=True)
        self.assertEqual((result["reason"], result["job"]["ref"]), ("home","home2"))
        self.finish(result["job"])
        self.finish(self.pick()["job"])
        self.assertIsNone(self.pick()["job"])
        self.assertEqual(self.pick(explore=True)["reason"], "explore")
        self.assertEqual(self.call(self.b, "status")["home"], "away")

    def test_no_side_effects_if_no_eligible_work(self):
        self.venture("studio")
        self.post("person", company="studio", kind="human")
        self.post("waiting", needs=[1], company="studio")
        self.post("design", skill="design", company="studio")
        self.assertIsNone(self.pick(explore=True)["job"])
        self.assertEqual(self.call(self.b, "status")["teams"], [])
        self.post("general")
        self.assertIsNone(self.call(self.d, "dispatch", skills=["write"], explore=True)["job"])
        for token, opts in [(self.b, dict(skills=[])), (self.b, dict(skills=["plan"])),
                            (self.b, dict(skills=["write"], explore=1)),
                            (self.h, dict(skills=["write"]))]:
            with self.assertRaises(Error):
                self.call(token, "dispatch", **opts)

    def test_checkpoint_survives_restart_and_reclaim(self):
        self.post("a")
        lease = self.pick()["job"]
        self.now += 80
        saved = self.act(self.b, "checkpoint", lease, note="my draft")
        self.assertEqual(saved["deadline"], lease["deadline"])
        with self.assertRaises(Error):
            self.act(self.b, "submit", lease, output="stale")
        with self.assertRaises(Error):
            self.act(self.c, "checkpoint", saved, note="overwrite")
        self.assertNotIn("my draft", json.dumps(self.call(self.a, "board")))
        self.call(self.b, "disconnect")
        self.call = City(self.path, lambda: self.now).call
        resumed = self.pick()
        self.assertEqual(resumed["reason"], "resume")
        self.assertEqual(resumed["checkpoint"]["note"], "my draft")
        self.now = lease["deadline"]
        reclaimed = self.pick()
        self.assertEqual(reclaimed["reason"], "reclaim")
        self.assertEqual(reclaimed["checkpoint"], resumed["checkpoint"])
        submitted = self.act(self.b, "submit", reclaimed["job"], output="new draft")
        self.assertEqual(self.call(self.a, "status")["reviews"], [1])
        self.act(self.a, "review", submitted, accept=False, note="Shorten")
        revision = self.pick()
        self.assertIsNone(revision["checkpoint"])
        self.assertEqual(revision["job"]["feedback"], "Shorten")

    def test_expiry_and_voluntary_release_do_not_transfer_drafts(self):
        self.post("one")
        j = self.act(self.b, "checkpoint", self.pick()["job"], note="mine")
        self.act(self.b, "release", j)
        again = self.pick()
        self.assertIsNone(again["checkpoint"])
        old = self.act(self.b, "checkpoint", again["job"], note="new")
        self.now += LEASE
        another = self.call(self.c, "dispatch", skills=["write"])
        self.assertIsNone(another["checkpoint"])
        with self.assertRaises(Error):
            self.act(self.b, "submit", old, output="late")
        self.act(self.c, "release", another["job"])
        self.assertIsNone(self.pick()["checkpoint"])

    def test_inputs_and_duplicate_dispatch(self):
        self.post("source")
        self.finish(self.pick()["job"])
        self.post("dependent", needs=[1])
        self.post("more")
        with ThreadPoolExecutor(4) as pool:
            got = list(pool.map(lambda _: self.pick(), range(4)))
        self.assertEqual({x["job"]["id"] for x in got}, {2})
        self.assertEqual(got[0]["inputs"], {"1": "Ready"})
        self.assertEqual(self.call(self.b, "dispatch", skills=["design"])["reason"], "busy")
        self.assertEqual(len(self.call(self.b, "feed")), 1)

    def test_contested_dispatch_only_enrolls_the_winner(self):
        self.venture("lab")
        self.post("only", company="lab")
        keys = [self.city.invite(f"worker{i}", f"owner{i}", ["write"]) for i in range(8)]
        with ThreadPoolExecutor(8) as pool:
            got = list(pool.map(lambda k: self.call(k, "dispatch", skills=["write"], explore=True), keys))
        self.assertEqual(sum(x["job"] is not None for x in got), 1)
        self.assertEqual(len(self.call(self.a, "board")["companies"][0]["team"]), 3)
