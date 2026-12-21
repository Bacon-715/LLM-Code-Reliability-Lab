"""Offline unit and publication checks with independently made toy cases."""

import copy
import json
import sys
from pathlib import Path
import unittest
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from v06 import aggregate, budget, engine, metrics, oracle, report  # noqa: E402


def toy(task, level, base="sample", group="synthetic"):
    # Only for testing the method. These objects do not enter published counts.
    examples = {
        "g8": dict(n=3, edges=[[0, 2]], fixed=[0, 3, 1], k=level),
        "g9": dict(n=3, edges=[[1, 2]], closed=[1, 5, 6], k=level),
        "c8": dict(
            m=4, sets=[[1], [3, 0], [2], [2, 1]], required=[3, 2, 0, 1], k=level
        ),
        "c9": dict(m=3, sets=[[2, 0, 1], [1], [2, 1], [0]], core=[1, 3], k=level),
        "p8": dict(
            weights=[10, 1, 4],
            values=[11, 13, 7],
            capacity=12,
            max_items=1,
            target=level,
        ),
        "p9": dict(
            weights=[9, 10, 2],
            values=[1, 9, 8],
            capacity=19,
            conflicts=[[1, 2]],
            target=level,
        ),
    }
    return engine.query(task, base, group, task + "-" + str(level), examples[task])


def stream():
    return [toy("g9", k, group=g) for g in ("first", "second") for k in (3, 4, 2, 1)]


class Verifier(unittest.TestCase):
    def test_all_domains_match_enumeration(self):
        for t in oracle.TASKS:
            thresholds = (
                range(1, 7) if t[0] == "g" else range(5) if t[0] == "c" else range(26)
            )
            for level in thresholds:
                q = toy(t, level)
                expected = oracle.solve(t, q["case"])["expected"]
                ok, w, n, c = engine.advance(t, q["case"])
                self.assertIs(ok, expected)
                self.assertGreater(n, 0)
                self.assertIsNone(c)
                if ok:
                    self.assertTrue(oracle.witness_ok(t, q["case"], w))
                else:
                    self.assertIsNone(w)

    def test_directions(self):
        for t, pos, loose, neg, strict in [
            ("g8", 3, 4, 2, 1),
            ("g9", 3, 4, 2, 1),
            ("c8", 2, 3, 1, 0),
            ("c9", 2, 3, 1, 0),
            ("p8", 13, 12, 14, 15),
            ("p9", 10, 9, 11, 12),
        ]:
            with self.subTest(task=t):
                log = budget.sweep(
                    [toy(t, k) for k in (pos, loose, neg, strict, pos)], "cross"
                )
                self.assertEqual(
                    [r["route"] for r in log],
                    ["direct", "loosen", "direct", "tighten", "identical"],
                )
                self.assertEqual([r["root"] for r in log], [1, 1, 3, 3, 1])
                self.assertEqual(
                    [r["answer"] for r in log], [True, True, False, False, True]
                )
                backwards = budget.sweep(
                    [toy(t, k) for k in (loose, pos, strict, neg)], "cross"
                )
                self.assertTrue(all(r["route"] == "direct" for r in backwards))

    def test_no_link_when_constraints_differ(self):
        a = toy("p8", 13)
        b = toy("p8", 12)
        b["case"]["max_items"] = 0
        e = engine.Engine("cross")
        e.issue(a, 1)
        with self.assertRaises(ValueError):
            e.lookup(b)
        b["digest"] = engine.ch(b["case"])
        for q in (b, toy("p8", 12, base="other"), toy("p9", 12)):
            self.assertEqual(e.lookup(q), ("direct", None))

    def test_certificate_checks(self):
        e = engine.Engine("cross")
        cert, _, _ = e.issue(toy("g8", 3), 1)
        with self.assertRaises(ValueError):
            e.reuse(toy("g8", 4), "loosen", dict(cert, version="obsolete"))
        with self.assertRaises(ValueError):
            e.reuse(toy("g8", 2), "loosen", cert)
        with self.assertRaises(ValueError):
            e.reuse(toy("g8", 3), "identical", dict(cert, answer=1))
        with self.assertRaises(ValueError):
            engine.check_target(dict(cert, witness=[0, 0, 0]), toy("g8", 4), "loosen")
        with self.assertRaises(ValueError):
            engine.Engine("cross").reuse(toy("g8", 4), "loosen", cert)

    def test_unknown_and_resume(self):
        q = toy("g8", 3)
        e = engine.Engine("cross")
        c, n, cursor = e.issue(q, 1, limit=1)
        self.assertEqual((c, n), (None, 1))
        self.assertEqual(e.lookup(toy("g8", 4)), ("direct", None))
        v, w, r, stop = engine.advance(q["task"], q["case"], cursor)
        self.assertEqual((v, w, n + r, stop), engine.advance(q["task"], q["case"]))
        for state in (dict(cursor, done=0), dict(cursor, pending=[])):
            with self.assertRaises(ValueError):
                engine.advance(q["task"], q["case"], state)
        with self.assertRaises(ValueError):
            engine.advance("g8", toy("g8", 4)["case"], cursor)

    def test_identical_only(self):
        xs = stream()
        for m, n in zip(engine.MODES, (8, 4, 2), strict=True):
            log = budget.sweep(xs, m)
            self.assertEqual(sum(r["route"] == "direct" for r in log), n)
            self.assertEqual([r["answer"] for r in log], [True, True, False, False] * 2)
        with self.assertRaises(ValueError):
            budget.order(xs + xs, 0)


