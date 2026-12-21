"""Calculate whole-pool totals. No program, input, answer or proof is exported."""

from itertools import accumulate
from statistics import median

from .budget import order
from .engine import MODES, ORDERS, RATIOS, ch
from .oracle import require


def population(groups):
    """Take (number passing both public tests, sequence of wrong counts).

    A missing Boolean is represented by None. All references must be resolved
    before using this function. Unknown references are never scored as wrong.
    """
    hist, main, all_rows = [0] * 4, [0] * 5, [0] * 5
    for passed, counts in groups:
        require(type(passed) is int and 0 <= passed <= 3, "public gate")
        hist[passed] += 1
        require(len(counts) == 48, "incomplete group")
        for c in counts:
            require(c is None or (type(c) is int and 0 <= c <= 3), "invalid category")
            i = 4 if c is None else c
            all_rows[i] += 1
            if passed == 3:
                main[i] += 1
    return dict(hist=hist, main=main, all=all_rows)


def totals(stream, wrong, timing, controls):
    """Score traces after measurement using a set of erroneous position keys.

    Each row contains positions, errors, distinct erroneous inputs, distinct
    erroneous bases, completed solves, completed DFS visits, charged units,
    and elapsed nanoseconds (zero if the experiment does not measure time).
    """
    keys = {(q["group"], q["id"]) for q in stream}
    require(len(keys) == len(stream) and wrong <= keys, "unmatched observations")
    require(len(timing["runs"]) == len(controls["runs"]) == ORDERS, "rounds")
    cal = timing["calibration"]
    require(len(cal) == 3 and median(cal) == timing["time_base_ns"], "calibration")
    rounds = []
    for i, (trial, side) in enumerate(
        zip(timing["runs"], controls["runs"], strict=True)
    ):
        queries = order(stream, i)
        ids = [(q["group"], q["id"]) for q in queries]
        require(
            trial["repeat"] == side["repeat"] == i and ch(ids) == trial["stream_hash"],
            "order",
        )
        rows = {}
        for method in MODES:
            log = trial["logs"][method]
            require([(r["group"], r["id"]) for r in log] == ids, "misaligned trace")
            require(
                all(
                    r["step"] == n
                    and 1 <= r["root"] <= n
                    and r["answer"] is trial["logs"]["direct"][n - 1]["answer"]
                    for n, r in enumerate(log, 1)
                ),
                "trace mismatch",
            )

            def score(entries, solves, nodes, units, ns=0, *, queries=queries, ids=ids):
                errors = [
                    queries[z["step"] - 1]
                    for z in entries
                    if ids[z["step"] - 1] in wrong
                ]
                return [
                    len(entries),
                    len(errors),
                    len({z["digest"] for z in errors}),
                    len({(z["task"], z["base"]) for z in errors}),
                    solves,
                    nodes,
                    units,
                    ns,
                ]

            def prefix(n, billed=None, *, log=log, score=score):
                z = log[:n]
                return score(
                    z,
                    sum(r["route"] == "direct" for r in z),
                    sum(r["nodes"] for r in z),
                    sum(r["work"] for r in z) if billed is None else billed,
                    z[-1]["elapsed_ns"] if z and billed is None else 0,
                )

            rows[method] = dict(full=prefix(len(log)), time=[], work=[], fixed=[])
            spend = list(accumulate(r["work"] for r in log))
            for pct in RATIOS:
                deadline = timing["time_base_ns"] * pct // 100
                rows[method]["time"].append(
                    prefix(sum(r["elapsed_ns"] <= deadline for r in log))
                )
                cap = controls["work_base"] * pct // 100
                w = next(
                    z for z in side["work"] if z["pct"] == pct and z["method"] == method
                )
                require(
                    w["finished"] == sum(s <= cap for s in spend) and w["cap"] == cap,
                    "work mismatch",
                )
                rows[method]["work"].append(prefix(w["finished"], w["used"]))
                f = next(
                    z
                    for z in side["fixed"]
                    if z["pct"] == pct and z["method"] == method
                )
                k = f["queries"]
                direct = trial["logs"]["direct"]
                extra = [direct[j - 1] for j, _, _, _ in f["extra"]]
                require(
                    all(
                        k < j <= len(log)
                        and 1 <= r <= k
                        and val is direct[j - 1]["answer"]
                        for j, r, _, val in f["extra"]
                    ),
                    "incorrect inference",
                )
                require(
                    len({z["step"] for z in extra}) == len(extra), "duplicate extension"
                )
                rows[method]["fixed"].append(
                    score(
                        direct[:k] + extra,
                        k,
                        f["nodes"],
                        len(log) + f["nodes"] + len(extra),
                    )
                )
        rounds.append(rows)
    return dict(calibration=cal, rounds=rounds)
