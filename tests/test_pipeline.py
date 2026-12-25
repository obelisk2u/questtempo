"""Small integration tests with no game install or network."""

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from optimizer import drops, forecast, neighborhood, rolling
from optimizer.__main__ import EXAMPLE, digest, main, replay_policy
from optimizer.calibrate import shared_pace
from optimizer.inputs import DEFAULT, actions, override, profile, world
from optimizer.model import read
from optimizer.navigation import Navigation
from optimizer.observations import read_recording, reconstruct
from optimizer.robust import evaluate
from optimizer.sequential import compare, fit


class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.out = Path(temp.name)
        cls.cfg = profile()
        with contextlib.redirect_stdout(io.StringIO()):
            main(["demo", "--out", temp.name, "--worlds", "5", "--repeats", "2"])
        cls.route = read(cls.out / "route.json")
        cls.policy = actions(cls.route["policy"])

    def test_end_to_end(self):
        self.assertTrue(self.route["synthetic"])
        self.assertEqual(self.route["target"], 4)
        self.assertGreater(len(self.route["cards"]), 0)
        observed = read(self.out / "replay.json")
        self.assertEqual(observed["level"], 4)
        self.assertAlmostEqual(sum(observed["time"].values()), observed["seconds"])
        self.assertEqual(observed, replay_policy(self.cfg, self.route, self.out, 2718))
        fitted = read(self.out / "fit.json")
        self.assertEqual(fitted["events"], 19)
        self.assertAlmostEqual(fitted["patch"]["dropRates"]["2.1"], 7 / 13)
        adjusted = override(self.cfg, fitted["patch"])
        self.assertEqual(digest(adjusted), read(self.out / "calibrated" / "route.json")["model"])
        with self.assertRaisesRegex(ValueError, "Profile differs"):
            replay_policy(adjusted, self.route, self.out, 2718)
        benchmark = read(self.out / "benchmark.json")
        self.assertEqual(set(benchmark["results"]), {"beam", "nearest", "greedy"})
        self.assertEqual(benchmark["seed"], 102718)
        self.assertTrue((self.out / "benchmark.md").is_file())

    def test_inputs_follow_the_bundle(self):
        clone = self.out / "copy"
        shutil.copytree(DEFAULT.parent, clone)
        self.assertEqual(digest(profile(clone / "profile.json")), digest(self.cfg))
        data = read(clone / "catalog.json")
        data["quests"]["1"]["requires"] = [1]
        path = clone / "cycle.json"
        path.write_text(json.dumps(data))
        other = read(DEFAULT)
        other["catalogFile"] = path.name
        (clone / "invalid.json").write_text(json.dumps(other))
        with self.assertRaisesRegex(ValueError, "prerequisite"):
            profile(clone / "invalid.json")

    def test_censored_loot_never_becomes_a_miss(self):
        path = self.out / "incomplete.lua"
        path.write_text(
            EXAMPLE.read_text().replace("completeWindow=true", "completeWindow=false", 1)
        )
        sample = reconstruct(read_recording(path), {}, cfg=self.cfg)
        fitted = fit(sample, self.cfg)
        self.assertNotIn("dropRates", fitted["patch"])
        self.assertEqual(fitted["proposals"]["dropRates"]["2.1"]["counts"]["miss"], 1)

    def test_stopping_time(self):
        self.assertAlmostEqual(drops.expected(12, ((8, 0.5),)), 16.19140625)
        self.assertAlmostEqual(drops.expected(0, ((1, 0.5), (1, 0.5))), 8 / 3)

    def test_shared_cooldowns(self):
        w = world(self.cfg | {"nearbySpawns": 1, "respawn": 500, "competition": 0})
        s = w.start()
        w.combat(s, 705, 1)
        copy = s.fork()
        before = copy.label()
        w.combat(s, 705, 1)
        self.assertEqual(before, copy.label())
        self.assertGreater(s.sec - copy.sec, 400)

    def test_directed_edges(self):
        nav = Navigation(file=self.cfg["navigationFile"])
        nav.graph = [[(1, 10, 0), (2, 2, 1)], [(0, 9, 2)], [(1, 3, 3)]]
        self.assertEqual(nav._source(0)[0][1], 5)
        self.assertEqual(nav._source(1)[0][0], 9)

    def test_nested_replay(self):
        def run(seed):
            return evaluate(self.policy, self.cfg, seed, n=4, rep=3, retain=True)

        first = run(1000)
        self.assertEqual(first, run(1000))
        self.assertNotEqual(first["seconds"], run(2000)["seconds"])
        self.assertEqual(len(first["worldMeans"]), 4)
        self.assertEqual(len(first["seconds"]), 12)

    def test_experimental_search(self):
        w = world(self.cfg)
        p, stats = neighborhood.adaptive(w, self.policy, 24)
        self.assertLessEqual(stats["best"], stats["initial"])
        self.assertTrue(neighborhood.tidy(w, p))
        self.assertTrue(list(neighborhood.joints(w, {"a": p, "b": self.policy})))
        self.assertTrue(list(neighborhood.budget_moves(w, p)))
        self.assertTrue(list(neighborhood.moves(w, p)))

    def test_checkpoint(self):
        state = dict(
            pos=self.cfg["start"],
            xp=0,
            level=1,
            weapon=1,
            active=[],
            done=[],
            money=0,
            step=self.route["cards"][0]["id"],
        )
        candidates, _ = rolling.candidates(self.cfg, state, self.route, 1)
        self.assertIn("incumbent", candidates)
        tests, _ = rolling.evaluate(candidates, self.cfg, state, {}, 4, 827)
        self.assertEqual(rolling.select(tests, 1e8), "incumbent")
        proposal = {"change": {"uncertain": {"saving": {"lower": 20}, "seconds": {"mean": 300}}}}
        self.assertEqual(rolling.select(proposal, 20), "incumbent")
        self.assertEqual(rolling.select(proposal, 19), "change")

    def test_freeze_forecast(self):
        results = forecast.predictions(self.out, "example", self.policy, self.cfg, n=4)
        analysis = reconstruct(read_recording(EXAMPLE), {}, cfg=self.cfg)
        pairs = compare(analysis, {"training": results})["pairs"]
        self.assertIn("conditionalFight", {r["metric"] for r in pairs})
        self.assertEqual(shared_pace([])["ratio"], 1)
        evidence = [dict(metric="conditionalFight", mob=705, observed=12, predicted=10)] * 10
        pace = shared_pace(evidence)
        self.assertTrue(1 < pace["ratio"] < 1.2)
        self.assertEqual(pace["logSD"], shared_pace(evidence[:6])["logSD"])
        for mode in ("fixed", "uncertain"):
            self.assertEqual(results[mode]["samples"], 4)
            self.assertTrue(results[mode]["instructions"])
            self.assertTrue((self.out / f"{mode}.jsonl.gz").exists())
