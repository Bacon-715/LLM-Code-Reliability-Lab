"""Offline tests. Inputs here are artificial, including the small solver examples."""

import sys
import unittest
import xml.etree.ElementTree as ET
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from v03 import baseline as b
from v03 import oracle, relations, report


class AggregateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = b.load(ROOT / "results" / "V0.3_counts.json")

    def test_public_failure_partition(self):
        m = b.totals(b.batch(self.data, "V0.2", "F"))
        self.assertEqual((m["wrong_only"], m["incomplete_only"], m["mixed"]), (3, 4, 1))
        self.assertEqual(m["failures"], 8)
        self.assertEqual(
            (
                m["post_correct"],
                m["post_wrong"],
                m["post_timeout"],
                m["post_exception"],
            ),
            (687, 34, 49, 46),
        )

    def test_vote_denominators(self):
        s = b.summarize(b.batch(self.data, "V0.2", "F"))
        self.assertEqual(
            (
                s["eligible"]["groups"],
                s["eligible"]["valid"],
                s["eligible"]["vote_wrong"],
            ),
            (2, 96, 0),
        )
        m = s["all"]
        self.assertEqual((m["same"], m["split"], m["incomplete"]), (257, 210, 397))
        self.assertEqual(
            (m["same_wrong"], m["split_wrong"], m["vote_wrong"]), (3, 87, 90)
        )
        self.assertAlmostEqual(m["gain"], 100 * (306 / 1401 - 90 / 467))
        self.assertAlmostEqual(s["drops"]["p4"]["gain"], 100 * (271 / 1257 - 90 / 419))

    def test_no_votes(self):
        groups = b.batch(self.data, "V0.2", "F")
        empty = b.totals([g for g in groups if g["incomplete"] == 48])
        self.assertIsNone(empty["vote_rate"])
        self.assertIsNone(empty["gain"])
        self.assertEqual(empty["coverage"], 0)
        self.assertIsNone(b.totals([])["coverage"])

    def test_held_out_totals(self):
        stats = b.batch(self.data, "V0.2", "F", "holdout")
        z = next(d for d in stats if d["method"] == "either")
        self.assertEqual(
            (z["folds"], z["flagged"], z["hit"], z["hit_positions"]), (136, 31, 16, 31)
        )

    def test_duplicate(self):
        data = deepcopy(self.data)
        data["groups"][0] = data["groups"][1]
        with self.assertRaises(ValueError):
            b.validate(data)

    def test_invalid_counts_or_extra_fields(self):
        for field, val in [
            ("mixed", -1),
            ("passed", True),
            ("same_correct", 49),
            ("hidden_result", "x"),
            ("post_wrong", 145),
        ]:
            data = deepcopy(self.data)
            data["groups"][0][field] = val
            with self.subTest(field=field), self.assertRaises(ValueError):
                b.validate(data)

    def test_invalid_holdout(self):
        data = deepcopy(self.data)
        data["holdout"][-1]["hit"] = 900
        with self.assertRaises(ValueError):
            b.validate(data)

    def test_report_scope(self):
        doc = report.html(self.data)
        ET.fromstring(report.overview(self.data))
        for tag in ("<script", "<iframe", "<img", "<link", "<object", "<form", "<a "):
            self.assertNotIn(tag, doc.lower())
        self.assertEqual(doc.count("<details>"), 4)


class SignalTests(unittest.TestCase):
    def test_invalid_is_not_false(self):
        self.assertFalse(relations.inverted([True, None, 0, 1, "timeout", True]))
        self.assertFalse(relations.unchanged([(None, None), (1, 1), (True, False)]))
        self.assertTrue(relations.inverted([True, None, None, None, None, False]))

    def test_no_held_out_output_leak(self):
        bases = {i: [False] * 6 for i in range(8)}
        bases[0] = [False, False, True, False, False, True]
        flags = relations.leave_one_out(bases)
        self.assertFalse(flags[0]["monotonic"])
        self.assertTrue(flags[1]["monotonic"])
        self.assertIsNone(flags[0]["flip"])
        bases[0] = [True] * 6
        self.assertEqual(flags[0], relations.leave_one_out(bases)[0])

    def test_incomplete_design(self):
        with self.assertRaises(ValueError):
            relations.leave_one_out({i: [True] * 6 for i in range(7)})
        with self.assertRaises(ValueError):
            relations.unchanged([(False, False)])
        with self.assertRaises(ValueError):
            relations.flag([[True] * 5] * 7)


class SolverTests(unittest.TestCase):
    def test_exhaustive_tiny(self):
        self.assertEqual(oracle.selftest(), 480)

    def test_empty_witness_and_exact_count(self):
        x = {
            "weights": [2, 5],
            "values": [7, 2],
            "capacity": 0,
            "target": 0,
            "count": 0,
        }
        self.assertEqual(oracle.solve(x), [])
        self.assertIsNone(oracle.solve({**x, "count": 1}))

    def test_duplicate_sets_and_incompatible_indices(self):
        x = {"m": 1, "sets": [[0], [0]], "k": 2, "need": [2]}
        self.assertEqual(oracle.solve(x), [0, 1])
        self.assertIsNone(oracle.solve({**x, "k": 1}))
        y = {"m": 2, "sets": [[1], [0]], "k": 2, "conflicts": [[0, 1]]}
        self.assertIsNone(oracle.solve(y))

    def test_graph_contradiction(self):
        x = {"n": 3, "k": 3, "edges": [[0, 2]], "together": [[0, 1], [1, 2]]}
        self.assertIsNone(oracle.solve(x))


if __name__ == "__main__":
    unittest.main()
