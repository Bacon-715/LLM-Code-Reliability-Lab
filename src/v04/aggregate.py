"""Compute anonymous V0.4 frequency tables from normalized records in memory.

The release contains only the resulting counts. Inputs to this module are not
serialized. In particular, row identifiers, raw strings and labels do not leave it.
"""

from collections import Counter
from itertools import combinations, product

METHODS = "RBMTH"
SCOPES = ("F_all", "F_public", "S_all", "S_public")
GROUPS = ("g5", "c5", "p5", "qwen", "yi")
KINDS = ("M", "T", "HM", "HT")
FAILURES = ("compile", "exception", "invalid", "timeout")


def require(valid, message):
    if not valid:
        raise ValueError(message)


def status(x):
    if x["value"] is None:
        require(x["outcome"] in FAILURES, "unclassified missing return")
        return x["outcome"]
    require(type(x["value"]) is bool, "not a bool")
    category = "correct" if x["expected"] is x["value"] else "wrong"
    require(category == x["outcome"], "label mismatch")
    return category


def signal(kind, strict, loose):
    """Label-free alert on normalized (strict, loose) outputs."""
    require(kind in ("M", "T"), "unknown relation")
    require(
        all(v is None or type(v) is bool for v in (strict, loose)), "invalid output"
    )
    if strict is None or loose is None:
        return None
    return strict and not loose if kind == "M" else strict == loose


def pair_counts(pairs, kind):
    # Stored order of T adds a constraint. Reverse T before comparing directions.
    counts = {"stable": [0] * 4, "flip": [0] * 3, "missing": [0] * 3}
    alert_programs = set()
    for a, b in pairs:
        if kind == "T":
            a, b = b, a
        truth = (a["expected"], b["expected"])
        require(
            truth != (True, False) and (kind == "M" or truth == (False, True)),
            "relation not certified",
        )
        u, v = a["value"], b["value"]
        flag = signal(kind, u, v)
        if flag is None:
            valid = [r for r in (a, b) if r["value"] is not None]
            i = 0 if not valid else 1 + int(status(valid[0]) == "wrong")
            counts["missing"][i] += 1
            continue
        if flag:
            alert_programs.add(a["job"])
        if truth[0] == truth[1]:
            # Both correct, both wrong, upward, downward.
            i = int(u != truth[0]) if u == v else 2 + int(u)
            counts["stable"][i] += 1
        else:
            # Both correct, both wrong, unchanged.
            i = 2 if u == v else int(u)
            counts["flip"][i] += 1
    return {**counts, "programs": len(alert_programs)}


def grouped(rows):
    groups = {}
    for r in rows:
        k, m, i = r["job"], r["method"], r["seq"]
        require(
            m in tuple("U" + METHODS)
            and type(i) is int
            and 1 <= i <= (2 if m == "U" else 12),
            "slot",
        )
        require(
            r["task"] in GROUPS[:3] and r["model"] in GROUPS[3:], "unexpected group"
        )
        require(type(r["expected"]) is bool, "reference not boolean")
        status(r)
        g = groups.setdefault(k, {name: {} for name in "U" + METHODS})
        require(i not in g[m], "duplicate slot")
        g[m][i] = r
    for g in groups.values():
        require(
            len({(x["task"], x["model"]) for ms in g.values() for x in ms.values()})
            == 1,
            "inconsistent group",
        )
        for m in g:
            require(len(g[m]) == (2 if m == "U" else 12), "incomplete schedule")
            g[m] = [g[m][i] for i in sorted(g[m])]
    return groups


def passes(g):
    return all(status(r) == "correct" for r in g["U"])


def signature(g, include_invalid=False):
    return (
        "".join(
            m
            for m in METHODS
            if any(
                status(x) == "wrong" or (include_invalid and x["value"] is None)
                for x in g[m]
            )
        )
        or "-"
    )


def masks(pop):
    return dict(sorted(Counter(signature(g) for g in pop).items()))


def complete(g):
    return all(r["value"] is not None for m in METHODS for r in g[m])


