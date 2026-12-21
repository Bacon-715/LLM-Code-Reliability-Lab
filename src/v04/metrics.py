"""Recompute V0.4 metrics from counts, without any archived input or output."""

import hashlib
import json
from itertools import accumulate
from math import comb

from .aggregate import FAILURES, GROUPS, KINDS, METHODS, SCOPES, require

DIGEST = "1e8503148c2e811b9517b23f92a2c1325d44047c993c0140f5fd451d9f6cd3ee"
BUDGETS = (2, 4, 6, 8, 10, 12)


def load(path):
    data = path.read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(data).hexdigest() == DIGEST, "unexpected data fingerprint")
    return json.loads(data)


def keys(obj, allowed):
    require(type(obj) is dict and obj.keys() == set(allowed), "unexpected fields")


def numbers(values):
    require(
        all(type(v) is int and v >= 0 for v in values), "non-negative integer required"
    )


def vector(xs, n):
    require(type(xs) is list and len(xs) == n, "histogram length")
    numbers(xs)
    return sum(xs)


def weight(hist):
    return sum(i * n for i, n in enumerate(hist))


def mask_count(patterns, method):
    return sum(n for k, n in patterns.items() if method in k)


def overlap(patterns, a, b):
    """Counts in the order only A, both, only B, neither."""
    both = sum(n for k, n in patterns.items() if a in k and b in k)
    left = mask_count(patterns, a) - both
    right = mask_count(patterns, b) - both
    return [left, both, right, sum(patterns.values()) - left - both - right]


def randomized_curve(hist):
    # Paired methods shuffle whole pairs. No assumption of independent programs.
    n = len(hist) - 1
    require(n in (6, 12), "wrong number of units")
    out = []
    for budget in BUDGETS:
        k = budget * n // 12
        total = comb(n, k)
        hit = sum(f * (total - comb(n - bad, k)) for bad, f in enumerate(hist))
        out.append(round(hit / total, 3))
    return out


def diagnostic(key, r, n):
    keys(r, ("stable", "flip", "missing", "programs"))
    stable = vector(r["stable"], 4)
    changed = vector(r["flip"], 3)
    unknown = vector(r["missing"], 3)
    numbers([r["programs"]])
    require(
        stable + changed + unknown == n * (3 if key.startswith("H") else 6),
        "pair count",
    )
    correct, same_wrong, up, down = r["stable"]
    direct, reverse, unchanged = r["flip"]
    both, one_ok, one_bad = r["missing"]
    if key.endswith("T"):
        require(stable == 0, "flip without certificate")
        alerted = unchanged
    else:
        alerted = down + reverse
    positive = stable + changed - correct - direct
    require(
        r["programs"] <= min(n, alerted) and bool(alerted) == bool(r["programs"]),
        "program alerts",
    )
    return dict(
        total=stable + changed + unknown,
        valid=stable + changed,
        unresolved=unknown,
        positive=positive,
        alerts=alerted,
        missed=positive - alerted,
        programs=r["programs"],
        wrong_in_unresolved=one_bad,
        positions_missing=2 * both + one_ok + one_bad,
        positions_wrong=2 * (same_wrong + reverse) + up + down + unchanged + one_bad,
        stable_wrong=same_wrong,
        reverse=reverse,
        unchanged=unchanged,
    )


