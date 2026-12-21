"""Synthetic V0.4 generator. No archived cases, prompts, seeds or answers.

Each family supplies a random instance sampler, an ordered relaxation, and a
constructive one-constraint flip. The published boundary sampler below is for
demonstration only. The original experiment used hand-selected edge cases.
"""

from itertools import combinations
from random import Random
import json

from .aggregate import require
from .oracle import legal, solve, valid

# Relaxation direction for the scalar field, then the independent flip field.
RULES = {
    "g5": ("k", 1, "spaced"),
    "c5": ("k", 1, "requires"),
    "p5": ("target", -1, "required"),
}


def propagate(task, before, after, verified):
    """Return a conclusion only for an in-domain, one-dimensional change."""
    if type(verified) is not bool or not legal(task, before) or not legal(task, after):
        return None
    var, sign, _ = RULES[task]
    if any(before[k] != after[k] for k in before if k != var):
        return None
    delta = (after[var] - before[var]) * sign
    if (delta >= 0 and verified) or (delta <= 0 and not verified):
        return verified
    return None


def G(n, e, k, s):
    return dict(n=n, edges=e, k=k, spaced=s)


def C(m, a, k, r):
    return dict(m=m, sets=a, k=k, requires=r)


def P(w, v, c, t, k, r):
    return dict(weights=w, values=v, capacity=c, target=t, kinds=k, required=r)


def pick(r, x, p=0.4):
    return [a for a in x if r.random() < p]


def basic(t, r):
    u = r.randint
    if t == "g5":
        n = u(2, 8)
        e = pick(r, [list(p) for p in combinations(range(n), 2)], r.uniform(0.18, 0.85))
        return G(n, e, u(1, 5), pick(r, e))
    if t == "c5":
        m = u(1, 8)
        n = u(1, 10)
        return C(
            m,
            [pick(r, range(m)) for _ in range(n)],
            u(0, n),
            pick(r, [[i, j] for i in range(n) for j in range(i)], 0.20),
        )
    n = u(1, 12)
    w = [u(1, 12) for _ in range(n)]
    v = [u(1, 15) for _ in w]
    g = [u(0, 3) for _ in w]
    return P(
        w,
        v,
        u(0, min(60, sum(w) + 5)),
        u(0, min(120, sum(v) + 5)),
        g,
        pick(r, sorted(set(g)), 0.5),
    )


def mono(t, r):
    x = basic(t, r)
    f = "target" if t == "p5" else "k"
    lo, hi = (
        (1, 5)
        if t == "g5"
        else ((0, len(x["sets"])) if t == "c5" else (0, min(120, sum(x["values"]) + 5)))
    )
    a, b = sorted(r.sample(range(lo, hi + 1), 2), reverse=f == "target")
    return [{**x, f: a}, {**x, f: b}]


def flip(t, r):
    u = r.randint
    if t == "g5":
        k = u(2, 5)
        n = u(k, 8)
        v = r.sample(range(n), k)
        e = sorted([sorted(p) for p in combinations(v, 2)])
        z = [sorted([v[0], i]) for i in v[1:]]
        x = G(n, e, k, z[:-1])
        y = {**x, "spaced": z}
    elif t == "c5":
        k = u(1, 5)
        d = u(1, 10 - k)
        m = u(k, 8)
        points = r.sample(range(m), m)
        private = points[:k]
        extra = points[k:]
        a = [pick(r, extra) for _ in range(d)] + [[i] + pick(r, extra) for i in private]
        for i in extra:
            if all(i not in z for z in a[d:]):
                a[u(d, d + k - 1)].append(i)
        req = pick(r, [[i, j] for i in range(d, d + k) for j in range(d, i)])
        x = C(m, a, k, req)
        y = {**x, "requires": req + [[u(d, d + k - 1), u(0, d - 1)]]}
    else:
        g = r.sample(range(4), 4)
        n = u(2, 7)
        w = [u(1, 8) for _ in range(n)]
        v = [u(2, 15) for _ in w]
        k = [r.choice(g[1:]) for _ in w]
        r0 = pick(r, sorted(set(k)), 0.6)
        items = list(zip(w, v, k)) + [(u(max(w), 12), u(1, min(v) - 1), g[0])]
        r.shuffle(items)
        ww, vv, kk = map(list, zip(*items))
        x = P(ww, vv, sum(w), sum(v), kk, r0)
        y = {**x, "required": r0 + [g[0]]}
    return [x, y]


def boundary(task, rng, i):
    """Exercise domain endpoints on fresh structures, without archive lookups."""
    x = basic(task, rng)
    if task == "g5":
        x["k"] = (1, 2, 5)[i % 3]
        if i % 4 == 0:
            x["spaced"] = x["edges"].copy()
    elif task == "c5":
        x["k"] = (0, 1, len(x["sets"]))[i % 3]
        if i % 4 == 0:
            x["sets"][-1] = []
    else:
        if i % 3 == 0:
            x["capacity"] = 0
        elif i % 3 == 1:
            x["target"] = 0
        else:
            x["target"] = 120
    return x


def demo(task, seed):
    """Generate 12 fresh positions per method. Do not filter on a solver's answer."""
    require(task in RULES, "unknown task")
    rng = Random(seed)
    var, _, _ = RULES[task]
    used = set()
    methods = {}
    for name, kinds in (
        ("B", "B" * 12),
        ("R", "R" * 12),
        ("M", "M" * 6),
        ("T", "T" * 6),
        ("H", "MT" * 3),
    ):
        units = []
        for i, kind in enumerate(kinds):
            for _ in range(1000):
                if kind == "R":
                    xs = [basic(task, rng)]
                elif kind == "B":
                    xs = [boundary(task, rng, i)]
                elif kind == "M":
                    xs = mono(task, rng)
                else:
                    xs = flip(task, rng)
                bases = {
                    json.dumps({k: v for k, v in x.items() if k != var}, sort_keys=True)
                    for x in xs
                }
                if bases.isdisjoint(used):
                    used.update(bases)
                    units.append((kind, xs))
                    break
            else:
                raise ValueError("unable to fill a synthetic schedule")
        methods[name] = units
    return methods


def check_demo(task, seed):
    methods = demo(task, seed)
    for name, units in methods.items():
        require(sum(len(xs) for _, xs in units) == 12, "unequal budget")
        for kind, xs in units:
            refs = [solve(task, x) for x in xs]
            if kind == "M":
                require(propagate(task, *xs, True) is True, "invalid relaxation")
                require(
                    propagate(task, *xs[::-1], False) is False, "invalid tightening"
                )
                if refs[0]["expected"]:
                    require(
                        refs[1]["expected"] and valid(task, xs[1], refs[0]["witness"]),
                        "lost witness",
                    )
            if kind == "T":
                field = RULES[task][2]
                require(
                    [k for k in xs[0] if xs[0][k] != xs[1][k]] == [field]
                    and xs[0][field] == xs[1][field][:-1],
                    "not a single constraint",
                )
                require(propagate(task, *xs, True) is None, "unsafe inference")
                require([r["expected"] for r in refs] == [True, False], "flip failed")
    return 60
