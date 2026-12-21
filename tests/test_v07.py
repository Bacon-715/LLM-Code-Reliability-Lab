"""Synthetic examples exercise code paths. They do not enter study counts."""

import copy
import json
import random
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from v07 import experiment as ex
from v07 import metrics, oracle, report, search
from v07 import scheduler as sch


def pool():
    """Two synthetic queries with non-monotone candidate predictions."""
    return [
        {
            "task": "ca",
            "id": key,
            "base": "ca-toy",
            "votes": {"toy": vote},
            "case": {
                "m": 7,
                "sets": [[1, 3], [4], [5], [0], [3, 4], [1, 2], [4, 5], [1, 3], [0, 1]],
                "fragile": [3, 5, 6],
                "k": k,
            },
        }
        for k, key, vote in ((1, "strict", True), (2, "loose", False))
    ]


def toy_trace():
    qs = pool()
    info = sch.setup(qs)
    ev = sch.sweep(info, ["loose", "strict"], "serial", {}, clock=lambda: 0)
    return qs, ev, {x["id"]: oracle.solve("ca", x["case"])["expected"] for x in qs}


class SearchTests(unittest.TestCase):
    def test_independent_small_enumeration(self):
        gen = random.Random(1407)
        for _ in range(25):
            tasks = {
                "ga": {
                    "sizes": [gen.randint(1, 6) for _ in range(4)],
                    "edges": [[0, 3], [2, 3]],
                    "n": 4,
                    "k": gen.randint(1, 3),
                    "seats": [gen.randrange(12) for _ in range(6)],
                },
                "ca": {
                    "m": 4,
                    "sets": [gen.sample(range(4), gen.randrange(5)) for _ in range(6)],
                    "fragile": [1, 4, 5],
                    "k": gen.randrange(7),
                },
                "pa": {
                    "weights": [6, 2, 10, 3, 7],
                    "values": [7, 2, 9, 1, 11],
                    "options": [[2, 3], [], [1, 4], [], [0]],
                    "target": gen.randrange(32),
                    "capacity": gen.randrange(30),
                },
            }
            for t, x in tasks.items():
                ref = oracle.solve(t, x)
                a, w, n, c = search.advance(t, x)
                self.assertIs(a, ref["expected"])
                self.assertIsNone(c)
                if a:
                    self.assertTrue(oracle.witness_ok(t, x, w))
                done = 0
                while True:
                    y, cert, num, c = search.advance(t, x, c, 3)
                    done += num
                    if c is None:
                        break
                    self.assertIsNone(y)
                    self.assertEqual(c["done"], done)
                    self.assertLess(done, n)
                self.assertEqual((a, w, n), (y, cert, done))

    def test_invalid_threshold_and_budget(self):
        x = pool()[0]["case"]
        for bad in [True, -1, 99]:
            self.assertFalse(oracle.legal("ca", dict(x, k=bad)))
        for limit in [-1, False]:
            with self.assertRaises(ValueError):
                search.advance("ca", x, limit=limit)

    def test_zero_budget_and_corrupt_cursor(self):
        p, q = pool()
        y, w, n, c = search.advance("ca", p["case"], limit=0)
        self.assertEqual((y, w, n), (None, None, 0))
        for x, state in [
            (q["case"], c),
            (p["case"], dict(c, done=9)),
            (p["case"], dict(c, pending=[])),
        ]:
            with self.assertRaises(ValueError):
                search.advance("ca", x, state)

    def test_reuse_requires_valid_proof(self):
        info = sch.setup(pool())
        a, b = info["strict"], info["loose"]
        self.assertTrue(sch.reusable(a, b, True))
        self.assertFalse(sch.reusable(a, b, False))
        self.assertFalse(sch.reusable(a, b, None))
        with self.assertRaises(ValueError):
            sch.confirm(a, b, True, [], False)
        with self.assertRaises(ValueError):
            sch.confirm(b, a, False, None, False)
        sch.confirm(b, a, False, None, True)

    def test_target_runs_in_reverse_direction(self):
        qs = [
            {
                "id": str(i),
                "task": "pa",
                "base": "pa-demo",
                "votes": {"g": True},
                "case": {
                    "weights": [12, 4, 1],
                    "values": [3, 13, 11],
                    "options": [[], [2], []],
                    "capacity": 5,
                    "target": i,
                },
            }
            for i in (9, 23)
        ]
        m = sch.setup(qs)
        self.assertTrue(sch.reusable(m["23"], m["9"], True))
        ev = sch.sweep(m, ["23", "9"], "serial", {})
        self.assertEqual(ev[-1]["links"], ["9"])
        self.assertTrue(oracle.witness_ok("pa", qs[0]["case"], ev[-1]["witness"]))


