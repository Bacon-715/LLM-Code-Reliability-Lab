"""Causal query policy. Receives no current labels, held-out runtimes or full search costs."""

from collections import defaultdict, deque
from random import Random
from time import perf_counter_ns

from v06 import engine
from v06 import oracle as previous
from v06.engine import ch
from v06.oracle import require as check

from . import history, oracle, search

QUERY_FIELDS = {"task", "case", "base", "id", "votes"}
STEP = 8
POLICIES = ("serial", "rr", "fixed", "direct", "cover", "rescue")
RATIOS = (10, 25, 50)
ROUNDS = 12
SOLVERS = {t: (search, oracle) for t in oracle.VAR}
SOLVERS.update({t: (engine, previous) for t in previous.TASKS})
SOLVERS.update({t: (history, history) for t in history.VAR})


def order(items, run):
    arr = sorted(items)
    Random("V07/schedule/" + str(run)).shuffle(arr)
    return arr


def key(q):
    check(isinstance(q, dict) and set(q) == QUERY_FIELDS, "unexpected information")
    t = q["task"]
    check(
        t in SOLVERS
        and isinstance(q["base"], str)
        and q["base"].startswith(t + "-")
        and isinstance(q["votes"], dict)
        and isinstance(q["id"], str)
        and q["id"],
        "unexpected information",
    )
    x = q["case"]
    _, j = SOLVERS[t]
    check(
        j.legal(t, x)
        and q["votes"]
        and all(type(a) is bool for a in q["votes"].values()),
        "invalid target",
    )
    var = j.VAR[t]
    rank = -x[var] if var == "target" else x[var]
    return (t, q["base"], ch({k: v for k, v in x.items() if k != var})), rank


