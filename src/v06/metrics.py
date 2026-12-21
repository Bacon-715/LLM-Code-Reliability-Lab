"""Strict schema checks and paired summaries for the V0.6 release."""

import json
from statistics import median, quantiles

from .engine import MODES, ORDERS, RATIOS
from .oracle import require

LAYERS = ("main", "all")
KINDS = ("time", "work", "fixed", "full")
FIELDS = ("positions", "hits", "inputs", "bases", "solves", "nodes", "units", "ns")


def mapping(x, expected):
    require(
        type(x) is dict and set(x) == set(expected), "unexpected field or missing entry"
    )


def vector(x, n):
    require(
        type(x) is list
        and len(x) == n
        and all(type(v) is int and 0 <= v < 10**12 for v in x),
        "bad numeric vector",
    )


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON field")
    return obj


def load(path):
    data = json.loads(path.read_bytes(), object_pairs_hook=unique)
    validate(data)
    return data


def sample(d, layer):
    c0, c1, c2, c3, invalid = d[layer]
    hist = d["hist"]
    return dict(
        groups=hist[3] if layer == "main" else sum(hist),
        passed=3 * hist[3]
        if layer == "main"
        else sum(i * v for i, v in enumerate(hist)),
        same=c0 + c3,
        hits=c3,
        split=c1 + c2,
        invalid=invalid,
        majority=c2 + c3,
    )


def select(row, kind, pct):
    if kind == "full":
        require(pct == 100, "full sweep")
        return row["full"]
    return row[kind][RATIOS.index(pct)]


def cap(pool, kind, pct):
    full = pool["rounds"][0]["direct"]["full"]
    if kind == "time":
        return median(pool["calibration"]) * pct // 100
    if kind == "work":
        return full[6] * pct // 100
    if kind == "fixed":
        return (full[0] * pct + 99) // 100
    return full[0]


def validate_pool(pool, s):
    mapping(pool, ("calibration", "rounds"))
    vector(pool["calibration"], 3)
    require(min(pool["calibration"]) > 0, "clock")
    rounds = pool["rounds"]
    require(type(rounds) is list and len(rounds) == ORDERS, "round count")
    size = s["same"]
    first = None
    for trial in rounds:
        mapping(trial, MODES)
        for row in trial.values():
            mapping(row, KINDS)
            vector(row["full"], 8)
            for k in KINDS[:-1]:
                require(
                    type(row[k]) is list and len(row[k]) == len(RATIOS), "budget grid"
                )
                for v in row[k]:
                    vector(v, 8)
        d, e, r = [trial[m]["full"] for m in MODES]
        require(
            d[0] == size and d[1] == s["hits"] and d[:4] == e[:4] == r[:4],
            "coverage mismatch",
        )
        require(
            0 < d[0]
            and d[4] == size
            and 0 < r[4] <= e[4] <= d[4]
            and r[5] <= e[5] <= d[5],
            "full costs",
        )
        require(d[2] <= e[4] <= 288 and d[3] <= 48, "distinct totals")
        if first is None:
            first = (d[:7], e[:7])
        require(first == (d[:7], e[:7]), "order-dependent baseline")
        for method in MODES:
            row = trial[method]
            full = row["full"]
            for kind in KINDS:
                previous = [0] * 8
                for pct in (100,) if kind == "full" else RATIOS:
                    v = select(row, kind, pct)
                    n, h, inputs, bases, solves, nodes, units, ns = v
                    require(
                        0 <= bases <= inputs <= h <= n <= size
                        and bool(bases) == bool(h),
                        "inconsistent detections",
                    )
                    require(
                        all(v[i] <= full[i] for i in range(4))
                        and n - h <= size - full[1],
                        "out of pool",
                    )
                    require(
                        nodes >= solves
                        and 0 <= solves <= n
                        and (n == 0) == (solves == 0),
                        "search cost",
                    )
                    require(
                        all(v[i] >= previous[i] for i in range(8)), "decreasing prefix"
                    )
                    previous = v
                    limit = cap(pool, kind, pct)
                    cost = n + nodes + (n - solves)
                    if method == "direct":
                        require(n == solves, "reuse in direct baseline")
                    if kind == "fixed":
                        require(
                            solves == limit
                            and nodes == select(trial["direct"], kind, pct)[5],
                            "unequal queries",
                        )
                        require(
                            units == size + nodes + n - solves and ns == 0, "fixed fees"
                        )
                    else:
                        require(solves <= full[4] and nodes <= full[5], "prefix costs")
                        if kind == "work":
                            require(
                                ns == 0 and cost <= units == min(limit, full[6]),
                                "unit budget",
                            )
                            require(
                                (full[6] <= limit) == (n == size), "work completion"
                            )
                        else:
                            require(
                                units == cost and (ns > 0) == (n > 0) and ns <= full[7],
                                "unbilled cost",
                            )
                            if kind == "time":
                                require(
                                    ns <= limit and (full[7] <= limit) == (n == size),
                                    "deadline",
                                )
                        if n == size:
                            require(
                                v[:7] == full[:7]
                                and (kind == "work" or v[7] == full[7]),
                                "prefix endpoint",
                            )
            require(full[7] > 0, "empty timing")
        for i in range(4):
            a, b, c = [trial[m]["fixed"][i] for m in MODES]
            require(
                all(a[j] <= b[j] <= c[j] for j in range(4)), "non-nested fixed sets"
            )
            if i == 3:
                require(a == b == c and a[:7] == d[:7], "fixed endpoint")
        # All strategies use one common order, so equally long prefixes must
        # yield equal scores even when stopped under different budget models.
        by_length = {}
        for method in MODES:
            for v in trial[method]["work"] + trial[method]["time"]:
                require(
                    by_length.setdefault(v[0], v[:4]) == v[:4],
                    "different scores for equal prefixes",
                )

        last = [0] * 4
        for length in sorted(by_length):
            cur = by_length[length]
            require(
                all(0 <= cur[i] - last[i] <= length - last[0] for i in range(1, 4)),
                "different order",
            )
            last = cur