class SchedulingTests(unittest.TestCase):
    def test_admit_in_order_only_within_block(self):
        blocks = {"x": list(range(6)), "y": [6, 7, 8]}
        groups, rest = ex.partition(
            blocks, {j: j in (0, 2, 3, 5, 6, 7) for j in range(9)}
        )
        self.assertEqual(groups["main"], [(0, 2, 3)])
        self.assertEqual(groups["fixed"], [])
        self.assertEqual(rest, [5, 6, 7])
        with self.assertRaises(ValueError):
            ex.partition({"x": [1, 2, 3]}, {1: True, 2: True, 3: 1})

    def test_reject_future_information_and_duplicates(self):
        p, q = pool()
        for x in [
            dict(p, expected=False),
            dict(p, cost=4),
            dict(p, votes={"x": 1}),
            dict(p, votes={}),
            dict(p, id="new"),
            dict(q, case=dict(q["case"], m=8)),
        ]:
            with self.assertRaises(ValueError):
                sch.setup([p, x])

    def test_holdout_whole_specification(self):
        old = [
            {
                "task": "p8",
                "base": "p8-demo",
                "id": str(i),
                "case": {
                    "weights": [6, 7, 12],
                    "values": [1, 7, 14],
                    "target": i,
                    "capacity": 6,
                    "max_items": 1,
                },
                "votes": {"g": False},
            }
            for i in range(5, 11)
        ]
        self.assertEqual(sch.train(old, "p8"), ({}, []))
        table, sources = sch.train(old, "pa")
        self.assertEqual(sources, ["p8"])
        self.assertTrue(table)
        self.assertEqual(
            sch.estimate({}, sch.setup(pool())["loose"], 32), (0.25, 0.25, 8.0, 0)
        )

    def test_history_adapter(self):
        x = {
            "weights": [12, 1, 3, 8],
            "values": [3, 9, 11, 14],
            "capacity": 13,
            "target": 12,
        }
        record = {
            "task": "p6",
            "id": "demo",
            "base": "p6-demo",
            "votes": {"g": True},
            "case": x,
        }
        ev = sch.sweep(sch.setup([record]), ["demo"], "rr", {})
        self.assertTrue(ev[-1]["value"])

    def test_rescue_can_change_order_after_pause(self):
        # Hand-set probabilities deliberately create a trigger, independently of measured data.
        info = sch.setup(pool())

        def key(name, spent):
            return sch.bins(info[name]["feature"], spent)[0]

        table = {
            key("loose", 0): (0.1, 0.8, 8, 10),
            key("loose", 8): (0.1, 0.36, 8, 10),
            key("strict", 0): (0.35, 0.2, 8, 10),
        }

        def first_two(m):
            return sch.sweep(info, ["strict", "loose"], m, table)[:2]

        direct = first_two("direct")
        rescue = first_two("rescue")
        self.assertEqual([s["key"] for s in direct], ["loose", "loose"])
        self.assertEqual([s["key"] for s in rescue], ["loose", "strict"])
        self.assertIsNone(rescue[0]["value"])
        self.assertEqual(rescue[0]["score"][-1], 0)
        self.assertGreater(rescue[1]["score"][-1], 0)

    def test_all_strategies_and_prefixes(self):
        qs = pool()
        trace = ex.measure(qs, {})
        ref = {q["id"]: oracle.solve("ca", q["case"])["expected"] for q in qs}
        rows = list(ex.budget_rows(trace, qs, ref))
        self.assertEqual(len(rows), 504)
        for row in rows:
            metrics.check_row(row)
            if row["kind"] == "full":
                self.assertEqual((row["inputs"], row["bases"]), (2, 1))

    def test_cut_exactly_at_action_boundary(self):
        qs, ev, ref = toy_trace()
        byid = {q["id"]: q for q in qs}
        cut = ev[-1]["used"]
        just_before = ex.calc(ev, byid, ref, "used", cut - 1)
        at = ex.calc(ev, byid, ref, "used", cut)
        self.assertEqual(just_before["inputs"], 0)
        self.assertEqual((at["inputs"], at["reuse"], at["bases"]), (2, 1, 1))
        with self.assertRaises(ValueError):
            ex.calc(ev, byid, {k: not v for k, v in ref.items()}, "used", cut)

    def test_one_input_multiple_groups(self):
        qs, ev, ref = toy_trace()
        qs[0]["votes"]["other"] = True
        row = ex.calc(ev, {q["id"]: q for q in qs}, ref, "ns", None)
        self.assertEqual(
            (row["positions"], row["hits"], row["wrong"], row["bases"]), (3, 2, 1, 1)
        )


