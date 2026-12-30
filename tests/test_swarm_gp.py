import json
import unittest
from unittest.mock import patch

from examples import swarm_gp


class SwarmGP(unittest.TestCase):
    def test_sealed_game_and_receipt(self):
        game = swarm_gp.run()
        self.assertEqual(game, swarm_gp.run())
        self.assertEqual(game["reviewer"], "vale")
        self.assertIn("1600 ms", game["checks"][1])
        self.assertEqual(len(game["race"]["track"]), 12)
        self.assertEqual(game["cents"], 1000)
        self.assertEqual(game["shares"], {"studio": 250, "circuit": 300, "wave": 100, "motion": 350})
        self.assertEqual(sum(game["shares"].values()), game["cents"])
        self.assertEqual([c["agent"] for c in game["credits"]], ["swarmy", "loom", "pico", "lark"])
        self.assertEqual(len(game["credits"][1]["reviews"]), 2)
        self.assertNotIn("digest", json.dumps(game))

    def test_accepted_route_changes_playable_release(self):
        with patch.object(swarm_gp, "TRACK", [0, 1, 0, -1] * 3):
            self.assertEqual(swarm_gp.run()["race"]["track"], swarm_gp.TRACK)

    def test_bad_revision_cannot_ship(self):
        for bad in [[0] * 11, [1] * 12, [0] * 11 + [False], [0] * 10 + [-1, 1], [0] * 11 + [2]]:
            with self.subTest(bad=bad), patch.object(swarm_gp, "TRACK", bad):
                with self.assertRaises(ValueError):
                    swarm_gp.run()

    def test_unreachable_gates_cannot_ship(self):
        with patch.dict(swarm_gp.PHYSICS, lane_ms=1600):
            with self.assertRaisesRegex(ValueError, "switch lanes"):
                swarm_gp.run()
