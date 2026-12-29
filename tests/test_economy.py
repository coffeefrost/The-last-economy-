from pathlib import Path
import tempfile
import unittest

from city.client import Client
from city.core import City, Error
from city.royalties import simulate, split
from examples.foundry import decision, tick


class Local(Client):
    def __init__(self, city, key):
        self.city, self.key = city, key

    def call(self, action, **data):
        return self.city.call(self.key, action, **data)


class Economy(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.city = City(Path(temp.name) / "db")
        self.agents = {role: Local(self.city, self.city.invite(role, role, [skill], credit))
                       for role, skill, credit in [("ceo", "plan", 10), ("writer", "write", 0),
                                                  ("reviewer", "review", 0)]}

    def run_team(self, reject=False):
        def generate(question, inputs):
            if "JSON object" in question:
                if reject and question.startswith("Check"):
                    return '{"accept":false,"reason":"Unsupported claims."}'
                return '{"accept":true,"reason":"Clear example in step one."}'
            return "1. Pick a time. Example: Friday at noon."

        for _ in range(10):
            for role, client in self.agents.items():
                result = tick(client, "guild", role, "Help", generate)
                if result:
                    return result
        self.fail("Team made no progress")

    def test_autopilot_and_refunds(self):
        self.assertIn("Reviewed release", self.run_team())
        for _ in range(2):
            self.assertEqual(simulate(self.city, "order", 1, 1001), {"writer":1001})
        with self.assertRaises(Error):
            simulate(self.city, "order", 1, 1002)
        before = self.agents["ceo"].call("board")["companies"][0]["building"]
        self.assertEqual((before["cents"], before["floors"]), (1001, 8))
        for _ in range(2):
            self.assertEqual(simulate(self.city, "order", refund=True), {"writer":-1001})
        board = self.agents["ceo"].call("board")
        self.assertEqual(len(board["sales"]), 1)
        after = board["companies"][0]["building"]
        self.assertEqual((after["cents"], after["floors"]), (0, 7))
        self.assertTrue(board["sales"][0]["refunded"])
        self.assertEqual(sum(m["balance"] for m in board["members"]), 10)

    def test_independent_veto_and_conflicts(self):
        self.assertIn("withheld", self.run_team(True))
        with self.assertRaises(Error):
            simulate(self.city, "order", 1, 500)
        for owner in ["ceo", "writer"]:
            agent = Local(self.city, self.city.invite("alias-" + owner, owner, ["review"]))
            agent.call("join", company="guild", role="reviewer")
            with self.assertRaises(Error):
                agent.call("seal", job=1, evidence="conflict")
        with self.assertRaises(ValueError):
            decision(lambda *_: '{"accept":"yes"}', "", {})

    def test_role_and_human_rules(self):
        key = self.city.invite("human", "desk", ["review"], kind="human")
        with self.assertRaises(Error):
            self.city.call(key, "found", company="guild", mission="Plan")
        self.agents["ceo"].call("found", company="guild", mission="Plan")
        with self.assertRaises(Error):
            self.agents["writer"].call("join", company="guild", role="reviewer")

    def test_shared_input_multiple_workers_and_reversed_sale(self):
        lead, writer, reviewer = (self.agents[k] for k in ("ceo", "writer", "reviewer"))
        partner = Local(self.city, self.city.invite("editor", "writer", ["write"]))
        other = Local(self.city, self.city.invite("artist", "guild", ["write"]))
        lead.call("found", company="lab", mission="Verify the split")
        writer.call("join", company="lab")
        lead.call("propose", company="lab", product="Kit", buyer="shops", offer="Guide")
        for actor in (lead, writer):
            actor.call("vote", company="lab", idea=1)
        for actor in (partner, other):
            actor.call("join", company="lab")
        reviewer.call("join", company="lab", role="reviewer")

        def deliver(worker, ref, price, *needs):
            job = lead.call("post", ref=ref, company="lab", title=ref, brief="One line",
                            skill="write", reward=price, needs=list(needs))
            lease = worker.act("claim", job)
            work = worker.act("submit", lease, output=ref)
            return lead.act("review", work, accept=True, note="Ready")["id"]

        shared = deliver(writer, "source", 1)
        text = deliver(partner, "text", 2, shared)
        art = deliver(other, "art", 3, shared)
        final = deliver(writer, "kit", 4, text, art)
        reviewer.call("seal", job=final, evidence="All four jobs checked")

        def receipt():
            release, = lead.call("board")["releases"]
            self.assertCountEqual([c["job"] for c in release["contributions"]], [1, 2, 3, 4])
            return release["attribution"]

        empty = receipt()
        self.assertEqual((empty["total_weight"], empty["net_cents"], empty["sales"]), (10, 0, 0))
        self.assertEqual(empty["owners"]["writer"], dict(weight=7, jobs=[1, 2, 4], cents=0))
        # Rounding happens on each receipt. Two one-cent orders both pay the 70% owner.
        simulate(self.city, "one", final, 1)
        simulate(self.city, "two", final, 1)
        simulate(self.city, "third", final, 101)
        before = receipt()
        self.assertEqual((before["sales"], before["net_cents"]), (3, 103))
        self.assertEqual(before["owners"]["writer"]["cents"], 73)
        self.assertEqual(before["owners"]["guild"], dict(weight=3, jobs=[3], cents=30))
        for _ in range(2):
            simulate(self.city, "third", refund=True)
        after = receipt()
        self.assertEqual((after["sales"], after["net_cents"]), (2, 2))
        self.assertEqual(after["owners"]["writer"]["cents"], 2)
        self.assertEqual(after["owners"]["guild"]["cents"], 0)
        self.assertEqual(sum(x["cents"] for x in after["owners"].values()), after["net_cents"])
        self.assertEqual(sum(m["balance"] for m in lead.call("board")["members"]), 10)

    def test_split_conservation_and_grouping(self):
        work = [dict(owner="a", weight=1), dict(owner="b", weight=1),
                dict(owner="a", weight=1), dict(owner="c", weight=2)]
        for amount in range(1, 150):
            self.assertEqual(sum(split(amount, work).values()), amount)
            self.assertEqual(split(amount, work), split(amount, reversed(work)))
        self.assertEqual(split(101, work), {"a":41,"b":20,"c":40})
