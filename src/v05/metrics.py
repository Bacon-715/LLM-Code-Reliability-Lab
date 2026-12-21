"""Validate the public release schema and derive metrics from frequency tables."""

import hashlib
import json
from decimal import ROUND_HALF_UP, Decimal

from .aggregate import POSITIONS, SCOPES, require

DIGEST = "7083ced28071b15de83a35d4110cadfc5946a5b00cb51e7fb5cfb125e46c0eb5"
SENSITIVITY = "without_cross_group_repeats"
POLICIES = ("public", "split", "mono", "union", "full")


def load(path):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(raw).hexdigest() == DIGEST, "unexpected public data digest")
    return json.loads(raw)


def percent(x, n):
    if not n:
        return "—"
    return (
        str(
            (Decimal(x * 100) / Decimal(n)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        )
        + "%"
    )


def fields(d, names):
    require(type(d) is dict and d.keys() == set(names), "unexpected publication fields")


def count(x):
    require(type(x) is int and 0 <= x <= 7200, "expected a bounded nonnegative count")
    return x


def vector(v, n):
    require(type(v) is list and len(v) == n, "wrong vector length")
    return sum(count(x) for x in v)


def matrix(v, m, n):
    require(type(v) is list and len(v) == m, "wrong matrix height")
    return sum(vector(u, n) for u in v)


def selected(bins, policy):
    """Select by split and alert only. Outcome labels are for scoring."""
    require(policy in POLICIES, "unknown policy")
    taken = []
    for n, pair in enumerate(bins):
        split = n in (1, 2)
        no_signal, signal = pair
        if policy == "full" or (policy in ("split", "union") and split):
            taken.append(no_signal + signal)
        elif policy in ("mono", "union"):
            taken.append(signal)
        else:
            taken.append(0)
    return {"review": sum(taken), "found": sum(taken[2:]), "shared": taken[3]}


def scope(row):
    fields(row, ("groups", "bins", "spread", "unknown", "invalid"))
    groups = count(row["groups"])
    invalid = count(row["invalid"])
    unknown = vector(row["unknown"], 2)
    bins = row["bins"]
    known = matrix(bins, 4, 2)
    require(known + unknown + invalid == groups * POSITIONS, "group size mismatch")
    right, minority, majority, shared = map(sum, bins)
    spread = row["spread"]
    vector(spread, 5)
    hit_groups, tasks, inputs, bases, group_bases = spread
    require(
        tasks <= min(hit_groups, 6)
        and hit_groups <= min(groups, group_bases)
        and tasks <= bases <= 8 * tasks
        and group_bases <= 8 * hit_groups
        and bases <= inputs <= 6 * bases
        and inputs <= shared
        and bases <= group_bases <= shared <= 6 * group_bases
        and shared <= inputs * hit_groups,
        "impossible overlap",
    )
    return {
        "groups": groups,
        "positions": groups * POSITIONS,
        "known": known,
        "invalid": invalid,
        "unknown": unknown,
        "split": minority + majority,
        "same": right + shared,
        "shared": shared,
        "vote_wrong": majority + shared,
        "spread": spread,
        "distribution": [right, minority, majority, shared],
        "screens": {p: selected(bins, p) for p in POLICIES},
    }


def check_protocol(data):
    fields(
        data,
        (
            *SCOPES,
            SENSITIVITY,
            "arms",
            "distinct_sources",
            "distinct_triples",
            "paired",
            "passed_histogram",
            "programs",
            "reasons",
            "transitions",
            "unmatched",
        ),
    )
    h = data["passed_histogram"]
    require(vector(h, 4) == 24 and vector(data["programs"], 3) == 72, "public totals")
    passed, wrong, missing = data["programs"]
    require(sum(i * n for i, n in enumerate(h)) == passed, "pass histogram")
    require(vector(data["reasons"], 3) == 24 - h[3], "excluded totals")
    w, m, both = data["reasons"]
    require(
        w + both <= wrong <= 3 * w + 2 * both
        and m + both <= missing <= 3 * m + 2 * both,
        "failure groups",
    )
    matrix(data["arms"], 2, 2)
    (pa, ga), (pb, gb) = data["arms"]
    require(
        pa + pb == passed
        and ga + gb == h[3]
        and all(3 * g <= p <= 24 + g and g <= 12 for p, g in data["arms"]),
        "arm totals",
    )
    require(vector(data["paired"], 4) == 12, "pair count")
    _, a, b, both = data["paired"]
    require((ga, gb) == (a + both, b + both), "pair gate")
    n = matrix(data["transitions"], 4, 4)
    require(n + count(data["unmatched"]) == both * POSITIONS, "joint comparison")
    require(
        1 <= count(data["distinct_sources"]) <= 72
        and count(data["distinct_triples"]) <= h[3],
        "source counts",
    )
    out = {k: scope(data[k]) for k in (*SCOPES, SENSITIVITY)}
    require(out["main"]["groups"] == h[3] and out["all"]["groups"] == 24, "main cohort")
    for field in ("groups", "invalid", "unknown", "known"):
        require(
            out["all"][field] == out["main"][field] + out["excluded"][field],
            "cohort totals",
        )
    for name in ("unknown", "spread"):
        for x, y, total in zip(*(data[l][name] for l in ("main", "excluded", "all"))):
            require(
                max(x, y) <= total <= x + y and (name != "unknown" or total == x + y),
                "overlap across cohorts",
            )
    clean = data[SENSITIVITY]
    require(
        clean["groups"] <= h[3] and clean["invalid"] <= data["main"]["invalid"],
        "sensitivity subset",
    )
    require(
        all(
            v <= u
            for k in ("spread", "unknown")
            for u, v in zip(data["main"][k], clean[k])
        ),
        "subset overlaps",
    )
    tr = data["transitions"]
    for i in range(4):
        for j in range(2):
            x, y, total, z = (data[k]["bins"][i][j] for k in (*SCOPES, SENSITIVITY))
            require(z <= x and x + y == total, "split counts")
        require(
            sum(tr[i]) + sum(row[i] for row in tr) <= out["main"]["distribution"][i],
            "paired marginals",
        )
    out["comparison"] = {
        "pairs": both,
        "comparable": n,
        "equal": sum(
            v
            for i, row in enumerate(tr)
            for j, v in enumerate(row)
            if (i < 2) == (j < 2)
        ),
        "lost_signal": tr[2][3],
        "gained_signal": tr[3][2],
    }
    return out


def evaluate(data):
    fields(data, ("F", "S", "collection", "reuse"))
    vector(data["collection"], 4)
    attempts, reused, runs, limits = data["collection"]
    require(
        attempts == 72
        and reused <= 72
        and limits <= 72
        and runs == (144 - reused) * 50,
        "execution totals",
    )
    out = {p: check_protocol(data[p]) for p in ("F", "S")}
    require(vector(data["reuse"], 3) == out["F"]["main"]["same"], "replay accounting")
    return out
