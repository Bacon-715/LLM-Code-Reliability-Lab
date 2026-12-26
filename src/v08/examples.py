"""Handwritten public demonstrations. None is a response or a training record."""

from .cards import builtin
from .evaluate import evaluate

INSERT = """    acc = []
    for value in nums:
        pos = len(acc)
        while pos and abs(acc[pos-1]) > abs(value):
            pos -= 1
        acc.insert(pos, value)
    return acc"""

EXAMPLES = [
    (
        "sort",
        "extra",
        """def solve(nums):
    arrange = sorted
    return arrange(nums, key=abs)""",
    ),
    (
        "sort",
        "extra",
        """def solve(nums):
    nums.sort(key=abs)
    return list(nums)""",
    ),
    (
        "dedup",
        "extra",
        """def solve(nums):
    keep = {}
    for pos, x in enumerate(nums):
        keep[x] = pos
    return [x for i, x in enumerate(nums)
            if keep[x] == i]""",
    ),
    (
        "shift",
        "extra",
        """def solve(nums):
    return [*nums[-2:], *nums[:-2]]""",
    ),
    (
        "shift",
        "function",
        """def solve(nums):
    rotated = list(nums)
    if rotated:
        rotated.insert(0, rotated.pop())
    return rotated""",
    ),
    (
        "sort",
        "review",
        """def solve(nums):
    def sorted(values):
        return list(values)
    nums = sorted(nums)
"""
        + INSERT,
    ),
    ("sort", "clear", "def solve(nums):\n" + INSERT),
    (
        "shift",
        "extra",
        """def solve(nums):
    data = list(nums)
    for _ in range(2):
        if data:
            data.insert(0, data.pop())
    print(len(data))
    return data""",
    ),
]


def fixture(index):
    task, category, source = EXAMPLES[index]
    card = builtin(task)
    # Put a nontrivial example first for a readable witness in this demo only.
    card["cases"].insert(0, card["cases"].pop(3))
    return card, category, source


def demo(vm):
    rows = []
    for i in range(len(EXAMPLES)):
        card, category, src = fixture(i)
        result = evaluate(vm, src, card)
        if result["category"] != category:
            raise ValueError(f"demo {i + 1} failed")
        rows.append(
            dict(
                id=f"D{i + 1:02d}",
                title=card["title"],
                goal=card["goal"],
                source=src,
                **result,
            )
        )
    return rows
