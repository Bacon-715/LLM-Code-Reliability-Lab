"""Reference enumeration. No model output participates."""

from itertools import combinations, product

VAR = {"ga": "k", "ca": "k", "pa": "target"}


def num(x, low, high):
    return type(x) is int and low <= x <= high


def arr(x, low, high, unique=False):
    return (
        type(x) is list
        and all(num(k, low, high) for k in x)
        and (not unique or len(x) == len(set(x)))
    )


def legal(t, x):
    if not isinstance(x, dict) or t not in VAR:
        return False
    if t == "ga":
        if set(x) != {"sizes", "n", "edges", "seats", "k"}:
            return False
        n = x["n"]
        return (
            num(n, 2, 7)
            and num(x["k"], 1, 6)
            and arr(x["sizes"], 1, 8)
            and len(x["sizes"]) == n
            and arr(x["seats"], 0, 12)
            and len(x["seats"]) == 6
            and type(x["edges"]) is list
            and all(
                arr(e, 0, n - 1) and len(e) == 2 and e[0] < e[1] for e in x["edges"]
            )
            and len(set(map(tuple, x["edges"]))) == len(x["edges"])
        )
    if t == "ca":
        if (
            set(x) != {"sets", "m", "k", "fragile"}
            or not num(x["m"], 1, 8)
            or type(x["sets"]) is not list
        ):
            return False
        n = len(x["sets"])
        return (
            1 <= n <= 10
            and num(x["k"], 0, n)
            and all(arr(a, 0, x["m"] - 1, True) for a in x["sets"])
            and arr(x["fragile"], 0, n - 1, True)
        )
    if set(x) != {"weights", "values", "capacity", "options", "target"} or not arr(
        x["weights"], 1, 12
    ):
        return False
    n = len(x["weights"])
    return (
        1 <= n <= 12
        and arr(x["values"], 1, 15)
        and num(x["capacity"], 0, 60)
        and num(x["target"], 0, 120)
        and type(x["options"]) is list
        and len(x["options"]) == len(x["values"]) == n
        and all(
            arr(a, 0, n - 1, True) and i not in a for i, a in enumerate(x["options"])
        )
    )


def witness_ok(t, x, y):
    if not legal(t, x):
        return False
    if t == "ga":
        return (
            arr(y, 1, x["k"])
            and len(y) == x["n"]
            and all(y[i] != y[j] for i, j in x["edges"])
            and all(
                sum(s for i, s in enumerate(x["sizes"]) if y[i] == k)
                <= x["seats"][k - 1]
                for k in range(1, x["k"] + 1)
            )
        )
    if t == "ca":
        return (
            arr(y, 0, len(x["sets"]) - 1, True)
            and len(y) <= x["k"]
            and all(
                len({v for i in y if i != fault for v in x["sets"][i]}) == x["m"]
                for fault in [None] + x["fragile"]
            )
        )
    return (
        arr(y, 0, len(x["weights"]) - 1, True)
        and sum(x["weights"][i] for i in y) <= x["capacity"]
        and sum(x["values"][i] for i in y) >= x["target"]
        and all(not x["options"][i] or any(j in y for j in x["options"][i]) for i in y)
    )


def solve(t, x):
    if not legal(t, x):
        raise ValueError("out of domain")
    if t == "ga":
        choices = product(range(1, x["k"] + 1), repeat=x["n"])
    else:
        n = len(x["sets"] if t == "ca" else x["weights"])
        choices = (y for size in range(n + 1) for y in combinations(range(n), size))
    for count, y in enumerate(choices, 1):
        if witness_ok(t, x, list(y)):
            return {"expected": True, "witness": list(y), "visits": count}
    return {"expected": False, "witness": None, "visits": count}
