"""Exact solvers for small Python feasibility tasks. Inputs must satisfy the problem domain.
None denotes infeasible. An empty selection is a valid witness in some tasks.
These functions do not load or evaluate generated Python programs."""

from functools import lru_cache
from itertools import combinations, product
from random import Random

FIELDS = {
    "g2": ["cap"],
    "g3": ["blocked"],
    "g4": ["together"],
    "c2": ["conflicts"],
    "c3": ["need"],
    "c4": ["costs", "budget"],
    "p2": ["groups"],
    "p3": ["requires"],
    "p4": ["count"],
}


def valid(x, w):
    if w is None:
        return False
    if "edges" in x:
        return (
            len(w) == x["n"]
            and all(type(a) is int and 1 <= a <= x["k"] for a in w)
            and all(w[a] != w[b] for a, b in x["edges"])
            and all(w[a] == w[b] for a, b in x.get("together", []))
            and all(w[i] != v for i, v in x.get("blocked", []))
            and all(w.count(v) <= x.get("cap", len(w)) for v in set(w))
        )
    s = set(w)
    if len(w) != len(s) or any(
        type(i) is not int or not 0 <= i < len(x.get("sets", x.get("weights")))
        for i in w
    ):
        return False
    if "sets" in x:
        return (
            len(w) <= x["k"]
            and all(i not in s or j not in s for i, j in x.get("conflicts", []))
            and all(
                sum(j in x["sets"][i] for i in w) >= n
                for j, n in enumerate(x.get("need", [1] * x["m"]))
            )
            and ("costs" not in x or sum(x["costs"][i] for i in w) <= x["budget"])
        )
    return (
        sum(x["weights"][i] for i in w) <= x["capacity"]
        and sum(x["values"][i] for i in w) >= x["target"]
        and len(w) == x.get("count", len(w))
        and ("groups" not in x or len({x["groups"][i] for i in w}) == len(w))
        and all(a not in s or b in s for a, b in x.get("requires", []))
    )


def graph(x):
    n = x["n"]
    k = x["k"]
    cap = x.get("cap", n)
    if cap * k < n:
        return None
    parent = list(range(n))

    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i

    for i, j in x.get("together", []):
        parent[root(i)] = root(j)
    ids = [root(i) for i in range(n)]
    size = {i: ids.count(i) for i in sorted(set(ids))}
    adj = {i: set() for i in size}
    ban = {i: set() for i in size}
    for i, v in x.get("blocked", []):
        ban[ids[i]].add(v)
    for a, b in x["edges"]:
        i, j = ids[a], ids[b]
        if i == j:
            return None
        adj[i].add(j)
        adj[j].add(i)
    slots = range(1, k + 1)
    use = [0] * (k + 1)
    assigned = {}

    def dfs():
        if len(assigned) == len(size):
            return [assigned[i] for i in ids]

        def allowed(i):
            bad = ban[i] | {assigned[j] for j in adj[i] if j in assigned}
            return [t for t in slots if t not in bad and use[t] + size[i] <= cap]

        # Preserve all labels in the presence of blocked slots.
        choices = [(i, allowed(i)) for i in size if i not in assigned]
        i, domain = min(choices, key=lambda a: (len(a[1]), -len(adj[a[0]]), a[0]))
        unused = False
        for t in domain:
            if not use[t] and not x.get("blocked"):
                if unused:
                    continue
                unused = True
            assigned[i] = t
            use[t] += size[i]
            answer = dfs()
            if answer is not None:
                return answer
            del assigned[i]
            use[t] -= size[i]
        return None

    return dfs()


def cover(x):
    m = x["m"]
    sets = x["sets"]
    n = len(sets)
    cost = x.get("costs", [0] * n)
    incompat = [1 << i for i in range(n)]
    for a, b in x.get("conflicts", []):
        incompat[a] |= 1 << b
        incompat[b] |= 1 << a
    incidence = [sum(1 << i for i, s in enumerate(sets) if j in s) for j in range(m)]

    @lru_cache(None)
    def dfs(remaining, need, slots, money):
        if not any(need):
            return ()
        if not slots or max(need) > slots:
            return None
        options = []
        for j, cnt in enumerate(need):
            if cnt:
                avail = remaining & incidence[j]
                if avail.bit_count() < cnt:
                    return None
                options.append((avail.bit_count() - cnt, j, avail))
        _, j, avail = min(options)
        for i in range(n):
            if not (avail >> i) & 1:
                continue
            remaining &= ~(1 << i)
            if cost[i] > money:
                continue
            goal = list(need)
            for j in sets[i]:
                goal[j] = max(0, goal[j] - 1)
            child = dfs(
                remaining & ~incompat[i], tuple(goal), slots - 1, money - cost[i]
            )
            if child is not None:
                return (i,) + child
        return None

    res = dfs((1 << n) - 1, tuple(x.get("need", [1] * m)), x["k"], x.get("budget", 0))
    dfs.cache_clear()
    return sorted(res) if res is not None else None