def setup(pool):
    """Validate one unlabeled task pool and cache monotone link directions."""
    pool = list(pool)
    infos = {}
    seen = set()
    columns = defaultdict(list)
    check(
        pool
        and all(isinstance(q, dict) and set(q) == QUERY_FIELDS for q in pool)
        and len({q["task"] for q in pool}) == 1,
        "one task per pool",
    )
    for q in pool:
        block, rank = key(q)
        digest = ch(q["case"])
        check(digest not in seen, "duplicate input")
        seen.add(digest)
        k = q["id"]
        check(
            k not in infos and all(infos[i]["rank"] != rank for i in columns[block]),
            "duplicate input",
        )
        check(all(b[1] != q["base"] or b == block for b in columns), "base collision")
        columns[block].append(k)
        # Different groups can predict different booleans on the same input.
        wrong = tuple(any(p != a for p in q["votes"].values()) for a in (False, True))
        infos[k] = {
            "block": block,
            "rank": rank,
            "wrong": wrong,
            "task": q["task"],
            "x": q["case"],
        }
    for k, i in infos.items():
        siblings = columns[i["block"]]
        i["siblings"] = siblings
        i["links"] = tuple(
            [s for s in siblings if (infos[s]["rank"] > i["rank"]) == flag and s != k]
            for flag in (False, True)
        )
        t = i["task"]
        # Width bins use only the visible input, not the rank among correctly answered queries.
        band = (
            (0 if i["rank"] <= -26 else 1 if i["rank"] <= -8 else 2)
            if t[0] == "p"
            else max(0, min(2, (i["rank"] - (1 if t[0] == "g" else 0)) // 2))
        )
        i["feature"] = (t[0], band, i["wrong"])
    return infos


def reusable(src, dst, val):
    return (
        type(val) is bool
        and src["block"] == dst["block"]
        and ((src["rank"] < dst["rank"]) if val else (src["rank"] > dst["rank"]))
    )


def confirm(src, dst, val, w, exhausted):
    check(reusable(src, dst, val), "unlicensed implication")
    if val:
        check(
            SOLVERS[dst["task"]][1].witness_ok(dst["task"], dst["x"], w),
            "target witness",
        )
    else:
        check(exhausted and w is None, "unfinished source")


def train(records, exclude):
    """Leave the complete target specification out of pooled V0.6 calibration."""
    bytask = defaultdict(list)
    for q in records:
        if q["task"] != exclude:
            check(q["task"] in previous.TASKS, "calibration source")
            bytask[q["task"]].append(q)
    stats = defaultdict(lambda: [0, 0, 0, 0])
    for t, qs in bytask.items():
        for i in setup(qs).values():
            y, _, nodes, c = SOLVERS[t][0].advance(t, i["x"])
            check(type(y) is bool and c is None and t != exclude, "training answer")
            for prior in range(0, nodes, STEP):
                for u in bins(i["feature"], prior):
                    z = stats[u]
                    z[0] += 1
                    z[1] += min(nodes - prior, STEP)
                    if nodes - prior <= STEP:
                        z[2 + int(y)] += 1
    table = {}
    for k, (n, cost, f, tr) in stats.items():
        if n >= 5:
            table[k] = ((f + 0.5) / (n + 2), (tr + 0.5) / (n + 2), cost / n, n)
    return (table, sorted(bytask))


def bins(feat, spent):
    family, band, wrong = feat
    b = min(3, spent // STEP)
    return (
        (family, band, wrong, b),
        (family, None, wrong, b),
        (family, None, None, b),
        (None, None, None, b),
    )


def estimate(table, i, spent):
    for group in bins(i["feature"], spent):
        if group in table:
            return table[group]
    return (0.25, 0.25, float(STEP), 0)


def probability(info, est):
    return sum(est[v] for v in (0, 1) if info["wrong"][v])


def utility(k, info, pred, spent, open_ids, mode):
    """Expected new error bases per unit. Neighbors share a base, so take max."""
    i, pr = info[k], pred[k]
    benefit, cost = 0.0, 1 + pr[2]
    bonus = 0.0
    for v in (0, 1):
        gain = float(i["wrong"][v])
        other = 0.0
        for j in i["links"][v]:
            if j not in open_ids:
                continue
            cost += pr[v]
            if mode == "direct" or not info[j]["wrong"][v]:
                continue
            if mode == "cover":
                other = 1.0
            elif mode == "rescue" and spent[j]:
                other = max(other, 1.0 - probability(info[j], pred[j]))
        benefit += pr[v] * max(gain, other)
        bonus += pr[v] * max(other - gain, 0.0)
    return benefit / cost, bonus


def sweep(info, sequence, policy, table, clock=perf_counter_ns):
    """Run to exhaustion, logging cumulative action boundaries for budget cuts."""
    check(
        set(sequence) == set(info)
        and len(sequence) == len(info)
        and policy in POLICIES,
        "schedule input",
    )
    t0 = clock()
    active = set(sequence)
    spent = dict.fromkeys(sequence, 0)
    cursors = {}
    found = set()
    events = []
    scored = policy in POLICIES[3:]
    queue = deque(sequence)
    pred = {}
    scores = {}
    order_index = {k: i for i, k in enumerate(sequence)}

    def refresh(keys):
        for k in keys:
            if k in active:
                pred[k] = estimate(table, info[k], spent[k])
        for k in keys:
            if k in active:
                val, extra = utility(k, info, pred, spent, active, policy)
                scores[k] = (
                    int(info[k]["block"] not in found),
                    val,
                    -order_index[k],
                    extra,
                )

    if scored:
        refresh(sequence)
    units = 0
    while active:
        if scored:
            k = max(scores, key=scores.get)
            token = scores[k]
            p = pred[k]
        else:
            k = queue.popleft()
            if k not in active:
                continue
            token = p = None
        i = info[k]
        t = i["task"]
        start = spent[k]
        previous = cursors.pop(k, None)
        y, w, n, cursor = SOLVERS[t][0].advance(t, i["x"], previous, STEP)
        check(1 <= n <= STEP and (y is None) == (cursor is not None), "checkpoint")
        spent[k] += n
        targets = []
        if y is None:
            check(cursor["done"] == spent[k] and n == STEP, "pause progress")
            cursors[k] = cursor
            if not scored:
                if policy == "serial" or (
                    policy == "fixed" and (spent[k] // STEP) % 2 == 1
                ):
                    queue.appendleft(k)
                else:
                    queue.append(k)
        else:
            check(
                type(y) is bool
                and (SOLVERS[t][1].witness_ok(t, i["x"], w) if y else w is None),
                "direct proof",
            )
            for j in i["links"][int(y)]:
                if j in active:
                    confirm(i, info[j], y, w, cursor is None and y is False)
                    targets.append(j)
            for j in [k] + targets:
                if info[j]["wrong"][int(y)]:
                    found.add(i["block"])
                active.remove(j)
                scores.pop(j, None)
                cursors.pop(j, None)
        units += 1 + n + len(targets)
        if scored:
            refresh(i["siblings"])
        rec = {
            "key": k,
            "prior": start,
            "nodes": n,
            "used": units,
            "value": y,
            "witness": w,
            "links": targets,
            "previous": previous["checksum"] if previous else None,
            "checkpoint": cursor["checksum"] if cursor else None,
            "score": token,
            "estimate": p,
        }
        events.append(rec)
        rec["ns"] = clock() - t0
    return events
