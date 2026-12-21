"""Recompute statistics from approved group counts, with strict schema validation."""

import csv
import hashlib
import json
from collections import Counter
from itertools import product
from pathlib import Path

DIGEST = "0fc44f497d9b4cacf279f8a3b44701735e411cb5b663a48e62144fa9564ed796"
BATCHES = ("V0.1", "V0.2")
PROTOCOLS = ("S", "F")
GROUP_KEYS = ["passed", "full", "wrong_only", "incomplete_only", "mixed"]
POST = [
    "post_correct",
    "post_wrong",
    "post_timeout",
    "post_exception",
    "post_invalid",
    "post_compile",
    "post_missing",
    "post_infra",
]
VOTES = ["same_correct", "same_wrong", "split_correct", "split_wrong", "incomplete"]
OTHER = ["post_false_no", "vote_wrong_false_yes"]
SCREEN = ["n", "programs_with_error", "flagged", "overlap"]
HELD = [
    "folds",
    "incomplete",
    "observed_wrong",
    "flagged",
    "flagged_incomplete",
    "hit",
    "wrong_positions",
    "hit_positions",
]


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def methods(v):
    return ("monotonic",) if v == "V0.1" else ("monotonic", "flip", "either")


def batch(data, version, protocol, section="groups"):
    return [
        r
        for r in data[section]
        if r["version"] == version and r["protocol"] == protocol
    ]


def ratio(a, b):
    return a / b if b else None


def totals(rows):
    c = Counter({k: 0 for k in GROUP_KEYS + POST + VOTES + OTHER})
    for r in rows:
        c.update({k: r[k] for k in GROUP_KEYS + POST + VOTES + OTHER})
    valid = 48 * len(rows) - c["incomplete"]
    same = c["same_correct"] + c["same_wrong"]
    split = c["split_correct"] + c["split_wrong"]
    wrong = c["same_wrong"] + c["split_wrong"]
    individual = 3 * c["same_wrong"] + 2 * c["split_wrong"] + c["split_correct"]
    check(valid == same + split, "vote partition")
    return dict(
        c,
        groups=len(rows),
        n=3 * len(rows),
        positions=48 * len(rows),
        failures=c["passed"] - c["full"],
        wrong_programs=c["wrong_only"] + c["mixed"],
        unresolved_programs=c["incomplete_only"] + c["mixed"],
        same=same,
        split=split,
        valid=valid,
        vote_wrong=wrong,
        individual_errors=individual,
        coverage=ratio(valid, 48 * len(rows)),
        vote_rate=ratio(wrong, valid),
        individual_rate=ratio(individual, 3 * valid),
        gain=ratio(100 * (individual - 3 * wrong), 3 * valid),
        post_false_yes=c["post_wrong"] - c["post_false_no"],
        vote_false_no=wrong - c["vote_wrong_false_yes"],
    )


def summarize(rows):
    main = totals([r for r in rows if r["passed"] == 3])
    gains = [totals([r])["gain"] for r in rows if r["incomplete"] < 48]
    tasks = sorted({r["group"][:2] for r in rows})
    return {
        "all": totals(rows),
        "eligible": main,
        "macro": ratio(sum(gains), len(gains)),
        "drops": {t: totals([r for r in rows if r["group"][:2] != t]) for t in tasks},
        "families": {f: totals([r for r in rows if r["group"][0] == f]) for f in "gcp"},
    }


