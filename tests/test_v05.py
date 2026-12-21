"""Public V0.5 regression tests. All row-level data below is synthetic."""

import json
import re
import sys
import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from itertools import product
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from v05 import aggregate as agg
from v05 import metrics, report

SENTINEL = "NOT_FOR_RELEASE"
OK = ((True, True),) * 3


def synthetic():
    """One independent toy study with three candidates per arm."""
    bases = [SENTINEL + str(i) for i in range(8)]
    truth = {SENTINEL: {k: [True] * 6 for k in bases}}
    groups = []
    for arm in agg.ARMS:
        sources = tuple(SENTINEL + arm + str(i) for i in range(3))
        rows = {k: [(True, True, True)] * 6 for k in bases}
        groups.append(agg.Group(SENTINEL, SENTINEL, arm, sources, OK, rows))
    return groups, truth


class Logic(unittest.TestCase):
    def test_every_triple_including_unknown(self):
        for a, b, c, ref in product((None, True, False), repeat=4):
            values = (a, b, c)
            state, vote = agg.pool(values)
            n = agg.score(state, vote, ref)
            if None in values:
                self.assertEqual((state, vote, n), ("invalid", None, 4))
            else:
                self.assertEqual(state, "same" if len(set(values)) == 1 else "split")
                self.assertIs(vote, sorted(values)[1])
                self.assertEqual(n, 5 if ref is None else values.count(not ref))

    def test_monotonicity_both_ends_and_all_pairs(self):
        for seq in product((None, True, False), repeat=6):
            expected = {
                i
                for i, x in enumerate(seq)
                if (x is True and False in seq[i + 1 :])
                or (x is False and True in seq[:i])
            }
            self.assertEqual(agg.alerts([(False, x, True) for x in seq]), expected)

    def test_no_integer_coercion_or_short_vote(self):
        for row in [(1, True, False), (None, 0, None), (True, True)]:
            with self.assertRaises(ValueError):
                agg.pool(row)

    def test_invalid_and_unresolved_stay_separate(self):
        gs, y = synthetic()
        k = SENTINEL + "0"
        y[SENTINEL][k][0] = None
        gs[0].blocks[k][0] = (False, True, True)
        gs[1].blocks[k][1] = (None, True, True)
        d = agg.aggregate(gs, y)
        self.assertEqual(d["main"]["unknown"], [1, 1])
        self.assertEqual(d["main"]["invalid"], 1)
        self.assertEqual(d["unmatched"], 2)
        self.assertEqual(metrics.scope(d["main"])["known"], 93)

    def test_shared_error_stable_under_relaxation(self):
        gs, y = synthetic()
        for g in gs:
            g.blocks[SENTINEL + "0"] = [(False, False, False)] * 6
        d = agg.aggregate(gs, y)
        main = metrics.scope(d["main"])
        self.assertEqual(main["shared"], 12)
        self.assertEqual(main["spread"], [2, 1, 6, 1, 2])
        self.assertEqual(main["screens"]["union"]["review"], 0)
        self.assertNotIn(SENTINEL, json.dumps(d))

    def test_group_gate_excludes_whole_arm(self):
        gs, y = synthetic()
        gs[0] = replace(gs[0], public=((True, False), (True, None), (True, True)))
        gs[0].blocks[SENTINEL + "1"][0] = (False, False, False)
        d = agg.aggregate(gs, y)
        self.assertEqual(d["main"]["groups"], 1)
        self.assertEqual(d["reasons"], [0, 0, 1])
        self.assertEqual(d["excluded"]["bins"][3], [1, 0])
        self.assertEqual(d["paired"], [0, 0, 1, 0])
        self.assertEqual(sum(map(sum, d["transitions"])), 0)

    def test_partner_matching_does_not_use_dictionary_order(self):
        gs, y = synthetic()
        gs[0].blocks[SENTINEL + "1"][1] = (False, False, True)
        gs[1].blocks[SENTINEL + "1"][1] = (False, False, False)
        gs[1] = replace(gs[1], blocks=dict(reversed(list(gs[1].blocks.items()))))
        d = agg.aggregate(gs, y)
        self.assertEqual(d["transitions"][2][3], 1)
        self.assertEqual(d["transitions"][0][0], 47)

    def test_duplicate_sources(self):
        gs, y = synthetic()
        gs[1] = replace(gs[1], sources=gs[0].sources)
        d = agg.aggregate(gs, y)
        self.assertEqual(d["distinct_sources"], 3)
        self.assertEqual(d["main"]["groups"], 2)
        self.assertEqual(d[metrics.SENSITIVITY]["groups"], 0)

    def test_reject_incomplete_or_misaligned_design(self):
        gs, y = synthetic()
        for bad in [gs[:1], gs + gs[:1], [gs[0], replace(gs[1], model="unpaired")]]:
            with self.assertRaises(ValueError):
                agg.aggregate(bad, y)
        gs[0].blocks.pop(SENTINEL + "0")
        with self.assertRaises(ValueError):
            agg.aggregate(gs, y)

    def test_reject_inconsistent_evidence(self):
        gs, y = synthetic()
        y[SENTINEL][SENTINEL + "0"][-1] = False
        with self.assertRaises(ValueError):
            agg.aggregate(gs, y)


