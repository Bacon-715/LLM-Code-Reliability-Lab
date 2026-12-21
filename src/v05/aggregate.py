"""Count outcomes of fixed candidate triples. Input objects never leave memory.

Calling code chooses task/model labels and opaque source keys. None denotes a
missing boolean or an unresolved reference. No output key depends on those labels.
"""

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations, product

ARMS = ("A", "B")
SCOPES = ("main", "excluded", "all")
POSITIONS = 48


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_bool(v):
    require(v is None or type(v) is bool, "expected a boolean or missing value")


@dataclass(frozen=True)
class Group:
    task: str
    model: str
    arm: str
    sources: tuple  # Three opaque keys used only to check repeated source text.
    public: tuple  # Three pairs of pass flags, not raw public returns.
    blocks: dict  # Opaque base key -> six triples in strict-to-loose order.


def pool(values):
    """Decide unanimity and majority before consulting a reference."""
    require(len(values) == 3, "a vote needs three candidates")
    for v in values:
        check_bool(v)
    if None in values:
        return "invalid", None
    count = sum(values)
    return ("same" if count in (0, 3) else "split"), count >= 2


def alerts(seq):
    """Flag both ends of any True -> False violation by the same candidate."""
    require(len(seq) == 6, "expected six ordered levels")
    for triple in seq:
        pool(triple)
    flagged = set()
    for i, j in combinations(range(len(seq)), 2):
        if any(a is True and b is False for a, b in zip(seq[i], seq[j])):
            flagged.update((i, j))
    return flagged


def gate(pair):
    require(len(pair) == 2, "public pair")
    for x in pair:
        check_bool(x)
    return 2 if None in pair else (0 if all(pair) else 1)


def freeze(groups):
    """Eligibility, pooling and monotonicity use no hidden references."""
    by_key = {}
    bases = {}
    for g in groups:
        key = (g.task, g.model, g.arm)
        require(g.arm in ARMS and key not in by_key, "invalid or duplicate arm")
        require(
            len(g.sources) == len(g.public) == 3 and all(g.sources),
            "candidate alignment",
        )
        require(
            len(g.blocks) == 8
            and bases.setdefault(g.task, set(g.blocks)) == set(g.blocks),
            "base alignment",
        )
        states = [gate(pair) for pair in g.public]
        pending = {}
        for base, seq in g.blocks.items():
            marks = alerts(seq)
            for level, values in enumerate(seq):
                state, vote = pool(values)
                pending[base, level] = (state, vote, level in marks)
        by_key[key] = (g, states, pending)
    tasks = {key[0] for key in by_key}
    models = {key[1] for key in by_key}
    require(
        tasks and models and set(by_key) == set(product(tasks, models, ARMS)),
        "incomplete design",
    )
    return by_key, bases


def score(state, vote, ref):
    """Index by number wrong (0..3), reserving 4 for invalid, 5 for unknown."""
    check_bool(ref)
    if state == "invalid":
        return 4
    if ref is None:
        return 5
    return (3 if vote != ref else 0) if state == "same" else (2 if vote != ref else 1)


def summarize(rows):
    # The two columns count positions without and with a monotonicity alarm.
    bins = [[0, 0] for _ in range(4)]
    invalid = 0
    unknown = [0, 0]
    hits = [set() for _ in range(5)]
    for key, block in rows.items():
        task = key[0]
        for (base, i), (n, flag, state) in block.items():
            if n == 4:
                invalid += 1
            elif n == 5:
                unknown[int(state == "split")] += 1
            else:
                bins[n][int(flag)] += 1
            if n == 3:
                for bag, token in zip(
                    hits, (key, task, (task, base, i), (task, base), (key, base))
                ):
                    bag.add(token)
    return {
        "groups": len(rows),
        "bins": bins,
        "invalid": invalid,
        "unknown": unknown,
        "spread": list(map(len, hits)),
    }


def aggregate(groups, labels):
    """Reduce one evaluation protocol to fixed-size integer frequency tables."""
    pending, bases = freeze(groups)
    require(set(labels) == set(bases), "reference coverage")
    for task, keys in bases.items():
        require(set(labels[task]) == keys, "reference bases")
        for seq in labels[task].values():
            require(len(seq) == 6, "reference levels")
            for v in seq:
                check_bool(v)
            known = [v for v in seq if v is not None]
            require(known == sorted(known), "contradictory reference order")

    arms = [[0, 0] for _ in ARMS]
    passed_histogram = [0] * 4
    reasons = [0] * 3
    programs = [0] * 3
    scored = {}
    eligible = set()
    owners = defaultdict(set)
    for key, (g, states, rows) in pending.items():
        n = states.count(0)
        passed_histogram[n] += 1
        for state in states:
            programs[state] += 1
        arm = arms[ARMS.index(g.arm)]
        arm[0] += n
        if n == 3:
            eligible.add(key)
            arm[1] += 1
        else:
            reasons[(1 in states) + 2 * (2 in states) - 1] += 1
        for source in g.sources:
            owners[source].add(key)
        scored[key] = {
            (base, j): (score(state, vote, labels[g.task][base][j]), flag, state)
            for (base, j), (state, vote, flag) in rows.items()
        }

    paired = [0] * 4
    transitions = [[0] * 4 for _ in range(4)]
    unmatched = 0
    for t, m in sorted({k[:2] for k in scored}):
        a, b = (t, m, "A"), (t, m, "B")
        status = int(a in eligible) + 2 * int(b in eligible)
        paired[status] += 1
        if status != 3:
            continue
        for pos, (i, _, _) in scored[a].items():
            j = scored[b][pos][0]
            if i >= 4 or j >= 4:
                unmatched += 1
            else:
                transitions[i][j] += 1

    main = {k: v for k, v in scored.items() if k in eligible}
    clean = {
        k: v
        for k, v in main.items()
        if all(len(owners[s]) == 1 for s in pending[k][0].sources)
    }
    return {
        "programs": programs,
        "passed_histogram": passed_histogram,
        "reasons": reasons,
        "arms": arms,
        "paired": paired,
        "transitions": transitions,
        "unmatched": unmatched,
        "distinct_sources": len(owners),
        "distinct_triples": sum(len(set(pending[k][0].sources)) == 3 for k in eligible),
        "main": summarize(main),
        "excluded": summarize({k: v for k, v in scored.items() if k not in eligible}),
        "all": summarize(scored),
        "without_cross_group_repeats": summarize(clean),
    }
