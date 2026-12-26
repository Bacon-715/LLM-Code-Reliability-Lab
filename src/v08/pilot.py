"""Numeric-only pilot release. Hidden inputs, program records and response text are not used."""

import hashlib
import json
from pathlib import Path

from .cards import RULES, TASKS, require
from .protocol import MODELS, plan

SHA = "93a73af439a8c4701a888e5053dfcd3d75d6edbbca61e4baceb5cf0fafaa7977"
FIELDS = set(
    "n matched wrong unknown extra function clear review block full syntax".split()
)


def validate(data):
    require(
        set(data) == {"total", "unique", "tasks", "models", "flags", "elapsed_ms"},
        "pilot fields",
    )
    for v in [
        data["total"],
        data["unique"],
        *data["tasks"].values(),
        *data["models"].values(),
    ]:
        n = v["n"]
        require(
            set(v) == FIELDS and all(type(a) is int and a >= 0 for a in v.values()),
            "counts",
        )
        require(
            v["extra"] + v["clear"] == v["full"]
            and v["full"] + v["function"] + v["review"] == n,
            "program partitions",
        )
        require(
            v["matched"] + v["wrong"] + v["unknown"] == 8 * n
            and v["full"] * 8 <= v["matched"],
            "example counts",
        )
        require(v["syntax"] <= v["review"] and v["block"] <= n, "format counts")
    for key, axis in (("tasks", TASKS), ("models", MODELS)):
        require(set(data[key]) == set(axis), "axis")
        require(
            all(
                sum(r[k] for r in data[key].values()) == v
                for k, v in data["total"].items()
            ),
            "margins",
        )
        require(
            all(r["n"] * len(axis) == len(plan()) for r in data[key].values()), "panel"
        )
    require(
        all(data["unique"][k] <= v for k, v in data["total"].items()), "deduplication"
    )
    require(
        set(data["flags"]) == set(RULES)
        and all(
            type(v) is int and 0 <= v <= data["total"]["extra"]
            for v in data["flags"].values()
        )
        and sum(data["flags"].values()) >= data["total"]["extra"],
        "overlap",
    )
    require(
        set(data["elapsed_ms"]) == {"first", "repeat", "plain"}
        and all(type(v) is int and v > 0 for v in data["elapsed_ms"].values()),
        "elapsed",
    )
    return data


def load():
    raw = (
        (Path(__file__).resolve().parents[2] / "results/V0.8_counts.json")
        .read_bytes()
        .replace(b"\r\n", b"\n")
    )
    require(hashlib.sha256(raw).hexdigest() == SHA, "pilot digest")
    return validate(json.loads(raw))


def aggregate(records, elapsed_ms):
    """Project completed local jobs down to the fixed release schema.

    records maps a planned job ID to (extracted source, extraction mode, summary).
    Deduplication is within a task and uses exact extracted source equality.
    """
    jobs = plan()
    require(set(records) == {j["job_id"] for j in jobs}, "incomplete pilot")
    rows = []
    unique = {}
    flags = dict.fromkeys(RULES, 0)
    for j in jobs:
        source, mode, s = records[j["job_id"]]
        require(mode in ("raw", "block") and type(source) is str, "extraction")
        counts = {
            "n": 1,
            "matched": s["matched"],
            "wrong": s["wrong"],
            "unknown": s["unknown"],
            "block": int(mode == "block"),
            "full": int(s["correct"]),
            "syntax": int(bool(s["first"] and s["first"]["reason"] == "syntax")),
            **{
                k: int(s["category"] == k)
                for k in ("clear", "extra", "function", "review")
            },
        }
        if s["correct"]:
            for c in s["checks"]:
                if c["state"] == "hit":
                    flags[c["rule"]] += 1
        rows.append((j, counts))
        unique.setdefault((j["task"], source), counts)

    def combine(group):
        group = list(group)
        return {key: sum(c[key] for c in group) for key in sorted(FIELDS)}

    def split(key, values):
        return {v: combine(c for j, c in rows if j[key] == v) for v in values}

    return validate(
        {
            "total": combine(c for _, c in rows),
            "unique": combine(unique.values()),
            "tasks": split("task", TASKS),
            "models": split("model", MODELS),
            "flags": flags,
            "elapsed_ms": elapsed_ms,
        }
    )
