"""Checkpointed exact search. Unfinished search returns None."""

from v06.engine import ch, h
from v06.oracle import require

from . import oracle

VERSION = h(__file__) + h(oracle.__file__)


def advance(t, x, cursor=None, limit=None):
    require(
        oracle.legal(t, x) and (limit is None or (type(limit) is int and limit >= 0)),
        "argument",
    )
    if cursor is None:
        stack, prior = [()], 0
    else:
        state = {k: cursor[k] for k in ("input", "version", "pending", "done")}
        require(
            state["version"] == VERSION
            and state["input"] == ch([t, x])
            and cursor["checksum"] == ch(state)
            and state["pending"]
            and state["done"] >= 0,
            "invalid checkpoint",
        )
        stack = list(map(tuple, state["pending"]))
        prior = state["done"]
    n = 0
    while stack and (limit is None or n < limit):
        a = stack.pop()
        i = len(a)
        n += 1
        if t == "ga":
            if i == x["n"]:
                return True, list(a), n, None
            for slot in range(x["k"], 0, -1):
                if any(i == v and a[u] == slot for u, v in x["edges"]):
                    continue
                remaining = x["seats"][slot - 1] - sum(
                    x["sizes"][j] for j, s in enumerate(a) if s == slot
                )
                if remaining >= x["sizes"][i]:
                    stack.append(a + (slot,))
        elif t == "ca":
            chosen = [j for j, v in enumerate(a) if v]
            if all(
                (
                    len(ss := [j for j in chosen if k in x["sets"][j]]) >= 2
                    or any(j not in x["fragile"] for j in ss)
                )
                for k in range(x["m"])
            ):
                return True, chosen, n, None
            if len(chosen) < x["k"] and i < len(x["sets"]):
                stack.extend([a + (0,), a + (1,)])
        else:
            chosen = [j for j, v in enumerate(a) if v]
            if sum(x["weights"][j] for j in chosen) > x["capacity"]:
                continue
            val = sum(x["values"][j] for j in chosen)
            if val + sum(x["values"][i:]) < x["target"]:
                continue
            if any(
                x["options"][j] and all(k < i and not a[k] for k in x["options"][j])
                for j in chosen
            ):
                continue
            if i == len(x["weights"]):
                return True, chosen, n, None
            stack.extend([a + (0,), a + (1,)])
    if not stack:
        return False, None, n, None
    state = {
        "input": ch([t, x]),
        "version": VERSION,
        "pending": stack,
        "done": prior + n,
    }
    return None, None, n, dict(state, checksum=ch(state))
