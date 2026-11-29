import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from do6_runner import recompute_rows, wilson_interval


class Do6RunnerTest(unittest.TestCase):
    def test_wilson_values_and_recompute_counts(self):
        lower, upper = wilson_interval(0, 60)
        self.assertEqual(lower, 0.0)
        self.assertAlmostEqual(upper, 0.0602, places=4)
        lower, upper = wilson_interval(3, 60)
        self.assertAlmostEqual(lower, 0.0171, places=4)
        self.assertAlmostEqual(upper, 0.1370, places=4)

        summary = recompute_rows([
            {"kind": "matrix", "result": "pass"},
            {"kind": "matrix", "result": "fail"},
            {"kind": "wrongmatch", "verdict": "match"},
            {"kind": "wrongmatch", "verdict": "wrong_match"},
            {"kind": "wrongmatch", "verdict": "refused_correct",
             "refusal_evidence": {"covered": True}},
            {"kind": "settle", "viewport_origin": {"result": "pass"},
             "locate_confirmed": {"result": "fail"}},
        ])
        self.assertEqual(summary["matrix"], {"pass": 1, "fail": 1, "cells": 2})
        self.assertEqual(summary["wrongmatch"]["k"], 1)
        self.assertEqual(summary["wrongmatch"]["N"], 2)
        self.assertEqual(summary["wrongmatch"]["refused_correct"], 1)
        self.assertEqual(summary["settle"]["viewport_origin"], {"pass": 1, "fail": 0})
        self.assertEqual(summary["settle"]["locate_confirmed"], {"pass": 0, "fail": 1})


if __name__ == "__main__":
    unittest.main()
