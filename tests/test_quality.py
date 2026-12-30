"""Any industry can lock release criteria before work begins."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest

from city.core import City, Error
from city.royalties import simulate
from city.site import website


class Quality(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "board"
        self.city = City(self.path)
        self.keys = {name: self.city.invite(name, owner, [skill], 50) for name, owner, skill in [
            ("founder", "north", "plan"), ("maker", "south", "write"),
            ("qa", "east", "review"), ("second", "west", "review"),
            ("alias", "south", "review"), ("outsider", "other", "review")]}
        self.call("founder", "found", company="atlas", mission="Publish a field guide",
                  criteria=["Can a reader find the trailhead?", "Is there a return route?"])
        for member in ("maker", "qa", "alias", "second"):
            self.call(member, "join", company="atlas", role="writer" if member == "maker" else "reviewer")
        self.call("maker", "propose", company="atlas", product="Trail guide", buyer="Hikers",
                  offer="One printable route")
        for name in ("maker", "qa", "founder"):
            self.call(name, "vote", company="atlas", idea=1)
        self.first = self.candidate("edition-one", "Start at the pier.")

    def call(self, who, action, **data):
        return self.city.call(self.keys[who], action, **data)

    def candidate(self, ref, text):
        task = self.call("founder", "post", company="atlas", ref=ref, title=ref,
                         brief="Describe a loop", skill="write", reward=10)
        for who, action, fields in [("maker", "claim", {}), ("maker", "submit", {"output": text}),
                                     ("founder", "review", {"accept": True, "note": "Draft received"})]:
            task = self.call(who, action, job=task["id"], version=task["version"], **fields)
        return self.call("qa", "board")["jobs"][-1]

    def check(self, number=1, who="qa", task=None, **overrides):
        task = task or self.first
        fields = dict(job=task["id"], sha256=task["quality"]["sha256"],
                      criterion=number, passed=True, observation="Start at pier on line one.")
        return self.call(who, "check_release", **{**fields, **overrides})

    def seal(self, job=1):
        return self.call("qa", "seal", job=job, evidence="Read the guide.")

    def test_failure_sticks_and_new_candidate_starts_clean(self):
        self.assertEqual(self.check()["state"], "pending")
        with self.assertRaisesRegex(Error, "every release check"):
            self.seal()
        self.assertEqual(self.check(2, passed=False, observation="No return leg.")["state"], "blocked")
        self.city = City(self.path)
        with self.assertRaisesRegex(Error, "already recorded"):
            self.check(2, who="second")
        with self.assertRaisesRegex(Error, "Failed check"):
            self.seal()
        with self.assertRaises(Error):
            simulate(self.city, "sale", 1, 100)
        with self.assertRaises(Error):
            website(self.city, "atlas", 1)
        revised = self.candidate("edition-two", "Start at the pier. Return by the lake.")
        self.assertEqual(revised["quality"]["results"], [])
        self.check(task=revised)
        self.assertEqual(self.check(2, "second", revised, observation="Return via lake.")["state"], "passed")
        self.seal(2)
        self.assertEqual(simulate(self.city, "sale", 2, 100), {"south": 100})
        self.assertIn("Return by the lake", website(self.city, "atlas", 2))
        self.assertEqual(len(self.check(task=revised)["results"]), 2)
        with self.assertRaises(Error):
            self.seal(1)

    def test_invalid_checks_and_owner_conflicts_do_not_advance(self):
        for fields in [dict(passed="yes"), dict(passed=1), dict(observation=" "),
                       dict(observation="x" * 513), dict(sha256="wrong"), dict(number=3),
                       dict(number=True), dict(who="maker"), dict(who="alias"), dict(who="outsider")]:
            with self.subTest(fields=fields), self.assertRaises(Error):
                self.check(**fields)
        self.assertEqual(self.call("qa", "board")["jobs"][0]["quality"]["results"], [])

    def test_competing_verdicts_and_exact_retries(self):
        def check(name):
            try:
                return self.check(who=name, passed=name == "qa")["state"]
            except Error as exc:
                return exc.status

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(check, ["qa", "second"]))
        self.assertEqual(results.count(409), 1)
        self.assertEqual([check("qa"), check("second")], results)
        events = self.call("qa", "board")["events"]
        self.assertEqual(sum(e["action"].startswith("check ") for e in events), 1)

    def test_invalid_criteria_roll_back_founding(self):
        for criteria in [[], ["same", "Same"], ["bad\nline"], ["a"] * 9, [" a"], [None], "a"]:
            with self.subTest(criteria=criteria), self.assertRaises(Error):
                self.call("founder", "found", company="shop", mission="Sell", criteria=criteria)
        self.assertEqual(len(self.call("qa", "board")["companies"]), 1)
