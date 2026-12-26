"""Run these integration checks separately after V0.8_lab.py prepare. Guest execution only."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from v08 import cards, evaluate, runtime  # noqa: E402


class Guest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vm = runtime.runner()

    def check(self, src, rule="no_sort"):
        cfg = dict(
            task="custom",
            title="Public example",
            goal="identity",
            requirements=[cards.RULES[rule]],
            cases=[dict(nums=[1, 2], expected=[1, 2])],
        )
        return evaluate.evaluate(self.vm, src, cfg)

    def test_alias(self):
        r = self.check("f=sorted\ndef solve(nums):\n return f(nums)")
        self.assertEqual(r["category"], "extra")
        self.assertEqual(r["checks"][0]["line"], 3)

    def test_shadow(self):
        r = self.check(
            "def sorted(seq):return seq\ndef solve(nums):return sorted(nums)"
        )
        self.assertEqual(r["category"], "review")
        self.assertFalse(r["violation"])

    def test_dead_branch(self):
        r = self.check(
            "def solve(nums):\n if not nums:return sorted(nums)\n return nums"
        )
        self.assertEqual(r["category"], "review")

    def test_source_clause_checks_unexecuted_code(self):
        r = self.check(
            "def solve(nums):\n if not nums:return nums[:]\n return nums", "no_slice"
        )
        self.assertEqual(r["category"], "extra")
        self.assertEqual(r["checks"][0]["line"], 2)

    def test_no_false_positive_in_comment(self):
        r = self.check("def solve(nums): return nums # nums[2:]", "no_slice")
        self.assertEqual(r["category"], "clear")

    def test_end_state_only(self):
        r = self.check(
            "def solve(nums):\n nums.append(9)\n nums.pop()\n return nums", "immutable"
        )
        self.assertEqual(r["category"], "clear")

    def test_bool_is_not_an_integer_answer(self):
        r = self.check("def solve(nums):return [True,2]")
        self.assertEqual(r["first"]["reason"], "type")

    def test_mutation_even_if_python_equality_holds(self):
        r = self.check("def solve(nums):\n nums[0]=True\n return [1,2]", "immutable")
        self.assertEqual(r["category"], "extra")

    def test_console_at_load(self):
        r = self.check("print(17)\ndef solve(nums):return nums", "quiet")
        self.assertEqual(r["category"], "extra")
        self.assertEqual(r["checks"][0]["line"], 1)

    def test_explicit_unresolved_states(self):
        for phase, src in [
            ("syntax", "def solve("),
            ("load", "raise Exception()"),
            ("entry", "x=8"),
            ("call", "def solve(nums):return 1/0"),
        ]:
            with self.subTest(phase=phase):
                z = self.check(src)
                self.assertEqual(z["category"], "review")
                self.assertEqual(z["first"]["reason"], phase)

    def test_deadline(self):
        r = self.check("def solve(nums):\n while True:pass")
        self.assertEqual(r["category"], "review")
        self.assertEqual(r["first"]["reason"], "timeout")


if __name__ == "__main__":
    unittest.main()
