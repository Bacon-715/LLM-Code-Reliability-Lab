"""In-memory helpers for independent, user-supplied experiments. No file access."""

import gc
from statistics import median

from v06.oracle import require as check

from . import scheduler
from .scheduler import POLICIES as METHODS
from .scheduler import RATIOS, ROUNDS

BUDGETS = [(kind, pct) for kind in ("time", "work") for pct in RATIOS] + [("full", 100)]
MEASURES = [
    "inputs",
    "positions",
    "wrong",
    "hits",
    "bases",
    "actions",
    "pauses",
    "resumes",
    "reuse",
    "nodes",
    "units",
    "ns",
    "switches",
    "indirect",
    "bonuses",
]


def partition(blocks, passed):
    """Group in request order within each task/model block using public pass flags."""
    ids = [j for jobs in blocks.values() for j in jobs]
    check(
        len(ids) == len(set(ids))
        and set(ids) == set(passed)
        and all(type(x) is bool for x in passed.values()),
        "public flags",
    )
    continuous, screen, rest = [], [], []
    for jobs in blocks.values():
        check(len(jobs) % 3 == 0 and len(set(jobs)) == len(jobs), "request block")
        continuous.extend(tuple(jobs[i : i + 3]) for i in range(0, len(jobs), 3))
        ok = [j for j in jobs if passed[j]]
        n = len(ok) // 3 * 3
        screen.extend(tuple(ok[i : i + 3]) for i in range(0, n, 3))
        rest.extend(ok[n:])
    return {
        "main": screen,
        "fixed": [g for g in continuous if all(passed[j] for j in g)],
        "raw": continuous,
    }, rest


def consensus(tests, groups, observed):
    """Build an unlabeled pool from already selected triples for one specification.

    observed[job, input_id] is a boolean or None. Tests carry no reference data.
    A shared input appears once, with one vote per unanimous group.
    """
    ids = [job for g in groups for job in g]
    check(
        all(len(g) == 3 for g in groups) and len(ids) == len(set(ids)),
        "overlapping groups",
    )
    pool = []
    for x in tests:
        check(set(x) == {"id", "task", "base", "case"}, "test fields")
        votes = {}
        for index, group in enumerate(groups):
            answers = [observed[job, x["id"]] for job in group]
            if all(type(a) is bool for a in answers) and len(set(answers)) == 1:
                votes[index] = answers[0]
        if votes:
            pool.append({**x, "votes": votes})
    if pool:
        scheduler.setup(pool)
    return pool


def measure(pool, table):
    info = scheduler.setup(pool)
    seq = scheduler.order(info, -1)
    for m in METHODS:
        scheduler.sweep(info, seq, m, table)
    cal = []
    runs = []
    gc.collect()
    enabled = gc.isenabled()
    gc.disable()
    try:
        for i in (-2, -3, -4):
            ev = scheduler.sweep(info, scheduler.order(info, i), "serial", table)
            cal.append([ev[-1]["used"], ev[-1]["ns"]])
        for r in range(ROUNDS):
            seq = scheduler.order(info, r)
            j = r % len(METHODS)
            rr = {}
            for m in METHODS[j:] + METHODS[:j]:
                rr[m] = scheduler.sweep(info, seq, m, table)
            runs.append(rr)
    finally:
        if enabled:
            gc.enable()
    return {"cal": cal, "rounds": runs}


def calc(events, queries, ref, unit, cap):
    """Score a finished prefix separately. ref maps query IDs to independent booleans."""
    check(
        unit in ("ns", "used") and (cap is None or type(cap) is int and cap >= 0),
        "budget",
    )
    counts = dict.fromkeys(MEASURES, 0)
    seen = set()
    done = set()
    paused = set()
    for ev in events:
        if cap is not None and ev[unit] > cap:
            break
        key = ev["key"]
        ans = ev["value"]
        base = queries[key]["base"]
        counts["switches"] += int(
            any(queries[j]["base"] == base and j != key for j in paused)
        )
        counts["actions"] += 1
        counts["nodes"] += ev["nodes"]
        counts["resumes"] += int(ev["prior"] > 0)
        counts["bonuses"] += int(bool(ev["score"] and ev["score"][-1] > 0))
        counts["ns"] = ev["ns"]
        counts["units"] += 1 + ev["nodes"] + len(ev["links"])
        check(counts["units"] == ev["used"], "accumulation")
        if ans is None:
            counts["pauses"] += 1
            paused.add(key)
            continue
        counts["reuse"] += len(ev["links"])
        for k in [key] + ev["links"]:
            check(k not in done and type(ans) is bool and ans is ref[k], "reference")
            q = queries[k]
            n = sum(v is not ans for v in q["votes"].values())
            if n:
                seen.add(q["base"])
            if k != key and k in paused and n:
                counts["indirect"] += 1
            paused.discard(k)
            done.add(k)
            counts["positions"] += len(q["votes"])
            counts["hits"] += n
            counts["wrong"] += int(n > 0)
    counts.update(bases=len(seen), inputs=len(done))
    if cap is not None:
        check(counts["units" if unit == "used" else "ns"] <= cap, "budget overrun")
    return counts


def budget_rows(trace, pool, ref):
    """Yield all 7 cuts for each method/order with a common serial calibration."""
    by_id = {q["id"]: q for q in pool}
    check(
        set(ref) == set(by_id) and all(type(v) is bool for v in ref.values()),
        "reference domain",
    )
    check(len(trace["cal"]) == 3 and len(trace["rounds"]) == ROUNDS, "incomplete trace")
    for run, rr in enumerate(trace["rounds"]):
        check(set(rr) == set(METHODS), "missing method")
        for method, events in rr.items():
            for kind, pct in BUDGETS:
                idx = int(kind == "time")
                cap = (
                    None
                    if kind == "full"
                    else median(a[idx] for a in trace["cal"]) * pct // 100
                )
                counts = calc(events, by_id, ref, "ns" if idx else "used", cap)
                if cap is None:
                    check(counts["inputs"] == len(by_id), "incomplete sweep")
                yield dict(
                    run=run, method=method, kind=kind, pct=pct, cap=cap or 0, **counts
                )
