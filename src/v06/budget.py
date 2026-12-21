"""Measure full sweeps, interrupted work prefixes and fixed-query controls."""

from time import perf_counter_ns as clock
import platform
import time
import statistics
import math
import gc
from itertools import permutations
from .engine import Engine, MODES, RATIOS as PERCENT, ORDERS as N, ch, sha
from .oracle import require


def order(pool, i):
    keys = {(q["group"], q["id"]): q for q in pool}
    require(len(keys) == len(pool), "repeated position")
    ids = sorted(keys)
    ids.sort(key=lambda a: sha(f"V06-order/{i}/{a[0]}/{a[1]}".encode()))
    return [keys[k] for k in ids]


def book(q, step, route, c, n, stamp):
    return dict(
        step=step,
        group=q["group"],
        id=q["id"],
        route=route,
        root=c["step"],
        answer=c["answer"],
        nodes=n,
        work=1 + n + int(route != "direct"),
        witness=c["witness"] if route == "direct" else None,
        sig=stamp,
    )


def sweep(stream, mode):
    """Time only the verification path. Keep all completions, no selective retry."""
    start = clock()
    e = Engine(mode)
    items = []
    for i, q in enumerate(stream, 1):
        route, c = ("direct", None) if mode == "direct" else e.lookup(q)
        if c is None:
            c, n, _ = e.issue(q, i)
        else:
            e.reuse(q, route, c)
            n = 0
        rec = book(q, i, route, c, n, e.proofs[c["step"]])
        items.append(rec)
        rec["elapsed_ns"] = clock() - start
    return items


def work_stop(stream, mode, cap):
    """Enforce a deterministic budget, retaining the first unfinished DFS frontier."""
    require(type(cap) is int and cap >= 0, "work budget")
    e = Engine(mode)
    used = 0
    prefix = []
    pause = None
    for step, q in enumerate(stream, 1):
        if used == cap:
            pause = dict(step=step, stage="before_lookup")
            break
        route, c = ("direct", None) if mode == "direct" else e.lookup(q)
        used += 1
        if c is None:
            c, n, cursor = e.issue(q, step, limit=cap - used)
            used += n
            if c is None:
                pause = dict(step=step, stage="search", cursor=cursor)
                break
        else:
            if used == cap:
                pause = dict(
                    step=step, stage="before_verification", root=c["step"], route=route
                )
                break
            e.reuse(q, route, c)
            used += 1
            n = 0
        prefix.append((c["answer"], c["step"], route, n))
    require(used <= cap and (len(prefix) == len(stream) or used == cap), "budget")
    return dict(
        cap=cap, used=used, finished=len(prefix), prefix_hash=ch(prefix), pause=pause
    )


def fixed(stream, mode, k):
    # Force every method to make precisely the same direct queries, even on duplicates.
    require(type(k) is int and 0 <= k <= len(stream), "query budget")
    e = Engine(mode)
    spend = 0
    roots = []
    for step, q in enumerate(stream[:k], 1):
        c, n, _ = e.issue(q, step)
        spend += n
        roots.append(e.proofs[step])
    extra = []
    for step, q in enumerate(stream[k:], k + 1):
        route, c = e.lookup(q)
        if c is not None:
            val = e.reuse(q, route, c)
            extra.append([step, c["step"], route, val])
    return dict(
        queries=k,
        nodes=spend,
        direct_digest=ch(roots),
        extra=extra,
        lookups=len(stream) - k,
    )


def verify_timing(log):
    require(
        all(isinstance(x["elapsed_ns"], int) and x["elapsed_ns"] > 0 for x in log),
        "clock",
    )
    require(
        all(
            a["elapsed_ns"] < b["elapsed_ns"]
            for a, b in zip(log, log[1:], strict=False)
        ),
        "timer order",
    )


def runtime():
    return dict(
        python=platform.python_version(),
        system=platform.system(),
        machine=platform.machine(),
        timer=time.get_clock_info("perf_counter").implementation,
        resolution_ns=round(1e9 * time.get_clock_info("perf_counter").resolution, 4),
        gc_during_sweeps=False,
        threads=1,
    )


def measure(pool):
    orders = [order(pool, i) for i in range(N)]
    schedules = list(permutations(MODES))
    trials = []
    gc.collect()
    before = gc.isenabled()
    gc.disable()
    try:
        for mode in MODES:
            sweep(order(pool, -1), mode)
        samples = []
        for i in (-2, -3, -4):
            trace = sweep(order(pool, i), "direct")
            samples.append(trace[-1]["elapsed_ns"] if trace else 0)
        for i, stream in enumerate(orders):
            schedule = schedules[i % len(schedules)]
            logs = {}
            for mode in schedule:
                logs[mode] = sweep(stream, mode)
                verify_timing(logs[mode])
            trials.append(
                dict(
                    repeat=i,
                    schedule=list(schedule),
                    stream_hash=ch([(x["group"], x["id"]) for x in stream]),
                    logs=logs,
                )
            )
    finally:
        if before:
            gc.enable()
    return dict(
        calibration=samples, time_base_ns=int(statistics.median(samples)), runs=trials
    )


def ablate(pool, measured):
    results = []
    base = None
    for trial in measured["runs"]:
        i = trial["repeat"]
        stream = order(pool, i)
        logs = trial["logs"]
        amount = sum(r["work"] for r in logs["direct"])
        if base is None:
            base = amount
        require(amount == base, "order-dependent direct cost")
        fixed_runs = []
        work_runs = []
        for pct in PERCENT:
            control = {}
            for mode in MODES:
                w = work_stop(stream, mode, base * pct // 100)
                prefix = logs[mode][: w["finished"]]
                require(
                    w["prefix_hash"]
                    == ch(
                        [
                            (r["answer"], r["root"], r["route"], r["nodes"])
                            for r in prefix
                        ]
                    ),
                    "budget replay",
                )
                work_runs.append(dict(method=mode, pct=pct, **w))
                k = math.ceil(len(stream) * pct / 100)
                v = fixed(stream, mode, k)
                control[mode] = (v["nodes"], v["direct_digest"])
                fixed_runs.append(dict(method=mode, pct=pct, **v))
            require(len(set(control.values())) == 1, "unequal direct queries")
        results.append(dict(repeat=i, fixed=fixed_runs, work=work_runs))
    return dict(work_base=base, runs=results)