def validate(data):
    check(
        set(data) == {"version", "groups", "screening", "holdout"}
        and data["version"] == "V0.3",
        "format",
    )
    for key, dim, fields, size in [
        ("groups", "group", GROUP_KEYS + POST + VOTES + OTHER, 48),
        ("screening", "method", SCREEN, 8),
        ("holdout", "method", HELD, 8),
    ]:
        table = data[key]
        check(len(table) == size, key + " row count")
        for r in table:
            check(
                set(r) == set(fields) | {"version", "protocol", dim},
                key + " unexpected field",
            )
            check(
                all(type(r[f]) is int and r[f] >= 0 for f in fields),
                key + " numeric type",
            )
    for v, p in product(BATCHES, PROTOCOLS):
        rows = batch(data, v, p)
        tags = "1" if v == "V0.1" else "234"
        expected = {a + b + "-" + m for a, b, m in product("gcp", tags, ("qwen", "yi"))}
        check(
            len(rows) == len(expected) and {g["group"] for g in rows} == expected,
            "missing or duplicate group",
        )
        for r in rows:
            check(
                r["passed"] <= 3 and sum(r[k] for k in GROUP_KEYS[1:]) == r["passed"],
                "failure partition",
            )
            check(sum(r[k] for k in POST) == 48 * r["passed"], "hidden position count")
            check(sum(r[k] for k in VOTES) == 48, "vote position count")
            z = totals([r])
            check(z["post_false_yes"] >= 0 and z["vote_false_no"] >= 0, "direction")
            for programs, positions in [
                (z["wrong_programs"], r["post_wrong"]),
                (z["unresolved_programs"], sum(r[k] for k in POST[2:])),
            ]:
                check(
                    programs <= positions <= 48 * programs, "program vs position counts"
                )
        a = totals(rows)
        diag = batch(data, v, p, "screening")
        hold = batch(data, v, p, "holdout")
        for table in (diag, hold):
            check(
                len(table) == len(methods(v))
                and {row["method"] for row in table} == set(methods(v)),
                "method set",
            )
        for x in diag:
            check(
                x["n"] == a["passed"]
                and x["programs_with_error"] == a["wrong_programs"],
                "screen denominator",
            )
            check(
                x["overlap"] <= min(x["flagged"], x["programs_with_error"])
                and x["flagged"] - x["overlap"] <= x["n"] - x["programs_with_error"],
                "screen overlap",
            )
        for x in hold:
            check(
                x["folds"] == a["passed"] * 8
                and x["wrong_positions"] == a["post_wrong"],
                "fold denominator",
            )
            check(
                x["observed_wrong"] <= x["wrong_positions"] <= 6 * x["observed_wrong"],
                "fold error count",
            )
            check(
                x["hit"]
                <= x["hit_positions"]
                <= min(x["wrong_positions"], 6 * x["hit"]),
                "fold hit count",
            )
            check(
                x["hit"] <= min(x["flagged"], x["observed_wrong"])
                and x["flagged"] - x["hit"] <= x["folds"] - x["observed_wrong"],
                "fold coverage",
            )
            check(
                x["flagged_incomplete"] <= min(x["incomplete"], x["flagged"])
                and x["incomplete"] <= x["folds"],
                "incomplete folds",
            )
            check(
                x["observed_wrong"] == hold[0]["observed_wrong"]
                and x["incomplete"] == hold[0]["incomplete"],
                "fold definitions",
            )
        if v == "V0.2":
            for table, fields in [
                (diag, ["flagged", "overlap"]),
                (hold, ["flagged", "hit", "hit_positions", "flagged_incomplete"]),
            ]:
                z = {x["method"]: x for x in table}
                for f in fields:
                    u, w = z["monotonic"][f], z["flip"][f]
                    check(max(u, w) <= z["either"][f] <= u + w, "signal union bounds")
    return data


def load(path):
    raw = Path(path).read_bytes()
    check(hashlib.sha256(raw).hexdigest() == DIGEST, "V0.3 aggregate file changed")
    return validate(json.loads(raw))


def compare_previous(data, folder):
    """Verify continuity if the two earlier public releases are installed."""
    a = folder / "V0.1_program_counts.csv"
    b = folder / "V0.2_counts.json"
    if not a.exists() and not b.exists():
        return False
    with a.open(encoding="utf-8-sig", newline="") as f:
        legacy = list(csv.DictReader(f))
    check(len(legacy) == 36, "V0.1 size")
    second = json.loads(b.read_bytes())
    for p, name in [("S", "primary"), ("F", "diagnostic")]:
        for r in batch(data, "V0.1", p):
            group = [
                q
                for q in legacy
                if q["protocol"] == name and q["job"][:-2] == r["group"]
            ]
            passed = [q for q in group if q["public_correct"] == "2"]
            check(
                len(group) == 3
                and len(passed) == r["passed"]
                and sum(q["hidden_correct"] == "48" for q in passed) == r["full"],
                "V0.1 passes",
            )
            check(
                sum(int(q["hidden_wrong"]) for q in passed) == r["post_wrong"],
                "V0.1 wrong",
            )
        old_name = "strict" if p == "S" else "functional"
        previous = {
            row["group"]: row for row in second["groups"] if row["protocol"] == old_name
        }
        new = batch(data, "V0.2", p)
        check(len(previous) == len(new), "V0.2 groups")
        for r in new:
            check(
                all(previous[r["group"]][k] == r[k] for k in ["passed"] + VOTES),
                "V0.2 votes",
            )
        m = totals(new)
        for old, newfield in [
            ("all50", "full"),
            ("public_then_wrong", "wrong_programs"),
            ("public_then_incomplete", "unresolved_programs"),
        ]:
            check(second["programs"][old_name][old] == m[newfield], "V0.2 programs")
    return True
