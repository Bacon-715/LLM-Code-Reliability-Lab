"""Cold single-hop evidence caches and interruptible exact search."""

import hashlib
import json
from pathlib import Path
from . import oracle
from .oracle import require


def enc(o):
    return json.dumps(
        o, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False
    )


def sha(b):
    return hashlib.sha256(b).hexdigest()


def ch(o):
    return sha(enc(o).encode())


def h(p):
    with Path(p).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


VERSION = h(Path(__file__)) + "." + h(Path(oracle.__file__))
MODES = ("direct", "exact", "cross")
RATIOS = (10, 25, 50, 100)
ORDERS = 12


def dimensions(t, x):
    require(oracle.legal(t, x), "input domain")
    field = oracle.VAR[t]
    return (
        ch([t, x]),
        ch([t, {k: v for k, v in x.items() if k != field}]),
        -x[field] if field == "target" else x[field],
    )


def advance(t, x, cursor=None, limit=None):
    """Visit at most limit DFS states. None means unknown, never infeasible."""
    require(oracle.legal(t, x), "domain")
    require(limit is None or (type(limit) is int and limit >= 0), "node bound")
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
            "invalid checkpoint",
        )
        stack = list(map(tuple, state["pending"]))
        prior = state["done"]
    visits = 0
    while stack and (limit is None or visits < limit):
        a = stack.pop()
        visits += 1
        i = len(a)
        if t[0] == "g":
            if i == x["n"]:
                return True, list(a), visits, None
            fixed = x["fixed"][i] if t == "g8" else 0
            for s in range(x["k"], 0, -1):
                if (fixed and s != fixed) or s in x.get("closed", []):
                    continue
                if any(v == i and a[u] == s for u, v in x["edges"]):
                    continue
                stack.append(a + (s,))
        else:
            w = [j for j, z in enumerate(a) if z]
            if t[0] == "c":
                if len(w) > x["k"]:
                    continue
                covered = set().union(*(x["sets"][u] for u in w))
                ok = (
                    all(q in covered for q in x["required"])
                    if t == "c8"
                    else all(q in covered for q in range(x["m"]))
                    and any(j in x["core"] for j in w)
                )
                if ok:
                    return True, w, visits, None
                if i == len(x["sets"]) or len(w) == x["k"]:
                    continue
            else:
                if sum(x["weights"][j] for j in w) > x["capacity"]:
                    continue
                if t == "p8" and len(w) > x["max_items"]:
                    continue
                if t == "p9" and any(
                    b < i and a[b] and a[u] for u, b in x["conflicts"]
                ):
                    continue
                value = sum(x["values"][j] for j in w)
                if value >= x["target"]:
                    return True, w, visits, None
                if i == len(x["weights"]) or value + sum(x["values"][i:]) < x["target"]:
                    continue
            stack.extend((a + (0,), a + (1,)))
    if not stack:
        return False, None, visits, None
    q = dict(input=ch([t, x]), done=visits + prior, pending=stack, version=VERSION)
    return None, None, visits, dict(q, checksum=ch(q))


def description(q):
    t, x = q["task"], q["case"]
    require(ch(x) == q["digest"], "input hash")
    ident, stable, rank = dimensions(t, x)
    return ident, (t, q["base"], stable), rank


def check_target(cert, q, route):
    ident, family, rank = description(q)
    require(
        cert["version"] == VERSION
        and type(cert["answer"]) is bool
        and cert["nodes"] > 0,
        "unauthorized proof",
    )
    if route in ("direct", "identical"):
        require(cert["identity"] == ident, "wrong target")
    else:
        require(tuple(cert["family"]) == family, "changed fixed requirements")
        if route == "loosen":
            require(
                cert["answer"] is True and rank > cert["rank"],
                "wrong positive direction",
            )
        elif route == "tighten":
            require(
                cert["answer"] is False and rank < cert["rank"],
                "wrong negative direction",
            )
        else:
            raise ValueError("unknown route")
    if cert["answer"]:
        require(
            cert["proof"] == "witness"
            and oracle.witness_ok(q["task"], q["case"], cert["witness"]),
            "bad witness",
        )
    else:
        require(
            cert["proof"] == "exhausted" and cert["witness"] is None,
            "missing exhaustion",
        )
    return cert["answer"]


class Engine:
    """Only original verified DFS certificates enter the cache. Never chain unchecked labels."""

    def __init__(self, mode):
        require(mode in MODES, "strategy")
        self.mode = mode
        self.cache = {}
        self.bounds = {}
        self.proofs = {}

    def lookup(self, q):
        ident, family, rank = description(q)
        if self.mode != "direct" and ident in self.cache:
            return "identical", self.cache[ident]
        if self.mode == "cross" and family in self.bounds:
            lo, hi = self.bounds[family]
            if lo and lo["rank"] < rank:
                return "loosen", lo
            if hi and hi["rank"] > rank:
                return "tighten", hi
        return "direct", None

    def issue(self, q, step, limit=None):
        """A direct query. An unfinished search cannot create a cache entry."""
        ident, family, rank = description(q)
        val, w, nodes, pause = advance(q["task"], q["case"], limit=limit)
        if val is None:
            return None, nodes, pause
        c = dict(
            identity=ident,
            family=family,
            rank=rank,
            answer=val,
            witness=w,
            nodes=nodes,
            version=VERSION,
            step=step,
            origin=q["id"],
            owner=q["group"],
            proof="witness" if val else "exhausted",
        )
        check_target(c, q, "direct")
        require(step not in self.proofs, "duplicate query")
        sig = ch(c)
        self.proofs[step] = sig
        if self.mode != "direct":
            old = self.cache.get(ident)
            require(old is None or old["answer"] is val, "conflicting exact proof")
            if self.mode == "cross":
                lo, hi = self.bounds.get(family, (None, None))
                if val and (not lo or rank < lo["rank"]):
                    lo = c
                if not val and (not hi or rank > hi["rank"]):
                    hi = c
                require(
                    not lo or not hi or hi["rank"] < lo["rank"], "contradictory bounds"
                )
                self.bounds[family] = lo, hi
            self.cache.setdefault(ident, c)
        return c, nodes, None

    def reuse(self, q, route, cert):
        require(
            route != "direct"
            and self.mode != "direct"
            and (route == "identical" or self.mode == "cross"),
            "disabled",
        )
        require(self.proofs.get(cert["step"]) == ch(cert), "untrusted parent")
        return check_target(cert, q, route)


def query(task, base, group, label, case):
    """Make an unlabelled query. The order key uses only group and label."""
    require(
        all(isinstance(x, str) and x and "/" not in x for x in (base, group, label)),
        "invalid query key",
    )
    require(oracle.legal(task, case), "invalid task instance")
    return dict(task=task, base=base, group=group, id=label, case=case, digest=ch(case))
