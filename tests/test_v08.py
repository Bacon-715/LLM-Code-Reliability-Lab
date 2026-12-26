"""Pure V0.8 checks. No runtime, network or submission execution required."""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from v08 import batch, cards, pilot, protocol, report  # noqa:E402
from v08 import evaluate as ev  # noqa: E402


def tiny():
    return dict(
        task="custom",
        title="Copy",
        goal="Return a copy",
        requirements=list(cards.RULES.values()),
        cases=[dict(nums=[1, 2], expected=[1, 2])],
    )


def trace(**changes):
    return {
        **dict(
            phase="done",
            syntax={},
            calls={},
            changed_at=0,
            after=[1, 2],
            result=[1, 2],
            valid_type=True,
            mutated=False,
            intact=True,
        ),
        **changes,
    }


class Cards(unittest.TestCase):
    def test_stability_last_occurrence_and_wrap(self):
        for task, y in (
            ("sort", [1, -1, 1, 2, -2]),
            ("dedup", [2, -1, 1, -2]),
            ("shift", [1, -2, 2, 1, -1]),
        ):
            self.assertEqual(cards.expected(task, dict(nums=[2, 1, -1, 1, -2])), y)
            self.assertEqual(cards.expected(task, dict(nums=[])), [])
            self.assertEqual(cards.expected(task, dict(nums=[5])), [5])

    def test_preserve_unrecognized_text(self):
        c = tiny()
        c["requirements"].append("Prefer constant space.")
        s = ev.summarize(c, [trace()])
        self.assertEqual(s["category"], "review")
        self.assertEqual(s["checks"][-1]["rule"], "manual")
        self.assertFalse(s["violation"])

    def test_oracle_not_silently_changed(self):
        x = cards.builtin("sort")
        x["goal"] = "sort by value"
        with self.assertRaises(ValueError):
            cards.parse(x)

    def test_type_and_cover_limits(self):
        for value in [[False], [10**6], ["a"], [1] * 65]:
            x = tiny()
            x["cases"][0]["expected"] = value
            with self.assertRaises(ValueError):
                cards.parse(x)
        x = tiny()
        x["cases"] *= 2
        with self.assertRaises(ValueError):
            cards.parse(x)
        with self.assertRaises(ValueError):
            ev.summarize(tiny(), [])

    def test_duplicate_json_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "config.json"
            p.write_bytes(b'{"goal":"x","goal":"y"}')
            with self.assertRaisesRegex(ValueError, "键名重复"):
                cards.load(p)

    def test_fixed_requests(self):
        js = protocol.plan()
        self.assertEqual(len(js), 18)
        self.assertEqual(len({j["seed"] for j in js}), 18)
        self.assertTrue(all(cards.RULES["immutable"] in j["prompt"] for j in js))
        fence = "\x60" * 3
        code = "def solve(nums): pass"
        block = f"{fence}python\n{code}\n{fence}"
        self.assertEqual(protocol.extract(block), (code, "block"))
        self.assertEqual(protocol.extract(block + "\n" + block)[1], "raw")


