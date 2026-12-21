"""Verify the aggregate tables and pair policies before taking medians."""

import hashlib
import json
from itertools import product
from statistics import median

from v06.oracle import require

from .experiment import BUDGETS, MEASURES, METHODS, RATIOS, ROUNDS
from .scheduler import STEP

DIGEST = "d558dd6302b371c46fcb6d3c10a56df2305c50575b4cdad985e40cc9c589be8d"
DIM = ["batch", "layer", "run", "method", "kind", "pct"]
FIELDS = ["cap", *MEASURES]
DENOM = MEASURES[:5]
POOLS = {
    "A": {"main": 0, "fixed": 0, "raw": 3, "v5": 3, "v6": 3, "v6all": 6},
    "B": {"main": 3, "fixed": 2, "raw": 3},
}
TASKS = ("ga", "ca", "pa")
MODELS = ("qwen", "yi")


def keyed(rows, names, axes):
    index = {tuple(r[k] for k in names): r for r in rows}
    require(
        len(rows) == len(index) and set(index) == set(product(*axes)),
        "missing or duplicate coordinate",
    )
    return index


def recruitment(data):
    """Reconcile the two margins of each prompt pair and the group denominators."""
    axes = ("FS", ("total", *TASKS, *MODELS))
    stats = {
        tag: keyed(data[tag]["stats"], ("protocol", "slice"), axes) for tag in "AB"
    }
    pairs = keyed(data["paired"], ("protocol", "slice"), axes)
    for key, pair in pairs.items():
        for phase, metric in [("public", "passed"), ("complete", "full")]:
            both = pair[phase + "_both"]
            only = [pair[phase + "_" + tag + "_only"] for tag in "AB"]
            require(
                both + sum(only) + pair[phase + "_neither"] == pair["n"], "paired count"
            )
            for tag, count in zip("AB", only, strict=True):
                s = stats[tag][key]
                require(
                    s["n"] == pair["n"] and s[metric] == both + count, "paired margin"
                )
                require(
                    s["full"] + s["wrong_only"] + s["invalid_only"] + s["both"]
                    == s["passed"]
                    <= s["n"],
                    "program counts",
                )
    for tab in [pairs, *stats.values()]:
        for proto in "FS":
            total = tab[proto, "total"]
            require(total["n"] == 36, "batch size")
            for axis in (TASKS, MODELS):
                for k, v in total.items():
                    if type(v) is int:
                        require(sum(tab[proto, i][k] for i in axis) == v, "slice sum")
    for tag in "AB":
        b = data[tag]
        groups = keyed(
            b["groups"], ("protocol", "layer"), ("FS", ("main", "fixed", "raw"))
        )
        cards = keyed(b["admission"], ("task", "model"), (TASKS, MODELS))
        for row in cards.values():
            n = row["passed"]
            require(
                n + row["excluded"] == row["requests"] == 6
                and divmod(n, 3) == (row["screened"], row["unused"])
                and row["continuous"] <= row["screened"],
                "public screening",
            )
        for axis in ("task", "model"):
            for k in TASKS if axis == "task" else MODELS:
                require(
                    sum(x["passed"] for x in cards.values() if x[axis] == k)
                    == stats[tag]["F", k]["passed"],
                    "screening margin",
                )
        for (proto, layer), r in groups.items():
            require(
                r["same"] + r["split"] + r["invalid"] == 48 * r["n"]
                and r["shared"] <= r["same"]
                and r["split_error"] <= r["split"]
                and r["majority_error"] == r["shared"] + r["split_error"],
                "vote denominator",
            )
            if layer == "main":
                require(
                    3 * r["n"] + r["leftovers"] == stats[tag][proto, "total"]["passed"],
                    "screened groups",
                )
            elif layer == "raw":
                require(r["n"] == 12, "all groups")
            if proto == "F":
                pop = b["totals"][layer]
                require(
                    (r["same"], r["shared"], r["bases"])
                    == (pop["positions"], pop["hits"], pop["bases"]),
                    "vote margin",
                )
                if layer != "raw":
                    col = "screened" if layer == "main" else "continuous"
                    require(
                        sum(x[col] for x in cards.values()) == r["n"], "group total"
                    )


def check_row(s):
    require(
        all(type(s[k]) is int and s[k] >= 0 for k in FIELDS),
        "nonnegative integer counts",
    )
    require(
        s["bases"] <= s["wrong"] <= s["hits"] <= s["positions"]
        and s["wrong"] <= s["inputs"] <= s["positions"],
        "error counts",
    )
    a, p, r = s["actions"], s["pauses"], s["reuse"]
    require(
        s["inputs"] == a - p + r and s["resumes"] <= p <= a and s["indirect"] <= r,
        "completed inputs",
    )
    require(
        s["units"] == a + s["nodes"] + r
        and a + (STEP - 1) * p <= s["nodes"] <= STEP * a,
        "work accounting",
    )
    if s["kind"] == "full":
        require(s["cap"] == 0, "full cap")
    else:
        require(
            s["ns" if s["kind"] == "time" else "units"] <= s["cap"], "budget overrun"
        )


def paired_delta(xs, ys):
    """Both arrays use the same run index. Do not subtract marginal medians."""
    delta = [a - b for a, b in zip(xs, ys, strict=True)]
    return {
        "win": sum(d > 0 for d in delta),
        "tie": delta.count(0),
        "loss": sum(d < 0 for d in delta),
        "median": median(delta),
        "min": min(delta),
        "max": max(delta),
    }