def pack(x):
    w = x["weights"]
    v = x["values"]
    n = len(w)
    cap = x["capacity"]
    tar = x["target"]
    if "requires" in x:
        # Visit higher indices first. The remaining mask holds all mandatory prerequisites.
        forced = [0] * n
        for i, j in x["requires"]:
            if j >= i:
                raise ValueError("prerequisite order")
            forced[i] |= 1 << j

        @lru_cache(None)
        def best(i, room, must):
            if i < 0:
                return (0, 0)
            a = (-1, 0) if must >> i & 1 else best(i - 1, room, must)
            if room >= w[i]:
                b, mask = best(i - 1, room - w[i], (must & ~(1 << i)) | forced[i])
                if b >= 0 and b + v[i] > a[0]:
                    a = (b + v[i], mask | (1 << i))
            return a

        value, mask = best(n - 1, cap, 0)
        best.cache_clear()
    else:
        groups = {}
        for i, g in enumerate(x.get("groups", range(n))):
            groups.setdefault(g, []).append(i)
        dp = {(0, 0): (0, 0)}
        for ids in groups.values():
            nxt = dp.copy()
            for (total, cnt), (val, sel) in dp.items():
                for i in ids:
                    key = total + w[i], cnt + 1 if "count" in x else 0
                    if (
                        key[0] <= cap
                        and key[1] <= x.get("count", 0)
                        and nxt.get(key, (-1, 0))[0] < val + v[i]
                    ):
                        nxt[key] = (val + v[i], sel | (1 << i))
            dp = nxt
        value, mask = max(
            (pair for (t, c), pair in dp.items() if c == x.get("count", 0)),
            default=(-1, 0),
        )
    return [i for i in range(n) if mask >> i & 1] if value >= tar else None


def solve(x):
    y = graph(x) if "edges" in x else cover(x) if "sets" in x else pack(x)
    if y is not None and not valid(x, y):
        raise ValueError("infeasible certificate")
    return y


def audit(refs):
    out = {}
    for uid, t in refs.items():
        x = t["case"]
        family = t["task"]
        w = solve(x)
        if (w is not None) != t["expected"]:
            raise ValueError("reference disagreement " + uid)
        relaxed = None
        critical = None
        if family in FIELDS and t["set"] == "hidden":
            relaxed = (
                solve({k: v for k, v in x.items() if k not in FIELDS[family]})
                is not None
            )
            if t["expected"] and not relaxed:
                raise ValueError("bad relaxation " + uid)
            critical = relaxed != t["expected"]
        out[uid] = {
            "expected": t["expected"],
            "certificate": w,
            "relaxed": relaxed,
            "critical": critical,
        }
    return out


def selftest():
    # Seeded, small exhaustive checks. These are solver tests only, never part of the evaluation.
    R = Random(303)
    total = 0
    for task in [a + str(i) for a in "gcp" for i in range(1, 5)]:
        for turn in range(40):
            n = R.randint(1, 6)

            def pairs(n=n):
                return [list(e) for e in combinations(range(n), 2) if R.random() < 0.25]

            if task[0] == "g":
                x = {"n": n, "k": R.randint(1, 3), "edges": pairs()}
                if task == "g2":
                    x["cap"] = R.randint(1, n)
                if task == "g3":
                    x["blocked"] = [
                        [i, a]
                        for i in range(n)
                        for a in range(1, 5)
                        if R.random() < 0.2
                    ]
                if task == "g4":
                    x["together"] = pairs()
                pool = product(range(1, x["k"] + 1), repeat=n)
            else:
                pool = (s for a in range(n + 1) for s in combinations(range(n), a))
                if task[0] == "c":
                    m = R.randint(1, 5)
                    x = {
                        "m": m,
                        "k": R.randint(0, n),
                        "sets": [
                            [z for z in range(m) if R.random() < 0.45] for _ in range(n)
                        ],
                    }
                    if task == "c2":
                        x["conflicts"] = pairs()
                    if task == "c3":
                        x["need"] = [R.randint(1, 2) for _ in range(m)]
                    if task == "c4":
                        x.update(
                            budget=R.randint(0, 10),
                            costs=[R.randint(1, 6) for _ in range(n)],
                        )
                else:
                    x = {
                        "weights": [R.randint(1, 6) for _ in range(n)],
                        "values": [R.randint(1, 6) for _ in range(n)],
                        "capacity": R.randint(0, 16),
                        "target": R.randint(0, 15),
                    }
                    if task == "p2":
                        x["groups"] = [R.randrange(n) for _ in range(n)]
                    if task == "p3":
                        x["requires"] = [[b, a] for a, b in pairs()]
                    if task == "p4":
                        x["count"] = R.randint(0, n)
            if any(valid(x, s) for s in pool) != (solve(x) is not None):
                raise ValueError((task, x))
            total += 1
    return total