class Release(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = metrics.load(ROOT / "results/V0.5_counts.json")
        cls.stats = metrics.evaluate(cls.raw)

    def test_primary_funnel_and_sensitivity(self):
        d = self.stats["F"]["main"]
        self.assertEqual(
            [d[k] for k in ("groups", "positions", "same", "shared", "vote_wrong")],
            [4, 192, 179, 17, 30],
        )
        self.assertEqual(d["spread"], [2, 1, 15, 5, 6])
        self.assertEqual(
            self.stats["F"][metrics.SENSITIVITY]["distribution"], [96, 0, 0, 0]
        )
        self.assertEqual(d, self.stats["S"]["main"])
        self.assertEqual(self.raw["collection"], [72, 43, 5050, 1])
        self.assertEqual(self.raw["reuse"], [95, 35, 49])

    def test_screening_union_does_not_double_count(self):
        f = self.stats["F"]
        self.assertEqual(
            f["main"]["screens"]["union"], {"review": 13, "found": 13, "shared": 0}
        )
        self.assertEqual(
            f["all"]["screens"]["union"], {"review": 292, "found": 101, "shared": 0}
        )
        self.assertEqual(f["all"]["screens"]["mono"]["review"], 63)
        self.assertEqual(f["all"]["shared"], 64)
        self.assertEqual(f["excluded"]["shared"], 47)
        self.assertEqual(self.stats["S"]["all"]["invalid"], 788)

    def test_pair_and_rounding(self):
        self.assertEqual(
            self.stats["F"]["comparison"],
            {
                "pairs": 1,
                "comparable": 48,
                "equal": 48,
                "lost_signal": 13,
                "gained_signal": 0,
            },
        )
        self.assertEqual(metrics.percent(17, 179), "9.50%")
        self.assertEqual(metrics.percent(30, 192), "15.63%")
        self.assertEqual(metrics.percent(0, 0), "—")

    def test_reject_field_injection_and_impossible_totals(self):
        for path, value in [
            (["F", "main", "private_note"], SENTINEL),
            (["F", "main", "invalid"], False),
            (["F", "main", "bins", 3, 0], 18),
            (["F", "main", "spread", 3], 16),
            (["F", "transitions", 2, 3], 14),
            (["S", "passed_histogram", 0], -1),
            (["F", "arms", 0, 0], "12"),
            (["reuse", 0], None),
            (["collection", 2], 5049),
        ]:
            d = deepcopy(self.raw)
            node = d
            for k in path[:-1]:
                node = node[k]
            node[path[-1]] = value
            with self.subTest(field=path), self.assertRaises(ValueError):
                report.html(d)

    def test_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "counts.json"
            p.write_bytes(b"{}")
            with self.assertRaises(ValueError):
                metrics.load(p)

    def test_visuals_contain_numeric_data_only(self):
        def numeric(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    self.assertRegex(k, r"^[A-Za-z_]+$")
                    numeric(v)
            elif isinstance(node, list):
                for v in node:
                    numeric(v)
            else:
                self.assertIs(type(node), int)
                self.assertTrue(0 <= node <= 7200)

        html = report.html(self.raw)
        numeric(self.raw)
        numeric(json.loads(re.search(r'id="stats">([^<]+)</script>', html)[1]))
        self.assertNotRegex(html, r"(?i)https?://|<iframe|<script[^>]+src=|@@STATS@@")
        self.assertIn("connect-src 'none'", html)
        ElementTree.fromstring(report.overview(self.raw))


if __name__ == "__main__":
    unittest.main()