class Evidence(unittest.TestCase):
    def test_output_consistency_does_not_mask_mutation(self):
        s = ev.summarize(tiny(), [trace(mutated=True, after=[], changed_at=5)])
        self.assertEqual(s["category"], "extra")
        self.assertEqual(s["checks"][0]["line"], 5)
        self.assertTrue(s["correct"])

    def test_multiple_hits_count_one_program(self):
        s = ev.summarize(tiny(), [trace(calls={"sorted": 4, "output": 9})])
        self.assertEqual(
            [v["rule"] for v in s["checks"] if v["state"] == "hit"],
            ["quiet", "no_sort"],
        )
        self.assertEqual(s["category"], "extra")

    def test_sort_syntax_is_only_a_hint(self):
        s = ev.summarize(tiny(), [trace(syntax={"sort_hint": 5})])
        self.assertEqual(s["category"], "review")
        self.assertFalse(s["violation"])

    def test_rule_must_be_selected(self):
        x = tiny()
        x["requirements"] = [cards.RULES["immutable"]]
        self.assertEqual(
            ev.summarize(x, [trace(calls={"sorted": 4})])["category"], "clear"
        )

    def test_error_and_hit_both_retained(self):
        s = ev.summarize(tiny(), [trace(result=[], syntax={"no_slice": 3})])
        self.assertEqual(s["category"], "function")
        self.assertTrue(s["violation"])

    def test_bad_or_missing_observation_not_success(self):
        for v in [
            dict(status="candidate_timeout"),
            dict(status="ok", value=True, observation=dict(phase="done")),
            dict(status="invalid_output"),
        ]:
            s = ev.summarize(tiny(), [ev.transport(v)])
            self.assertEqual((s["category"], s["unknown"]), ("review", 1))
        self.assertEqual(
            ev.summarize(tiny(), [trace(intact=False)])["category"], "review"
        )

    def test_skip_empty_or_oversize(self):
        for s in [None, "", "\0", "x" * (ev.MAX_BYTES + 1)]:
            self.assertEqual(ev.evaluate(None, s, tiny())["category"], "review")


class PrivacyAndCounts(unittest.TestCase):
    def test_release_aggregation_keeps_only_counts(self):
        outcome = ev.summarize(tiny(), [trace(calls={"sort": 2})])
        outcome["matched"] = 8
        records = {
            j["job_id"]: ("same synthetic source", "raw", outcome)
            for j in protocol.plan()
        }
        times = {"first": 7, "repeat": 6, "plain": 5}
        reduced = pilot.aggregate(records, times)
        self.assertNotIn("synthetic source", json.dumps(reduced))
        self.assertEqual(reduced["unique"]["n"], 3)
        self.assertEqual(reduced["flags"]["no_sort"], 18)
        records.popitem()
        with self.assertRaises(ValueError):
            pilot.aggregate(records, times)

    def test_numeric_margins(self):
        data = pilot.load()
        self.assertEqual(data["total"]["full"], 11)
        self.assertEqual(data["unique"]["extra"], 7)
        for key in ["wrong", "full", "matched", "n"]:
            damaged = copy.deepcopy(data)
            damaged["tasks"]["shift"][key] += 1
            with self.assertRaises(ValueError):
                pilot.validate(damaged)

    def test_local_report_has_no_file_or_source_field(self):
        for key in ("source", "path", "sha256", "file"):
            with self.assertRaises(ValueError):
                report.render([{key: "private"}])

    def test_escape_untrusted_requirement(self):
        x = tiny()
        malicious = "</script><img src=x>"
        x["requirements"] = [malicious]
        page = report.render([ev.summarize(x, [trace()])])
        self.assertNotIn(malicious, page)
        self.assertIn("connect-src 'none'", page)
        payload = json.loads(page.split('id="payload">')[1].split("</script>")[0])
        self.assertIsNone(payload["study"])
        self.assertEqual(payload["rows"][0]["checks"][0]["text"], malicious)

    def test_submission_names_and_local_edits(self):
        class NoExecution:
            def run(self, *_):
                return {"status": "ok", "value": True, "observation": trace()}

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(batch, "PRIVATE", Path(tmp) / "batches"),
            patch.object(batch, "runner", return_value=NoExecution()),
        ):
            p = Path(tmp) / "learner_000.py"
            p.write_bytes(b"unused")
            out = batch.grade(tiny(), tmp)
            page = (out / "report.html").read_text(encoding="utf-8")
            self.assertNotIn(p.name, page)
            self.assertNotIn("unused", page)
            self.assertEqual(batch.replay(out, tmp), 1)
            p.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "变化"):
                batch.replay(out, tmp)
            p.write_bytes(b"unused")
            with (out / "task.json").open("ab") as f:
                f.write(b" ")
            with self.assertRaisesRegex(ValueError, "更改"):
                batch.replay(out, tmp)


if __name__ == "__main__":
    unittest.main()