def analyze_pool(tab, layer, pop):
    summary = []
    contrasts = []
    for kind, pct in BUDGETS:
        samples = {
            m: [tab[layer, r, m, kind, pct] for r in range(ROUNDS)] for m in METHODS
        }
        require(
            len({x["cap"] for rows in samples.values() for x in rows}) == 1,
            "unequal budgets",
        )
        for m, rows in samples.items():
            for r, row in enumerate(rows):
                if kind == "full":
                    require(all(row[k] == pop[k] for k in DENOM), "full population")
                else:
                    next_cut = (
                        (kind, RATIOS[RATIOS.index(pct) + 1])
                        if pct != RATIOS[-1]
                        else ("full", 100)
                    )
                    bigger = tab[layer, r, m, *next_cut]
                    require(
                        all(row[k] <= bigger[k] for k in MEASURES),
                        "inconsistent prefix",
                    )
            summary.append(
                dict(
                    layer=layer,
                    method=m,
                    kind=kind,
                    pct=pct,
                    **{k: median(s[k] for s in rows) for k in FIELDS},
                )
            )
            if m == "rescue" or kind == "full":
                continue
            for k in ("bases", "inputs", "hits"):
                delta = paired_delta(
                    [s[k] for s in samples["rescue"]], [s[k] for s in rows]
                )
                contrasts.append(
                    dict(
                        layer=layer,
                        task="SUM",
                        kind=kind,
                        pct=pct,
                        control=m,
                        metric=k,
                        **delta,
                    )
                )
    return summary, contrasts


def audit_batch(tag, b, rows):
    counts = POOLS[tag]
    live = [layer for layer, n in counts.items() if n]
    require(set(b["totals"]) == set(counts), "population keys")
    for row in rows:
        check_row(row)
    expected = {
        (l, r, m, k, p)
        for l, r, m, (k, p) in product(live, range(ROUNDS), METHODS, BUDGETS)
    }
    tab = {tuple(s[k] for k in DIM[1:]): s for s in rows}
    require(len(tab) == len(rows) and set(tab) == expected, "budget grid")
    full = [s for s in rows if s["kind"] == "full"]
    audit = b["audit"]
    require(
        audit["task_pools"] == sum(counts.values())
        and audit["sweeps"] == sum(counts.values()) * ROUNDS * len(METHODS)
        and audit["budget_rows"] == audit["sweeps"] * len(BUDGETS),
        "sweep count",
    )
    for stat, col in [
        ("paused", "pauses"),
        ("actions", "actions"),
        ("reuses", "reuse"),
    ]:
        require(sum(s[col] for s in full) == audit[stat], "sweep totals")
    require(audit["proofs"] + audit["paused"] == audit["actions"], "proofs")
    limits = keyed(b["limits"], ("layer", "scope"), (counts, ("all", "wrong")))
    mechanism = keyed(
        b["mechanism"], ("layer", "method"), (counts, ("rescue", "cover"))
    )
    summary, pairs = [], []
    for layer, nt in counts.items():
        pop = b["totals"][layer]
        require(
            (pop["inputs"] > 0) == (nt > 0) and (nt or not any(pop.values())),
            "empty pool",
        )
        for scope in ("all", "wrong"):
            z = limits[layer, scope]
            require(
                z["n"] == pop["inputs" if scope == "all" else "wrong"]
                and z["paused"] <= z["n"]
                and z["paused"]
                == sum(
                    z[k] for k in ("direct_only", "alternative_only", "both", "neither")
                ),
                "pause partition",
            )
        for m in ("rescue", "cover"):
            z = mechanism[layer, m]
            require(
                z["changed"] <= z["trajectories"] == nt * ROUNDS
                and z["score_active"] <= z["possible_runs"] <= nt * ROUNDS,
                "trajectory totals",
            )
            subset = [s for s in full if s["method"] == m and s["layer"] == layer]
            require(
                sum(s["actions"] for s in subset) == z["steps"]
                and sum(s["bonuses"] for s in subset) == z["bonus_steps"],
                "reward steps",
            )
        if not nt:
            continue
        if mechanism[layer, "rescue"]["changed"] == 0:
            for s in rows:
                if (
                    s["layer"] == layer
                    and s["method"] == "rescue"
                    and s["kind"] != "time"
                ):
                    other = tab[layer, s["run"], "direct", s["kind"], s["pct"]]
                    require(
                        all(
                            s[k] == other[k]
                            for k in MEASURES
                            if k not in ("ns", "bonuses")
                        ),
                        "identical-order work check",
                    )
        med, paired = analyze_pool(tab, layer, pop)
        summary.extend(med)
        pairs.extend(paired)
    return {**b, "summary": summary, "pairs": pairs}


def analyze(data):
    require(
        set(data) == {"A", "B", "columns", "rows", "paired"}
        and data["columns"] == DIM + FIELDS,
        "release schema",
    )
    recruitment(data)
    rows = [dict(zip(data["columns"], v, strict=True)) for v in data["rows"]]
    require(all(s["batch"] in ("A", "B") for s in rows), "unknown batch")
    return {
        "paired": data["paired"],
        **{
            tag: audit_batch(tag, data[tag], [s for s in rows if s["batch"] == tag])
            for tag in "AB"
        },
    }


def read(path):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(raw).hexdigest() == DIGEST, "published table digest")
    return analyze(json.loads(raw))