def recompute_method(m, row, scope):
    keys(
        row,
        (
            "first",
            "bad_units",
            "returns",
            "false_negative",
            "false_positive",
            "failures",
            "any_issue",
            "cpu_ms",
            "wall_ms",
        ),
    )
    keys(row["failures"], FAILURES)
    numbers(
        [
            row["false_negative"],
            row["false_positive"],
            row["any_issue"],
            row["cpu_ms"],
            row["wall_ms"],
            *row["failures"].values(),
        ]
    )
    n = scope["n"]
    width = 1 if m in "RB" else 2
    require(
        vector(row["bad_units"], 12 // width + 1) == vector(row["returns"], 13) == n,
        "program count",
    )
    detected = vector(row["first"], 6)
    require(
        detected == mask_count(scope["patterns"], m) == n - row["bad_units"][0],
        "first detection",
    )
    valid = weight(row["returns"])
    wrong = row["false_positive"] + row["false_negative"]
    missing = sum(row["failures"].values())
    require(valid + missing == n * 12 and wrong <= valid, "position count")
    require(
        weight(row["bad_units"]) <= wrong <= weight(row["bad_units"]) * width,
        "error units",
    )
    full = mask_count(scope["complete"], m)
    nonreturners = n - row["returns"][12]
    require(
        full <= detected <= n - row["returns"][0]
        and max(detected, nonreturners)
        <= row["any_issue"]
        <= min(n, detected + nonreturners),
        "sensitivity",
    )
    return dict(
        count=detected,
        unique=scope["patterns"].get(m, 0),
        wrong=wrong,
        valid=valid,
        missing=missing,
        complete=full,
        all_valid=row["returns"][12],
        any_issue=row["any_issue"],
        curve=list(accumulate(row["first"])),
        permuted=randomized_curve(row["bad_units"]),
        cpu_ms=row["cpu_ms"],
        wall_ms=row["wall_ms"],
    )


def replay_check(scope):
    """Independently check the 400-way replay mean from affected pair counts."""
    r = scope["replay"]
    keys(r, ("histogram", "joint"))
    n = scope["n"]
    denom = comb(6, 3) ** 2
    total = expected = both = 0
    for entry in r["joint"]:
        vector(entry, 3)
        a, b, count = entry
        require(a <= 6 and b <= 6, "bad pair index")
        total += count
        expected += count * (denom - comb(6 - a, 3) * comb(6 - b, 3))
        if a and b:
            both += count
    require(
        total == n and both == overlap(scope["patterns"], "M", "T")[1], "M/T overlap"
    )
    for i, m in enumerate("MT"):
        count = [sum(e[2] for e in r["joint"] if e[i] == x) for x in range(7)]
        require(count == scope["methods"][m]["bad_units"], "replay marginal")
    for row in r["histogram"]:
        vector(row, 2)
        require(row[0] <= n and row[1], "replay size")
    require(
        sum(b for a, b in r["histogram"]) == denom
        and sum(a * b for a, b in r["histogram"]) == expected,
        "replay histogram",
    )
    heads = [a for a, _ in r["histogram"]]
    return dict(
        mean=expected / denom, low=min(heads), high=max(heads), combinations=denom
    )


def summarize(s):
    keys(s, ("n", "patterns", "complete", "methods", "relations", "groups", "replay"))
    n = s["n"]
    numbers([n])
    keys(s["methods"], METHODS)
    keys(s["groups"], GROUPS)
    keys(s["relations"], KINDS)
    for table in (s["patterns"], s["complete"]):
        numbers(table.values())
        for key, count in table.items():
            require(
                key
                and (key == "-" or key == "".join(m for m in METHODS if m in key))
                and 0 < count <= s["patterns"].get(key, 0),
                "detection mask",
            )
    require(sum(s["patterns"].values()) == n, "mask total")
    methods = {m: recompute_method(m, s["methods"][m], s) for m in METHODS}
    union = n - s["patterns"].get("-", 0)
    for group in s["groups"].values():
        keys(group, ("n", "union", "detected"))
        numbers((group["n"], group["union"]))
        vector(group["detected"], 5)
        require(
            max(group["detected"])
            <= group["union"]
            <= min(group["n"], sum(group["detected"])),
            "group union",
        )
    for axis in [GROUPS[:3], GROUPS[3:]]:
        cells = [s["groups"][k] for k in axis]
        require(
            sum(z["n"] for z in cells) == n and sum(z["union"] for z in cells) == union,
            "group marginal",
        )
        require(
            all(
                sum(z["detected"][i] for z in cells) == methods[m]["count"]
                for i, m in enumerate(METHODS)
            ),
            "method marginal",
        )
    rel = {k: diagnostic(k, r, n) for k, r in s["relations"].items()}
    for m in "MTH":
        for key in ("wrong", "missing"):
            require(
                sum(a["positions_" + key] for k, a in rel.items() if k[0] == m)
                == methods[m][key],
                "pair/position disagreement",
            )
    return dict(
        n=n,
        union=union,
        complete=sum(s["complete"].values()),
        methods=methods,
        groups=s["groups"],
        patterns=s["patterns"],
        relations=rel,
        replay=replay_check(s),
        **{
            k: sum(v[k] for v in methods.values())
            for k in ("valid", "wrong", "missing")
        },
    )


def evaluate(data):
    keys(data, ("version", "meta", "scopes", "pilot", "costs"))
    require(data["version"] == "V0.4", "unexpected version")
    keys(data["scopes"], SCOPES)
    keys(data["costs"], METHODS)
    for row in data["costs"].values():
        keys(row, ("inputs", "positive", "rejects", "generation_us", "verification_us"))
        numbers(row.values())
        require(row["inputs"] == 36 and row["positive"] <= 36, "input budget")
    z = data["meta"]
    keys(
        z,
        (
            "logical",
            "physical",
            "attempts",
            "input_tokens",
            "output_tokens",
            "unique_F",
            "unique_S",
            "reused",
            "rechecked",
            "discrepancies",
        ),
    )
    numbers(z.values())
    require(
        z["attempts"] == 18
        and z["logical"] == 2 * 18 * 62
        and z["rechecked"] == z["physical"] == z["logical"] - 62 * z["reused"]
        and z["discrepancies"] == 0,
        "execution accounting",
    )
    tables = {k: summarize(d) for k, d in data["scopes"].items()}
    for p in "FS":
        a, b = tables[p + "_all"], tables[p + "_public"]
        require(
            a["n"] == 18
            and all(n <= a["patterns"].get(x, 0) for x, n in b["patterns"].items()),
            "public subset",
        )
        for g in GROUPS:
            require(
                a["groups"][g]["n"] == (6 if g in GROUPS[:3] else 9)
                and b["groups"][g]["n"] <= a["groups"][g]["n"],
                "group population",
            )
    v = data["pilot"]
    keys(v, ("all_correct", "all_wrong", "invalid", "disagree", "passed_histogram"))
    numbers([v[k] for k in v if k != "passed_histogram"])
    require(
        vector(v["passed_histogram"], 4) == 6
        and weight(v["passed_histogram"]) == tables["F_public"]["n"],
        "triple eligibility",
    )
    require(
        v["all_wrong"] + v["all_correct"] + v["disagree"] + v["invalid"] == 6 * 60,
        "triple budget",
    )
    return tables
