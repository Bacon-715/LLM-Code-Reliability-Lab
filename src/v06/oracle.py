"""Domains and exhaustive checker for user-supplied instances only."""

from itertools import product, combinations
from math import comb

TASKS = ("g8", "g9", "c8", "c9", "p8", "p9")


def require(ok, reason):
    if not ok:
        raise ValueError(str(reason))


VAR = {t: ("target" if t[0] == "p" else "k") for t in TASKS}
SPECIAL = dict(
    g8="fixed", g9="closed", c8="required", c9="core", p8="max_items", p9="conflicts"
)


def integer(a, lower, upper):
    return type(a) is int and lower <= a <= upper


def vec(a, lower, upper):
    return type(a) is list and all(integer(z, lower, upper) for z in a)


def unique(a, lower, upper):
    return vec(a, lower, upper) and len(a) == len(set(a))


def pairs(a, n):
    return (
        type(a) is list
        and all(vec(x, 0, n - 1) and len(x) == 2 and x[0] < x[1] for x in a)
        and len(set(map(tuple, a))) == len(a)
    )


def legal(t, x):
    if t not in TASKS or type(x) is not dict:
        return False
    try:
        add = SPECIAL[t]
        v = x[add]
        if t[0] == "g":
            n = x["n"]
            return (
                set(x) == {"n", "edges", "k", add}
                and integer(n, 2, 7)
                and integer(x["k"], 1, 6)
                and pairs(x["edges"], n)
                and (vec(v, 0, 6) and len(v) == n if t == "g8" else unique(v, 1, 6))
            )
        if t[0] == "c":
            s = x["sets"]
            n = len(s)
            m = x["m"]
            return (
                set(x) == {"sets", "m", "k", add}
                and integer(m, 1, 8)
                and type(s) is list
                and 1 <= n <= 10
                and all(unique(z, 0, m - 1) for z in s)
                and integer(x["k"], 0, n)
                and unique(v, 0, (m if t == "c8" else n) - 1)
            )
        n = len(x["weights"])
        return (
            set(x) == {"weights", "values", "capacity", "target", add}
            and 1 <= n <= 12
            and vec(x["weights"], 1, 12)
            and vec(x["values"], 1, 15)
            and len(x["values"]) == n
            and integer(x["capacity"], 0, 60)
            and integer(x["target"], 0, 120)
            and (integer(v, 0, n) if t == "p8" else pairs(v, n))
        )
    except (KeyError, TypeError, IndexError):
        return False


def witness_ok(t, x, w):
    if t[0] == "g":
        return (
            vec(w, 1, x["k"])
            and len(w) == x["n"]
            and all(w[i] != w[j] for i, j in x["edges"])
            and (
                all(not r or r == s for r, s in zip(x["fixed"], w, strict=True))
                if t == "g8"
                else all(s not in x["closed"] for s in w)
            )
        )
    if t[0] == "c":
        if not unique(w, 0, len(x["sets"]) - 1) or len(w) > x["k"]:
            return False
        cover = {z for i in w for z in x["sets"][i]}
        return (
            cover.issuperset(x["required"])
            if t == "c8"
            else len(cover) == x["m"] and bool(set(w) & set(x["core"]))
        )
    return (
        unique(w, 0, len(x["weights"]) - 1)
        and sum(x["weights"][i] for i in w) <= x["capacity"]
        and sum(x["values"][i] for i in w) >= x["target"]
        and (
            len(w) <= x["max_items"]
            if t == "p8"
            else all(i not in w or j not in w for i, j in x["conflicts"])
        )
    )


def solve(t, x):
    require(legal(t, x), "bad input " + t)
    if t[0] == "g":
        space = x["k"] ** x["n"]
        candidates = product(range(1, x["k"] + 1), repeat=x["n"])
    else:
        n = len(x["sets"] if t[0] == "c" else x["weights"])
        sizes = range(x.get("k", n) + 1)
        space = sum(comb(n, j) for j in sizes)
        candidates = (w for j in sizes for w in combinations(range(n), j))
    for i, w in enumerate(candidates, 1):
        if witness_ok(t, x, list(w)):
            return dict(
                expected=True, witness=list(w), visited=i, space=space, proof="witness"
            )
    require(i == space, "incomplete enumeration")
    return dict(
        expected=False, witness=None, visited=i, space=space, proof="exhaustive"
    )
