"""Offline cross-checks for private-data boundaries and V0.4 analysis."""

import json
from copy import deepcopy
from itertools import combinations, product
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from v04 import aggregate as agg
from v04 import design, metrics, oracle, report


def fixture():
    """Synthetic archive. It never contributes to the research results."""
    rows = []
    for p, t, model, i in product("FS", design.RULES, ("qwen", "yi"), range(3)):
        job = f"private-example-{t}-{model}-{i}"
        for m in "URBMTH":
            for j in range(2 if m == "U" else 12):
                kind = m if m != "H" else ("M" if j % 4 < 2 else "T")
                truth = j % 2 == 0 if kind == "T" else j % 2 == 1
                value = False if i == 0 else truth
                rows.append(
                    dict(
                        protocol=p,
                        job=job,
                        task=t,
                        model=model,
                        method=m,
                        kind=kind,
                        seq=j + 1,
                        pair=f"{m}-{j // 2}",
                        expected=truth,
                        value=value,
                        outcome="correct" if value == truth else "wrong",
                        cpu_ms=1,
                        wall_ms=2,
                        reason="do-not-export-this",
                    )
                )
    return rows


class Counts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = metrics.load(ROOT / "results/V0.4_counts.json")
        cls.s = metrics.evaluate(cls.raw)

    def test_main(self):
        s = self.s["F_all"]
        self.assertEqual(
            (s["union"], s["valid"], s["wrong"], s["missing"]), (14, 983, 289, 97)
        )
        self.assertEqual(
            [v["count"] for v in s["methods"].values()], [13, 14, 12, 13, 13]
        )
        self.assertTrue(all(v["unique"] == 0 for v in s["methods"].values()))
        self.assertEqual(metrics.overlap(s["patterns"], "M", "T"), [1, 11, 2, 4])

    def test_complete_cases(self):
        s = self.s["F_all"]
        self.assertEqual(s["complete"], 13)
        self.assertEqual(
            [v["complete"] for v in s["methods"].values()], [10, 10, 9, 9, 10]
        )
        self.assertEqual(
            [v["any_issue"] for v in s["methods"].values()], [15, 15, 14, 14, 15]
        )

    def test_filtered(self):
        self.assertEqual(self.s["F_public"]["patterns"], {"-": 3, "RBMTH": 3})
        self.assertEqual(self.s["S_public"]["patterns"], {"-": 2, "RBMTH": 1})
        self.assertEqual(self.s["S_all"]["missing"], 560)
        self.assertEqual(self.raw["pilot"]["passed_histogram"][-1], 0)

    def test_diagnostics(self):
        s = self.s["F_all"]["relations"]
        self.assertEqual(
            [
                s["M"][q]
                for q in [
                    "positive",
                    "alerts",
                    "unchanged",
                    "stable_wrong",
                    "wrong_in_unresolved",
                ]
            ],
            [40, 5, 31, 4, 2],
        )
        self.assertEqual(
            [s["T"][q] for q in ["positive", "alerts", "unresolved"]], [63, 63, 17]
        )
        self.assertEqual(self.s["F_public"]["relations"]["M"]["positive"], 9)

    def test_expected_prefix_by_enumeration(self):
        for k in (6, 12):
            hist = [0] * (k + 1)
            hist[2] = 2
            hist[5] = 1
            expected = []
            for b in metrics.BUDGETS:
                options = list(combinations(range(k), b * k // 12))
                total = sum(
                    1 for option in options for d in [2, 2, 5] if min(option) < d
                )
                expected.append(round(total / len(options), 3))
            self.assertEqual(metrics.randomized_curve(hist), expected)

    def test_replay_mean(self):
        self.assertEqual(self.s["F_all"]["replay"]["mean"], (20 * 13 + 380 * 14) / 400)
        for name, s in self.s.items():
            for row in s["methods"].values():
                self.assertEqual(row["curve"][-1], row["count"], name)
                self.assertEqual(row["permuted"][-1], row["count"], name)

    def test_inconsistent_tables_are_rejected(self):
        for change in [
            lambda s: s.update(private_value=1),
            lambda s: s["methods"]["B"]["first"].__setitem__(0, False),
            lambda s: s["methods"]["M"]["failures"].update(exception=0),
            lambda s: s["patterns"].update(X=1),
            lambda s: s["replay"]["histogram"][0].__setitem__(0, 14),
            lambda s: s["relations"]["T"]["flip"].__setitem__(0, -1),
            lambda s: s["groups"]["p5"].update(union=2),
        ]:
            bad = deepcopy(self.raw)
            change(bad["scopes"]["F_all"])
            with self.assertRaises(ValueError):
                metrics.evaluate(bad)

    def test_rendered_assets(self):
        html = report.html(self.raw)
        self.assertNotIn("@@METRICS@@", html)
        self.assertNotIn("https://", html)
        self.assertIn("connect-src 'none'", html)
        self.assertEqual(html, (ROOT / "docs/V0.4_report.html").read_text("utf-8"))
        svg = report.overview(self.raw)
        ElementTree.fromstring(svg)
        self.assertEqual(svg, (ROOT / "docs/V0.4_overview.svg").read_text("utf-8"))

    def test_export_drops_identifiers(self):
        result = agg.aggregate(fixture())
        for forbidden in (
            "private-example",
            "do-not-export-this",
            '"value"',
            '"expected"',
            '"job"',
            '"pair"',
            '"seq"',
        ):
            self.assertNotIn(forbidden, json.dumps(result))
        self.assertEqual(metrics.summarize(result["F_all"])["union"], 6)
        self.assertEqual(metrics.summarize(result["S_public"])["n"], 12)

    def test_cross_protocol_label_drift(self):
        rows = fixture()
        rows[0].update(expected=True, outcome="wrong")
        with self.assertRaisesRegex(ValueError, "schedule differs"):
            agg.aggregate(rows)

    def test_bad_schedule(self):
        rows = fixture()
        with self.assertRaises(ValueError):
            agg.aggregate(rows[1:])
        rows[0] = rows[1]
        with self.assertRaises(ValueError):
            agg.aggregate(rows)


class Relations(unittest.TestCase):
    def test_no_inference_after_change(self):
        a = design.G(5, [[1, 4]], 2, [])
        b = dict(a, k=4)
        self.assertTrue(design.propagate("g5", a, b, True))
        self.assertFalse(design.propagate("g5", b, a, False))
        self.assertIsNone(design.propagate("g5", a, b, False))
        self.assertIsNone(design.propagate("g5", b, a, True))
        for x in [
            dict(b, spaced=[[1, 4]]),
            dict(b, k=0),
            dict(b, k=True),
            dict(b, n=6),
            dict(b, other=1),
        ]:
            self.assertIsNone(design.propagate("g5", a, x, True))

    def test_domain_checks(self):
        self.assertFalse(oracle.legal("c5", {"m": 1}))
        self.assertFalse(oracle.legal("c5", design.C(2, [[0], [1]], 1, [[0, 1]])))
        self.assertFalse(oracle.legal("p5", design.P([3], [4], 2, 3, [0], [1])))
        self.assertFalse(oracle.legal("g5", design.G(4, [], 3, [[1, 2]])))

    def test_signals(self):
        self.assertTrue(agg.signal("M", True, False))
        self.assertFalse(agg.signal("M", False, False))
        self.assertTrue(agg.signal("T", False, False))
        self.assertFalse(agg.signal("T", True, False))
        for signal in "MT":
            self.assertIsNone(agg.signal(signal, None, True))
            with self.assertRaises(ValueError):
                agg.signal(signal, 1, True)

    def test_reverse_flip_is_missed(self):
        a = {"job": "j", "value": False, "expected": True}
        b = {"job": "j", "value": True, "expected": False}
        hist = agg.pair_counts([(a, b)], "T")
        self.assertEqual(hist["flip"], [0, 1, 0])
        self.assertEqual(hist["programs"], 0)

    def test_tightening_is_not_a_certificate(self):
        x = design.G(4, [[1, 3]], 4, [])
        self.assertTrue(oracle.solve("g5", x)["expected"])
        self.assertTrue(oracle.solve("g5", dict(x, spaced=[[1, 3]]))["expected"])

    def test_empty_witness_is_feasible(self):
        case = design.P([7], [8], 0, 0, [1], [])
        self.assertEqual(oracle.solve("p5", case), {"expected": True, "witness": []})
        feasible = dict(case, capacity=7, target=2)
        self.assertIs(
            design.propagate("p5", feasible, dict(feasible, target=1), True), True
        )
        self.assertIsNone(design.propagate("p5", case, dict(case, target=1), True))

    def test_synthetic_schedules(self):
        for task in design.RULES:
            seed = "synthetic-" + task
            units = design.demo(task, seed)
            self.assertEqual(design.demo(task, seed), units)
            self.assertEqual(
                len(
                    {
                        json.dumps(x, sort_keys=True)
                        for rows in units.values()
                        for _, xs in rows
                        for x in xs
                    }
                ),
                60,
            )
            self.assertEqual(design.check_demo(task, seed), 60)


if __name__ == "__main__":
    unittest.main()