def validate(data):
    mapping(data, ("collection", "population", "pools"))
    vector(data["collection"], 4)
    count, reused, executions, limited = data["collection"]
    require(
        count == 108
        and reused <= count
        and limited <= count
        and executions == (2 * count - reused) * 50,
        "sample count",
    )
    mapping(data["population"], ("F", "S"))
    for pop in data["population"].values():
        mapping(pop, ("hist", "main", "all"))
        vector(pop["hist"], 4)
        require(sum(pop["hist"]) == 36, "group count")
        for scope in LAYERS:
            vector(pop[scope], 5)
            require(sum(pop[scope]) == 48 * sample(pop, scope)["groups"], "group size")
        require(
            all(a <= b for a, b in zip(pop["main"], pop["all"], strict=True)),
            "not a subset",
        )
    mapping(data["pools"], LAYERS)
    for layer in LAYERS:
        validate_pool(data["pools"][layer], sample(data["population"]["F"], layer))
    for method in ("direct", "exact"):
        a, b = [data["pools"][scope]["rounds"][0][method]["full"] for scope in LAYERS]
        require(all(x <= y for x, y in zip(a[:7], b[:7], strict=True)), "pool subset")


def series(pool, kind, pct, method, field):
    i = FIELDS.index(field)
    return [select(t[method], kind, pct)[i] for t in pool["rounds"]]


def summary(pool, kind, pct, method):
    return {f: median(series(pool, kind, pct, method, f)) for f in FIELDS}


def quartiles(values):
    return quantiles(values, n=4, method="inclusive")


def paired(pool, kind, pct, field, method="cross", baseline="exact"):
    a, b = [series(pool, kind, pct, m, field) for m in (method, baseline)]
    # Positive means more detections or smaller cost, according to the field.
    diff = [x - y if field in FIELDS[:4] else y - x for x, y in zip(a, b, strict=True)]
    return dict(
        win=sum(v > 0 for v in diff),
        tie=diff.count(0),
        loss=sum(v < 0 for v in diff),
        delta=median(diff),
    )


def recall(found, total):
    require(0 <= found <= total, "recall bounds")
    return None if total == 0 else found / total