def budgets(g, m):
    unit = 1 if m in "RB" else 2
    return {i // unit for i, r in enumerate(g[m]) if status(r) == "wrong"}


def mix(pop):
    # One common combination of pair indices is used across all programs.
    options = list(combinations(range(6), 3))
    bad = [(budgets(g, "M"), budgets(g, "T")) for g in pop]
    coverage = Counter(
        sum(bool(a.intersection(i) or b.intersection(j)) for a, b in bad)
        for i, j in product(options, repeat=2)
    )
    return dict(
        histogram=[[n, coverage[n]] for n in sorted(coverage)],
        joint=[
            [x, y, n]
            for (x, y), n in sorted(Counter((len(a), len(b)) for a, b in bad).items())
        ],
    )


def measure(pop, m):
    rows = [r for g in pop for r in g[m]]
    hits = [budgets(g, m) for g in pop]
    wrong = [r for r in rows if status(r) == "wrong"]
    valid = Counter(sum(x["value"] is not None for x in g[m]) for g in pop)
    sizes = Counter(map(len, hits))
    first = Counter(
        min(r["seq"] for r in g[m] if status(r) == "wrong")
        for g, z in zip(pop, hits)
        if z
    )
    failures = Counter(status(x) for x in rows)
    return dict(
        first=[first[i] + first[i + 1] for i in range(1, 13, 2)],
        bad_units=[sizes[i] for i in range(13 if m in "RB" else 7)],
        returns=[valid[i] for i in range(13)],
        false_negative=sum(r["expected"] for r in wrong),
        false_positive=sum(not r["expected"] for r in wrong),
        failures={s: failures[s] for s in FAILURES},
        any_issue=sum(m in signature(g, True) for g in pop),
        cpu_ms=round(sum(r["cpu_ms"] for r in rows)),
        wall_ms=round(sum(r["wall_ms"] for r in rows)),
    )


def summarize(pop):
    subgroups = {}
    for key in GROUPS:
        rows = [g for g in pop if key in (g["U"][0]["task"], g["U"][0]["model"])]
        subgroups[key] = dict(
            n=len(rows),
            detected=[sum(m in signature(g) for g in rows) for m in METHODS],
            union=sum(signature(g) != "-" for g in rows),
        )
    rel = {k: [] for k in KINDS}
    for g in pop:
        for m in "MTH":
            for i in range(0, 12, 2):
                a, b = g[m][i : i + 2]
                kind = m if m != "H" else ("M" if i % 4 == 0 else "T")
                require(
                    a["kind"] == b["kind"] == kind
                    and a["pair"] == b["pair"]
                    and a["pair"],
                    "pair mismatch",
                )
                rel[("H" if m == "H" else "") + kind].append((a, b))
    return dict(
        n=len(pop),
        patterns=masks(pop),
        complete=masks(g for g in pop if complete(g)),
        methods={m: measure(pop, m) for m in METHODS},
        relations={key: pair_counts(v, key[-1]) for key, v in rel.items()},
        groups=subgroups,
        replay=mix(pop),
    )


def aggregate(details):
    require(
        len(details) == 2 * 18 * 62 and {r["protocol"] for r in details} == set("FS"),
        "unexpected record count",
    )
    populations = {p: grouped(r for r in details if r["protocol"] == p) for p in "FS"}
    require(
        len(populations["F"]) == 18
        and populations["F"].keys() == populations["S"].keys(),
        "paired protocols",
    )
    # Both protocols must refer to the same task, model and ordered inputs.
    schedule = {}
    population = Counter()
    for job, g in populations["F"].items():
        t, model = g["U"][0]["task"], g["U"][0]["model"]
        population[t, model] += 1
        for proto in ("F", "S"):
            for m, records in populations[proto][job].items():
                for r in records:
                    fingerprint = (
                        r["expected"],
                        r.get("test"),
                        r["kind"],
                        r.get("pair"),
                    )
                    key = (t, m, r["seq"])
                    require(
                        (r["task"], r["model"]) == (t, model)
                        and schedule.setdefault(key, fingerprint) == fingerprint,
                        "schedule differs by candidate or protocol",
                    )
    require(
        len(population) == 6 and set(population.values()) == {3}, "unbalanced cohorts"
    )
    out = {}
    for name in SCOPES:
        pop = populations[name[0]].values()
        out[name] = summarize([g for g in pop if name.endswith("_all") or passes(g)])
    return out
