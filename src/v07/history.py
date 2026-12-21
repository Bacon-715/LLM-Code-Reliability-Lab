"""Task adapter for the three specifications occurring in the V0.5 eligible pool."""

from v06.engine import ch, h
from v06.oracle import require

VAR = {"g6": "k", "p6": "target", "p7": "target"}
VERSION = h(__file__)


def num(x, a, b):
    return type(x) is int and a <= x <= b


def vec(v, a, b):
    return type(v) is list and all(num(x, a, b) for x in v)


def unique(v, a, b):
    return vec(v, a, b) and len(set(v)) == len(v)


def legal(t, x):
    if type(x) is not dict or t not in VAR:
        return False
    if t == "g6":
        n = x.get("n")
        return (
            set(x) == {"n", "edges", "allowed", "k"}
            and num(n, 2, 7)
            and num(x["k"], 1, 6)
            and type(x["allowed"]) is list
            and len(x["allowed"]) == n
            and all(unique(z, 1, 6) for z in x["allowed"])
            and type(x["edges"]) is list
            and all(
                vec(e, 0, n - 1) and len(e) == 2 and e[0] < e[1] for e in x["edges"]
            )
            and len(set(map(tuple, x["edges"]))) == len(x["edges"])
        )
    w = x.get("weights")
    v = x.get("values")
    keys = {"weights", "values", "capacity", "target"} | (
        {"volumes", "limit"} if t == "p7" else set()
    )
    return (
        set(x) == keys
        and vec(w, 1, 12)
        and vec(v, 1, 15)
        and 1 <= len(w) == len(v) <= 12
        and num(x["capacity"], 0, 60)
        and num(x["target"], 0, 120)
        and (
            t == "p6"
            or (
                vec(x["volumes"], 1, 12)
                and len(x["volumes"]) == len(w)
                and num(x["limit"], 0, 60)
            )
        )
    )


def witness_ok(t, x, y):
    if t == "g6":
        return (
            vec(y, 1, x["k"])
            and len(y) == x["n"]
            and all(y[i] != y[j] for i, j in x["edges"])
            and all(s in x["allowed"][i] for i, s in enumerate(y))
        )
    if (
        not unique(y, 0, len(x["weights"]) - 1)
        or sum(x["values"][i] for i in y) < x["target"]
    ):
        return False
    w = sum(x["weights"][i] for i in y)
    if t == "p6":
        return w == x["capacity"]
    return w <= x["capacity"] and sum(x["volumes"][i] for i in y) <= x["limit"]


def advance(t, x, cursor=None, limit=None):
    require(
        legal(t, x) and (limit is None or (type(limit) is int and limit >= 0)),
        "historical domain",
    )
    if cursor is None:
        stack = [()]
        prior = 0
    else:
        state = {k: cursor[k] for k in ("input", "done", "pending", "version")}
        require(
            state["input"] == ch([t, x])
            and state["version"] == VERSION
            and cursor["checksum"] == ch(state)
            and state["pending"]
            and state["done"] >= 0,
            "history checkpoint",
        )
        stack = list(map(tuple, state["pending"]))
        prior = state["done"]
    count = 0
    while stack and (limit is None or count < limit):
        a = stack.pop()
        count += 1
        i = len(a)
        if t == "g6":
            if i == x["n"]:
                return True, list(a), count, None
            for s in range(x["k"], 0, -1):
                if s in x["allowed"][i] and not any(
                    v == i and a[u] == s for u, v in x["edges"]
                ):
                    stack.append(a + (s,))
            continue
        y = [j for j, v in enumerate(a) if v]
        w = sum(x["weights"][j] for j in y)
        if w > x["capacity"] or (
            t == "p7" and sum(x["volumes"][j] for j in y) > x["limit"]
        ):
            continue
        v = sum(x["values"][j] for j in y)
        if v >= x["target"] and (t == "p7" or w == x["capacity"]):
            return True, y, count, None
        if i == len(x["weights"]) or v + sum(x["values"][i:]) < x["target"]:
            continue
        if t == "p6" and w + sum(x["weights"][i:]) < x["capacity"]:
            continue
        stack.extend((a + (0,), a + (1,)))
    if not stack:
        return False, None, count, None
    state = {
        "input": ch([t, x]),
        "done": prior + count,
        "pending": stack,
        "version": VERSION,
    }
    return None, None, count, dict(state, checksum=ch(state))
