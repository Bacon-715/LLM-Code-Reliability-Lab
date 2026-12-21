"""Diagnostics for completed runs only. Neither the scheduler nor training imports this module."""

from collections import Counter

from v06.oracle import require

from .scheduler import SOLVERS, STEP, confirm, reusable


def reward_changes(info, rounds, method="rescue"):
    """Decompose a potential benefit into availability, selected bonuses and order changes."""
    require(method in ("rescue", "cover"), "reward policy")
    pairs = [
        (i, j)
        for i, src in info.items()
        for v in (0, 1)
        for j in src["links"][v]
        if not src["wrong"][v] and info[j]["wrong"][v]
    ]
    totals = Counter(
        potential_pairs=len(pairs),
        trajectories=len(rounds),
        changed=0,
        possible=0,
        possible_runs=0,
        score_active=0,
        bonus_steps=0,
        steps=0,
    )
    for run in rounds:
        active = set(info)
        paused = set()
        possible = 0
        bonuses = 0
        for e in run[method]:
            require(e["key"] in active, "stale action")
            possible += any(
                i in active and j in active and (method == "cover" or j in paused)
                for i, j in pairs
            )
            bonuses += e["score"][-1] > 0
            if e["value"] is None:
                paused.add(e["key"])
            else:
                active.difference_update([e["key"], *e["links"]])
        require(not active, "incomplete trajectory")
        totals["steps"] += len(run[method])
        totals["possible"] += possible
        totals["possible_runs"] += possible > 0
        totals["bonus_steps"] += bonuses
        totals["score_active"] += bonuses > 0
        totals["changed"] += [e["key"] for e in run[method]] != [
            e["key"] for e in run["direct"]
        ]
    return dict(totals)


def cold_start(info, ref, step=STEP):
    """Compare continuation with the best single fresh neighbor at an equal extra allowance."""
    require(
        type(step) is int and step > 0 and set(info) == set(ref), "diagnostic domain"
    )
    exact = {}
    for k, i in info.items():
        y, w, c, cursor = SOLVERS[i["task"]][0].advance(i["task"], i["x"])
        require(type(y) is bool and y is ref[k] and cursor is None, "cold reference")
        exact[k] = (y, w, c)
    fields = ("n", "paused", "direct_only", "alternative_only", "both", "neither")
    result = {s: dict.fromkeys(fields, 0) for s in ("all", "wrong")}
    for k, i in info.items():
        y, _, n = exact[k]
        verdict = None
        if n > step:
            alternatives = False
            for j in i["siblings"]:
                val, w, cost = exact[j]
                if cost <= step and reusable(info[j], i, val):
                    confirm(info[j], i, val, w, val is False)
                    alternatives = True
                    break
            if n <= step * 2:
                verdict = "both" if alternatives else "direct_only"
            else:
                verdict = "alternative_only" if alternatives else "neither"
        for scope, counts in result.items():
            if scope == "wrong" and not i["wrong"][int(y)]:
                continue
            counts["n"] += 1
            if verdict:
                counts["paused"] += 1
                counts[verdict] += 1
    return result