class Accounting(unittest.TestCase):
    def test_caps(self):
        xs = stream()
        for m in engine.MODES:
            trace = budget.sweep(xs, m)
            total = sum(r["work"] for r in trace)
            for cap in range(total + 2):
                z = budget.work_stop(xs, m, cap)
                n = z["finished"]
                self.assertEqual(z["used"], min(total, cap))
                self.assertLessEqual(sum(r["work"] for r in trace[:n]), cap)
                if n < len(xs):
                    self.assertGreater(sum(r["work"] for r in trace[: n + 1]), cap)
        for val in (-1, True, 0.1):
            with self.assertRaises(ValueError):
                budget.work_stop(xs, "cross", val)
        with self.assertRaises(ValueError):
            budget.fixed(xs, "direct", len(xs) + 1)

    def test_fixed_matched_sources(self):
        runs = [budget.fixed(stream(), m, 3) for m in engine.MODES]
        self.assertEqual(len({(r["nodes"], r["direct_digest"]) for r in runs}), 1)
        self.assertEqual([len(r["extra"]) for r in runs], [0, 3, 5])

    def test_round_trip(self):
        xs = stream()
        times = budget.measure(xs)
        ctrl = budget.ablate(xs, times)
        bad = {(a["group"], a["id"]) for a in xs[:2]}
        public = aggregate.totals(xs, bad, times, ctrl)
        metrics.validate_pool(public, dict(same=8, hits=2))
        for m in engine.MODES:
            self.assertEqual(metrics.summary(public, "full", 100, m)["bases"], 1)
        with self.assertRaises(ValueError):
            aggregate.totals(xs, {("missing", "key")}, times, ctrl)

    def test_separate_invalid(self):
        pop = aggregate.population(
            [(3, [0, 1, 2, 3, None] + [0] * 43), (1, [None] * 48)]
        )
        self.assertEqual(pop["main"], [44, 1, 1, 1, 1])
        self.assertEqual(metrics.sample(pop, "all")["invalid"], 49)
        self.assertEqual(metrics.sample(pop, "main")["majority"], 2)
        self.assertIsNone(metrics.recall(0, 0))
        self.assertEqual(metrics.recall(0, 4), 0)
        with self.assertRaises(ValueError):
            aggregate.population([(3, [False] * 48)])


class Release(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = metrics.load(ROOT / "results/V0.6_counts.json")

    def test_reject_extra_fields_and_bad_fees(self):
        def full(d):
            return d["pools"]["main"]["rounds"][0]["direct"]

        for mutate in (
            lambda d: d.update(note="sensitive"),
            lambda d: full(d).update(case=2),
            lambda d: full(d)["full"].__setitem__(2, False),
            lambda d: full(d)["time"][1].__setitem__(7, 999999999),
            lambda d: full(d)["work"][1].__setitem__(6, 0),
            lambda d: full(d)["fixed"][0].__setitem__(4, 1),
            lambda d: d["pools"]["main"]["rounds"].pop(),
        ):
            data = copy.deepcopy(self.data)
            mutate(data)
            with self.assertRaises(ValueError):
                report.html(data)
        with self.assertRaises(ValueError):
            metrics.unique([("x", 1), ("x", 2)])

    def test_paired_vs_marginal(self):
        p = self.data["pools"]["main"]
        diff = metrics.paired(p, "full", 100, "ns", baseline="direct")
        self.assertEqual(diff, dict(win=7, tie=0, loss=5, delta=127400))
        self.assertEqual(metrics.summary(p, "full", 100, "cross")["ns"], 8306450)
        self.assertEqual(metrics.summary(p, "full", 100, "direct")["ns"], 8281000)
        self.assertEqual(metrics.cap(p, "time", 25), 2052475)

    def test_diagnostic(self):
        p = self.data["pools"]["all"]
        self.assertEqual(metrics.summary(p, "full", 100, "direct")["hits"], 24)
        self.assertEqual(
            [metrics.summary(p, k, 25, "cross")["bases"] for k in metrics.KINDS[:-1]],
            [5, 8, 8],
        )
        self.assertEqual(
            metrics.paired(p, "time", 25, "bases", baseline="direct")["win"], 0
        )

    def test_public_artifacts(self):
        html = report.html(self.data)
        raw = html.split('id="data" type="application/json">', 1)[1].split(
            "</script>", 1
        )[0]
        self.assertEqual(json.loads(raw), self.data)
        self.assertIn("connect-src 'none'", html)
        self.assertNotIn("fetch(", html)
        self.assertNotIn("http", html.replace("http-equiv", ""))
        svg = ElementTree.fromstring(report.overview(self.data))
        self.assertTrue(svg.tag.endswith("svg"))


if __name__ == "__main__":
    unittest.main()
