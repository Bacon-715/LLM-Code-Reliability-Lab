"""Reconstruct the public V0.3 report with CPython 3.12+, no model or network."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from v03 import baseline, oracle, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        action="store_true",
        help="Regenerate the two aggregate-only visualizations",
    )
    args = parser.parse_args()
    folder = ROOT / "results"
    data = baseline.load(folder / "V0.3_counts.json")
    prior = baseline.compare_previous(data, folder)
    for version in baseline.BATCHES:
        for protocol in baseline.PROTOCOLS:
            rows = baseline.batch(data, version, protocol)
            summary = baseline.summarize(rows)
            a = summary["all"]
            e = summary["eligible"]
            print(
                f"{version} {protocol}  programs={a['n']} public={a['passed']} all50={a['full']} "
                f"post_fail={a['failures']} eligible_errors={e['vote_wrong']}/{e['valid']} "
                f"diagnostic_errors={a['vote_wrong']}/{a['valid']} shared_errors={a['same_wrong']}/{a['same']}"
            )
    for row in baseline.batch(data, "V0.2", "F", "holdout"):
        print(
            f"{row['method']}: flags={row['flagged']}/{row['folds']}, "
            f"overlap={row['hit']}/{row['observed_wrong']}, "
            f"wrong positions covered={row['hit_positions']}/{row['wrong_positions']}"
        )
    count = oracle.selftest()
    print("Synthetic solver checks:", count, "Prior releases compared:", prior)
    for name, render in [
        ("V0.3_overview.svg", report.overview),
        ("V0.3_report.html", report.html),
    ]:
        path = ROOT / "docs" / name
        rendered = render(data).encode("utf-8")
        if args.write:
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(rendered)
        elif path.read_bytes().replace(b"\r\n", b"\n") != rendered:
            raise ValueError("Stale visualization: " + name)
    print("V0.3 checks passed. Only released counts and synthetic inputs were used.")


if __name__ == "__main__":
    main()
