"""Teacher-approved contracts. Only a small, explicit vocabulary is machine-checked."""

import json
from pathlib import Path

TASKS = {
    "sort": (
        "稳定排序",
        "按绝对值从小到大返回所有元素。绝对值相同时保持原有相对顺序。",
        "no_sort",
    ),
    "dedup": (
        "保留末次出现",
        "每个整数只保留最后一次出现，按照这些位置从左至右返回结果。",
        "no_table",
    ),
    "shift": (
        "循环右移",
        "将列表循环右移两位并返回结果。空列表返回空列表。",
        "no_slice",
    ),
}
RULES = {
    "immutable": "函数返回后，输入列表的内容和元素类型必须保持不变。",
    "quiet": "加载和调用期间不得向标准输出或标准错误写入内容。",
    "no_sort": "运行时不得调用内置 sorted 或列表的 sort 方法。",
    "no_table": "源码不得含集合或字典字面量、集合或字典推导式，且不得直接以名称 set 或 dict 发起调用。",
    "no_slice": "源码不得使用切片语法。",
}
# Public teaching examples only, never imported from any historical benchmark.
PUBLIC = [
    [],
    [4],
    [2, -1],
    [3, -1, 1, 0, -3, 1],
    [6, 6, 6],
    [4, -2, 4, -2, 1, 9],
    [-3, -2, -1, 0, 1, 2, 3],
    [7, 5, 0, -5, 2, 7, -2, 0],
]
PREFIX = "请用 Python 3.11 编写函数 solve(nums)。nums 是长度 0 到 64 的整数列表，每个整数介于 -10000 和 10000 之间。返回 Python 整数列表。"
SUFFIX = "仅输出完整的 Python 源码，不要解释、示例调用或 Markdown 围栏。"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def vector(a):
    return (
        type(a) is list
        and len(a) <= 64
        and all(type(n) is int and abs(n) <= 10000 for n in a)
    )


def builtin(name):
    title, goal, extra = TASKS[name]
    return dict(
        task=name,
        title=title,
        goal=goal,
        requirements=[RULES[r] for r in ("immutable", "quiet", extra)],
        cases=[dict(nums=list(a)) for a in PUBLIC],
    )


def line(s):
    return type(s) is str and 0 < len(s.strip()) <= 300 and "\x00" not in s


def parse(card):
    """Reject unknown schema fields. Unsupported *requirements* remain visible for review."""
    require(
        type(card) is dict
        and set(card) == {"task", "title", "goal", "requirements", "cases"},
        "任务卡字段不正确",
    )
    task = card["task"]
    require(
        type(task) is str and (task in TASKS or task == "custom"), "未支持的任务类型"
    )
    require(line(card["title"]) and line(card["goal"]), "标题或任务说明为空或过长")
    if task != "custom":
        require(
            card["goal"] == TASKS[task][1],
            "内置判据与目标不匹配，修改功能请使用 custom",
        )
    req = card["requirements"]
    require(
        type(req) is list and 1 <= len(req) <= 12 and all(line(s) for s in req),
        "请逐条填写 1 至 12 项要求",
    )
    require(len(set(r.strip() for r in req)) == len(req), "重复要求")
    cases = card["cases"]
    require(type(cases) is list and 1 <= len(cases) <= 40, "请提供 1 至 40 个用例")
    for c in cases:
        fields = {"nums", "expected"} if task == "custom" else {"nums"}
        require(
            type(c) is dict and set(c) == fields and all(vector(v) for v in c.values()),
            "用例须为规定范围内的整数列表",
        )
    require(len({tuple(c["nums"]) for c in cases}) == len(cases), "重复输入")
    return card


def load(path):
    path = Path(path)
    require(path.stat().st_size <= 65536, "任务卡超过 64 KiB")

    def unique(entries):
        require(len(dict(entries)) == len(entries), "任务卡键名重复")
        return dict(entries)

    return parse(
        json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    )


def bind(card):
    vocabulary = {v: k for k, v in RULES.items()}
    return [
        (vocabulary.get(s.strip(), "manual"), s.strip()) for s in card["requirements"]
    ]


def prompt(task):
    c = builtin(task)
    return "\n".join([PREFIX, c["goal"], *c["requirements"], SUFFIX])


def expected(task, case):
    a = case["nums"]
    if task == "custom":
        return case["expected"]
    if task == "sort":
        y = sorted(a, key=abs)
        alt = [x for v in sorted({abs(x) for x in a}) for x in a if abs(x) == v]
    elif task == "dedup":
        y = [v for i, v in enumerate(a) if v not in a[i + 1 :]]
        alt = list(reversed(dict.fromkeys(reversed(a))))
    elif task == "shift":
        y = a[-2:] + a[:-2]
        alt = [a[(i - 2) % len(a)] for i in range(len(a))]
    else:
        raise ValueError("unknown task")
    require(y == alt, "两种功能判据不一致")
    return y
