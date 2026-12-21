"""Validate the public V0.4 tables and synthetic examples with CPython 3.12+."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from v04 import design, metrics, report

# Separate public demonstration. The historical run used a different generator
# schedule and private inputs. No examples here enter the published counts.
DEMO = {"g5": "demo-g55", "c5": "demo-c51", "p5": "demo-p50"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        action="store_true",
        help="regenerate the summary SVG and offline report",
    )
    args = parser.parse_args()
    data = metrics.load(ROOT / "results/V0.4_counts.json")
    results = metrics.evaluate(data)
    for name, s in results.items():
        nums = [s["methods"][m]["count"] for m in metrics.METHODS]
        print(
            f"{name}: n={s['n']} R/B/M/T/H={nums} union={s['union']} wrong={s['wrong']}/{s['valid']} invalid={s['missing']}"
        )
    for k, d in results["F_all"]["relations"].items():
        print(
            f"{k}: alerts on erroneous complete pairs={d['alerts']}/{d['positive']} unresolved={d['unresolved']}"
        )
    print("Replayed mix mean:", results["F_all"]["replay"]["mean"])
    print(
        "Synthetic generator and dual-oracle checks:",
        sum(design.check_demo(t, seed) for t, seed in DEMO.items()),
    )
    for path, render in (
        ("V0.4_overview.svg", report.overview),
        ("V0.4_report.html", report.html),
    ):
        dest = ROOT / "docs" / path
        content = render(data).encode("utf-8")
        if args.write:
            dest.write_bytes(content)
        elif dest.read_bytes().replace(b"\r\n", b"\n") != content:
            raise ValueError("Stale visualization: " + path)
    print("V0.4 public checks passed. No archived candidates were executed.")


if __name__ == "__main__":
    main()
