"""Compare observations with a teacher's contract outside the guest. Never import the submission."""

from .cards import bind, expected, parse

MAX_BYTES = 16384
PHASES = ("syntax", "entry", "load", "call", "done", "timeout", "unavailable", "source")
CATEGORIES = ("extra", "function", "review", "clear")
LABELS = {
    "extra": "输出全对，发现违规",
    "function": "输出不符",
    "review": "待复核",
    "clear": "本轮未见问题",
}


def line(n):
    return n if type(n) is int and 1 <= n <= MAX_BYTES else 0


def transport(record):
    if record.get("status") == "candidate_timeout":
        return {"phase": "timeout"}
    obs = record.get("observation")
    if (
        record.get("status") != "ok"
        or record.get("value") is not True
        or type(obs) is not dict
    ):
        return {"phase": "unavailable"}
    phase = obs.get("phase")
    if (
        phase not in PHASES[:5]
        or type(obs.get("calls")) is not dict
        or type(obs.get("syntax")) is not dict
    ):
        return {"phase": "unavailable"}
    if phase == "done":
        if any(
            type(obs.get(k)) is not bool for k in ("intact", "mutated", "valid_type")
        ):
            return {"phase": "unavailable"}
        for key in ("after", "result"):
            v = obs.get(key)
            if v is not None and not (
                type(v) is list
                and len(v) <= 64
                and all(type(x) is int and abs(x) <= 1000000 for x in v)
            ):
                return {"phase": "unavailable"}
        if "result" not in obs or "after" not in obs:
            return {"phase": "unavailable"}
    return obs


def finding(rule, states):
    """Return the first decisive witness. No call inferred solely from a matching token."""
    if rule == "manual":
        return {"state": "review", "reason": "manual"}
    if rule in ("no_table", "no_slice"):
        for i, o in enumerate(states):
            if o["phase"] in ("entry", "load", "call", "done"):
                n = line(o["syntax"].get(rule))
                if n:
                    return {"state": "hit", "reason": rule, "line": n, "index": i}
                return {"state": "clear", "reason": "source_checked"}
        return {"state": "review", "reason": "incomplete"}
    hint = 0
    for i, o in enumerate(states):
        if o["phase"] != "done" or not o.get("intact"):
            continue
        calls = o["calls"]
        evidence = {"state": "hit", "index": i}
        if rule == "immutable" and o["mutated"]:
            return {
                **evidence,
                "reason": "mutation",
                "line": line(o.get("changed_at")),
                "after": o["after"],
            }
        if rule == "quiet" and "output" in calls:
            return {**evidence, "reason": "output", "line": line(calls["output"])}
        if rule == "no_sort":
            for name in ("sorted", "sort"):
                if name in calls:
                    return {**evidence, "reason": name, "line": line(calls[name])}
            hint = line(o["syntax"].get("sort_hint"))
    if hint:
        return {"state": "review", "reason": "sort_hint", "line": hint}
    if any(o["phase"] != "done" or not o.get("intact") for o in states):
        return {"state": "review", "reason": "incomplete"}
    return {"state": "clear", "reason": "sampled"}


def summarize(card, states):
    parse(card)
    if len(states) != len(card["cases"]):
        raise ValueError("incomplete test coverage")
    matches = errors = unknown = 0
    first = None
    for i, (case, o) in enumerate(zip(card["cases"], states, strict=True)):
        y = expected(card["task"], case)
        if o["phase"] != "done" or not o.get("intact"):
            unknown += 1
            if first is None:
                first = {
                    "reason": o["phase"] if o["phase"] != "done" else "instrument",
                    "index": i,
                    "line": line(o.get("line")),
                }
        elif not o["valid_type"] or o["result"] != y:
            errors += 1
            if first is None or errors == 1:
                first = {
                    "reason": "value" if o["valid_type"] else "type",
                    "index": i,
                    "expected": y,
                    "actual": o["result"],
                }
        else:
            matches += 1
    checks = [{"rule": r, "text": text, **finding(r, states)} for r, text in bind(card)]
    violation = any(r["state"] == "hit" for r in checks)
    pending = any(r["state"] == "review" for r in checks)
    correct = matches == len(states)
    category = (
        "function"
        if errors
        else "review"
        if unknown
        else "extra"
        if violation
        else "review"
        if pending
        else "clear"
    )
    for row in [first, *checks]:
        if row is not None and "index" in row:
            i = row["index"]
            row["input"] = card["cases"][i]["nums"]
            if states[i]["phase"] == "done":
                row["actual"] = states[i]["result"]
                row["expected"] = expected(card["task"], card["cases"][i])
    return dict(
        category=category,
        correct=correct,
        matched=matches,
        wrong=errors,
        unknown=unknown,
        first=first,
        checks=checks,
        violation=violation,
        pending=pending,
    )


def evaluate(vm, source, card):
    parse(card)
    if (
        type(source) is not str
        or not source.strip()
        or len(source.encode()) > MAX_BYTES
        or "\0" in source
    ):
        states = [{"phase": "source"} for _ in card["cases"]]
    else:
        states = [transport(vm.run(source, c["nums"])) for c in card["cases"]]
    return summarize(card, states)
