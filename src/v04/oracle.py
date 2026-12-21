"""Two small-instance feasibility solvers for each V0.4 task family."""

from itertools import combinations, product
from .aggregate import require


def legal(t, x):
    if t not in ("g5", "c5", "p5") or type(x) is not dict:
        return False
    try:
        return _legal(t, x)
    except (KeyError, TypeError, IndexError):
        return False


def integer(x, a, b):
    return type(x) is int and a <= x <= b


def ints(x, a, b):
    return type(x) is list and all(integer(y, a, b) for y in x)


def subset(x, a, b):
    return ints(x, a, b) and len(set(x)) == len(x)


def pairs(ps, n, rev=False):
    return (
        type(ps) is list
        and all(
            ints(p, 0, n - 1) and len(p) == 2 and (p[0] > p[1] if rev else p[0] < p[1])
            for p in ps
        )
        and len(set(map(tuple, ps))) == len(ps)
    )


def _legal(t, x):
    if t == "g5":
        n = x["n"]
        return (
            set(x) == {"n", "edges", "k", "spaced"}
            and integer(n, 2, 8)
            and integer(x["k"], 1, 5)
            and pairs(x["edges"], n)
            and pairs(x["spaced"], n)
            and all(p in x["edges"] for p in x["spaced"])
        )
    if t == "c5":
        a = x["sets"]
        n = len(a)
        m = x["m"]
        return (
            set(x) == {"sets", "m", "k", "requires"}
            and integer(m, 1, 8)
            and type(a) is list
            and 1 <= n <= 10
            and all(subset(s, 0, m - 1) for s in a)
            and integer(x["k"], 0, n)
            and pairs(x["requires"], n, True)
        )
    n = len(x["weights"])
    return (
        t == "p5"
        and set(x) == {"weights", "values", "capacity", "target", "kinds", "required"}
        and 1 <= n <= 12
        and n == len(x["values"]) == len(x["kinds"])
        and ints(x["weights"], 1, 12)
        and ints(x["values"], 1, 15)
        and integer(x["capacity"], 0, 60)
        and integer(x["target"], 0, 120)
        and ints(x["kinds"], 0, 3)
        and subset(x["required"], 0, 3)
        and set(x["required"]) <= set(x["kinds"])
    )


def valid(t, x, w):
    if t == "g5":
        return (
            len(w) == x["n"]
            and ints(w, 1, x["k"])
            and all(w[i] != w[j] for i, j in x["edges"])
            and all(abs(w[i] - w[j]) >= 2 for i, j in x["spaced"])
        )
    if t == "c5":
        return (
            subset(w, 0, len(x["sets"]) - 1)
            and len(w) <= x["k"]
            and all(i not in w or j in w for i, j in x["requires"])
            and all(any(a in x["sets"][i] for i in w) for a in range(x["m"]))
        )
    return (
        subset(w, 0, len(x["weights"]) - 1)
        and sum(x["weights"][i] for i in w) <= x["capacity"]
        and sum(x["values"][i] for i in w) >= x["target"]
        and set(x["required"]) <= {x["kinds"][i] for i in w}
    )


# A searches for a reusable witness. B independently decides feasibility.
def search(t, x):
    if t == "g5":
        n = x["n"]
        adj = [{} for _ in range(n)]
        for i, j in x["edges"]:
            adj[i][j] = adj[j][i] = 1 + int([i, j] in x["spaced"])
        w = [0] * n
        order = sorted(range(n), key=lambda i: -sum(adj[i].values()))

        def go(d):
            if d == n:
                return w[:]
            i = order[d]
            for a in range(1, x["k"] + 1):
                if all(not w[j] or abs(a - w[j]) >= gap for j, gap in adj[i].items()):
                    w[i] = a
                    r = go(d + 1)
                    if r is not None:
                        return r
                    w[i] = 0

        return go(0)
    if t == "c5":
        sets = x["sets"]
        n = len(sets)
        dep = [set() for _ in range(n)]
        for i, j in x["requires"]:
            dep[i].add(j)
        for i in range(n):
            for j in list(dep[i]):
                dep[i].update(dep[j])

        def cover(chosen, left):
            if len(chosen) > x["k"]:
                return
            if not left:
                return sorted(chosen)
            a = min(left)
            for i, s in enumerate(sets):
                if a in s:
                    new = {i} | dep[i]
                    z = cover(chosen | new, left.difference(*(sets[j] for j in new)))
                    if z is not None:
                        return z

        return cover(set(), set(range(x["m"])))
    dp = {(0, 0): (0, [])}
    for i, (a, b, c) in enumerate(zip(x["weights"], x["values"], x["kinds"])):
        for (wt, mask), (val, w) in list(dp.items()):
            key = (wt + a, mask | 1 << c)
            if wt + a <= x["capacity"] and dp.get(key, (-1,))[0] < val + b:
                dp[key] = (val + b, w + [i])
    req = sum(1 << a for a in x["required"])
    return next(
        (
            w
            for (_, mask), (v, w) in dp.items()
            if mask & req == req and v >= x["target"]
        ),
        None,
    )


def independent(t, x):
    if t == "g5":
        for z in product(range(x["k"]), repeat=x["n"]):
            if all(z[a] != z[b] for a, b in x["edges"]) and not any(
                abs(z[a] - z[b]) == 1 for a, b in x["spaced"]
            ):
                return True
        return False
    if t == "c5":
        bits = [sum(1 << a for a in row) for row in x["sets"]]
        for y in range(1 << len(bits)):
            if y.bit_count() > x["k"] or any(
                (y >> a) & 1 and not (y >> b) & 1 for a, b in x["requires"]
            ):
                continue
            u = 0
            for i, v in enumerate(bits):
                if (y >> i) & 1:
                    u |= v
            if u + 1 == 1 << x["m"]:
                return True
        return False
    for size in range(len(x["weights"]) + 1):
        for items in combinations(range(len(x["weights"])), size):
            cap = x["capacity"]
            goal = x["target"]
            missing = set(x["required"])
            for i in items:
                cap -= x["weights"][i]
                goal -= x["values"][i]
                missing.discard(x["kinds"][i])
            if cap >= 0 and goal <= 0 and not missing:
                return True
    return False


def solve(t, x):
    require(legal(t, x), x)
    w = search(t, x)
    b = independent(t, x)
    require((w is not None) == b and (not b or valid(t, x, w)), (t, x, w, b))
    return dict(expected=b, witness=w)
