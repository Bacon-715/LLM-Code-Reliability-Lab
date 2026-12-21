"""Validate V0.7 aggregate tables, paired contrasts and offline artifacts."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from v07 import metrics, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true", help="regenerate the HTML and SVG"
    )
    args = parser.parse_args()
    data = metrics.read(ROOT / "results/V0.7_counts.json")
    rows = changed = trials = 0
    for tag in "AB":
        b = data[tag]
        g = next(
            x for x in b["groups"] if x["protocol"] == "F" and x["layer"] == "main"
        )
        print(
            f"{tag}: eligible={g['n']}, unanimous={g['same']}, shared_errors={g['shared']}"
        )
        if not g["n"]:
            print("No eligible groups. Primary comparison unavailable.")
        elif not g["shared"]:
            print("No positive cases. Shared error recall is undefined.")
        rows += len(b["summary"]) * metrics.ROUNDS
        for s in b["mechanism"]:
            if s["method"] == "rescue":
                changed += s["changed"]
                trials += s["trajectories"]
    print(f"Recorded order changes vs direct: {changed}/{trials}")
    for p in data["B"]["pairs"]:
        if (
            p["layer"] == "main"
            and p["metric"] == "inputs"
            and p["pct"] == 25
            and p["control"] == "direct"
        ):
            print(
                f"B 25% {p['kind']} coverage, rescue vs direct: W/T/L {p['win']}/{p['tie']}/{p['loss']}, median delta {p['median']:g}"
            )
    for name, render in (
        ("report.html", report.html),
        ("overview.svg", report.overview),
    ):
        path = ROOT / "docs" / ("V0.7_" + name)
        result = render(data).encode("utf-8")
        if args.write:
            path.write_bytes(result)
        elif path.read_bytes().replace(b"\r\n", b"\n") != result:
            raise ValueError(f"Stale artifact {path.name}")
    print(f"V0.7 verified {rows} aggregate rows, HTML and SVG.")


if __name__ == "__main__":
    main()