class DiagnosticTests(unittest.TestCase):
    def test_no_vote_on_missing_or_nonboolean_response(self):
        qs = [{k: v for k, v in q.items() if k != "votes"} for q in pool()]
        obs = {(i, q["id"]): i < 3 for q in qs for i in range(6)}
        obs[0, "strict"] = None
        obs[4, "strict"] = 0
        groups = [(0, 1, 2), (3, 4, 5)]
        p = ex.consensus(qs, groups, obs)
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0]["votes"], {0: True, 1: False})
        with self.assertRaises(ValueError):
            ex.consensus([dict(qs[0], answer=False)], groups, obs)

    def test_reward_opportunities_are_directional(self):
        from v07 import diagnostics

        qs = pool()
        info = sch.setup(qs)
        rr = ex.measure(qs, {})["rounds"]
        x = diagnostics.reward_changes(info, rr)
        self.assertEqual(x["potential_pairs"], 2)
        self.assertGreater(x["possible"], 0)
        self.assertLessEqual(x["bonus_steps"], x["possible"])
        qs[0]["votes"]["toy"] = False
        self.assertEqual(
            diagnostics.reward_changes(sch.setup(qs), [])["potential_pairs"], 0
        )

    def test_cold_counts_come_from_a_separate_pass(self):
        from v07 import diagnostics

        qs, _, ref = toy_trace()
        info = sch.setup(qs)
        d = diagnostics.cold_start(info, ref, 1)
        self.assertEqual(d["all"]["paused"], 2)
        self.assertEqual(d["wrong"]["neither"], 1)
        with self.assertRaises(ValueError):
            diagnostics.cold_start(info, ref, 0)


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / "results/V0.7_counts.json"
        cls.raw = json.loads(path.read_bytes())
        cls.data = metrics.read(path)

    def test_pair_first_then_median(self):
        self.assertEqual(
            metrics.paired_delta([8, 2, 9], [7, 8, 1]),
            {"median": 1, "min": -6, "max": 8, "win": 2, "loss": 1, "tie": 0},
        )
        with self.assertRaises(ValueError):
            metrics.paired_delta([1], [1, 2])

    def test_absent_group_is_not_a_zero_observation(self):
        self.assertFalse(any(x["layer"] == "main" for x in self.data["A"]["summary"]))
        b = self.data["B"]["totals"]["main"]
        self.assertGreater(b["inputs"], 0)
        self.assertEqual(b["hits"], 0)

    def test_budget_grid_integrity(self):
        for op in ("missing", "duplicate", "work", "cap"):
            d = copy.deepcopy(self.raw)
            if op == "missing":
                d["rows"].pop()
            if op == "duplicate":
                d["rows"][1] = d["rows"][0]
            if op == "work":
                d["rows"][0][d["columns"].index("units")] += 1
            if op == "cap":
                d["rows"][1][d["columns"].index("cap")] += 1
            with self.assertRaises(ValueError):
                metrics.analyze(d)

    def test_inconsistent_margins(self):
        d = copy.deepcopy(self.raw)
        d["paired"][0]["public_A_only"] += 1
        with self.assertRaises(ValueError):
            metrics.analyze(d)

    def test_public_report_scope(self):
        page = report.html(self.data)
        ET.fromstring(report.overview(self.data))
        payload = json.loads(page.split('id="payload">')[1].split("</script>")[0])
        self.assertEqual(set(payload), {"A", "B", "paired"})
        self.assertNotIn("rows", payload["A"])
        self.assertNotIn("http", page.lower().replace("http-equiv", ""))
        self.assertIn("connect-src 'none'", page)


if __name__ == "__main__":
    unittest.main()
