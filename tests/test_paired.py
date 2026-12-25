"""Check that Monte Carlo comparisons keep common worlds and gameplay seeds together."""

import io
import json
import math
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from optimizer.__main__ import main
from optimizer.paired import paired


def result(values, repeats=1):
    row = {"samples": len(values), "seconds": values}
    if repeats > 1:
        row.update(worlds=len(values) // repeats, repeats=repeats)
    return row


class PairedBootstrapTests(unittest.TestCase):
    def test_draws_preserve_pairing_and_whole_worlds(self):
        # Within each world +5 and -5 cancel. Resampling individual runs or
        # drawing separate world indices by policy would widen the interval.
        data = {
            "beam": result([10, 10, 60, 60, 120, 120], 2),
            "a": result([15, 5, 55, 65, 115, 125], 2),
            "b": result([12, 12, 62, 62, 122, 122], 2),
        }
        report = paired(data, samples=100)
        self.assertEqual(report["blocks"], 3)
        self.assertEqual(report["repeats"], 2)
        self.assertEqual(report["comparisons"]["a"]["mean"], {"change": 0, "low": 0, "high": 0})
        for row in report["comparisons"]["b"].values():
            self.assertEqual(row, {"change": 2, "low": 2, "high": 2})

    def test_fixed_runs_and_fractional_tail(self):
        # The upper 10% of twelve times has mass 1.2. The worst outcomes
        # occur at different indices and must be selected separately.
        data = {"base": result([10] * 11 + [130]), "trial": result([100] + [10] * 11)}
        report = paired(data, "base", samples=80)
        self.assertEqual(report["blocks"], 12)
        self.assertEqual(report["repeats"], 1)
        row = report["comparisons"]["trial"]
        self.assertEqual(row["cvar90"]["change"], -25)
        self.assertEqual(row["p90"]["change"], 0)
        self.assertEqual(row["mean"]["change"], -2.5)

    def test_two_block_percentiles_are_reproducible(self):
        # With two equiprobable blocks the support of the resampled mean
        # change is {-2, 0, 2}, with probabilities 1/4, 1/2 and 1/4.
        data = {"beam": result([10] * 4, 2), "trial": result([8, 8, 12, 12], 2)}
        report = paired(data, seed=4)
        self.assertEqual(report, paired(data, seed=4))
        self.assertEqual(
            report["comparisons"]["trial"]["mean"], {"change": 0, "low": -2, "high": 2}
        )

    def test_reject_malformed_or_unpaired_inputs(self):
        ref = result([3, 5, 7, 8], 2)
        for other in [
            result([3, 5, 7, 8]),
            result([8, 8], 2),
            result([3, 5, 7, math.nan], 2),
            result([-3, 5, 7, 8], 2),
            ref | {"seconds": [3, 5]},
            ref | {"worlds": 3},
            {"samples": 4, "worlds": 2, "repeats": 2},
        ]:
            with self.subTest(other=other), self.assertRaises(ValueError):
                paired({"beam": ref, "wrong": other})
        with self.assertRaises(ValueError):
            paired({"beam": ref})
        with self.assertRaises(ValueError):
            paired({"a": ref, "b": ref})
        with self.assertRaises(ValueError):
            paired({"beam": ref, "a": ref}, samples=0)

    def test_cli_writes_aggregate_comparisons_only(self):
        with TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            main(
                [
                    "benchmark",
                    "--out",
                    folder,
                    "--worlds",
                    "4",
                    "--repeats",
                    "2",
                    "--bootstrap",
                    "80",
                ]
            )
            report = json.loads((Path(folder) / "benchmark.json").read_text(encoding="utf-8"))
            md = (Path(folder) / "benchmark.md").read_text(encoding="utf-8")
        self.assertEqual(report["paired"]["reference"], "beam")
        self.assertEqual(report["paired"]["bootstrap"], 80)
        self.assertEqual(set(report["paired"]["comparisons"]), {"nearest", "greedy"})
        self.assertIn("Paired differences", md)
        self.assertIn("80 bootstrap draws", md)
        for result_row in report["results"].values():
            self.assertNotIn("seconds", result_row)
            self.assertNotIn("worldMeans", result_row)
            self.assertIn("meanSE", result_row)
