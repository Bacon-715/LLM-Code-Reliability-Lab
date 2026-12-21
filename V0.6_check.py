"""Verify V0.6 measurements and rebuild the offline public report."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from v06 import metrics as mt, report  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true", help="regenerate the public HTML and SVG"
    )
    options = parser.parse_args()
    data = mt.load(ROOT / "results/V0.6_counts.json")
    total = 0
    for layer, pool in data["pools"].items():
        s = mt.sample(data["population"]["F"], layer)
        print(
            f"{layer}  groups={s['groups']}  unanimous={s['same']}  wrong={s['hits']}  time limit={mt.cap(pool, 'time', 25)} ns"
        )
        if not s["hits"]:
            print("No positive examples. Detection recall is undefined.")
        for method in mt.MODES:
            complete = mt.summary(pool, "full", 100, method)
            main = mt.summary(pool, "time", 25, method)
            print(
                f"{method:>7}  solves={complete['solves']:g}  total_ms={complete['ns'] / 1e6:.5f}  checked={main['positions']:g}  error_bases={main['bases']:g}"
            )
        for baseline in ("direct", "exact"):
            print(
                "Full time savings (ns), cross vs",
                baseline,
                mt.paired(pool, "full", 100, "ns", baseline=baseline),
            )
        total += sum(
            1 + sum(len(method[k]) for k in mt.KINDS[:-1])
            for trial in pool["rounds"]
            for method in trial.values()
        )
    for key, render in [
        ("overview.svg", report.overview),
        ("report.html", report.html),
    ]:
        dest = ROOT / "docs" / ("V0.6_" + key)
        output = render(data).encode("utf-8")
        if options.write:
            dest.write_bytes(output)
        elif dest.read_bytes().replace(b"\r\n", b"\n") != output:
            raise ValueError("Stale public artifact: " + dest.name)
    print(f"V0.6 verified {total} aggregate rows, HTML and SVG.")


if __name__ == "__main__":
    main()
