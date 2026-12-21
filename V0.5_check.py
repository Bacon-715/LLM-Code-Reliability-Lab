"""Verify aggregate-only V0.5 results and regenerate the public visualizations."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from v05 import metrics, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true", help="rebuild the public SVG and HTML"
    )
    args = parser.parse_args()
    data = metrics.load(ROOT / "results/V0.5_counts.json")
    results = metrics.evaluate(data)
    for p, scopes in results.items():
        for layer in metrics.SCOPES:
            s = scopes[layer]
            print(
                f"{p}/{layer}: groups={s['groups']} unanimous errors={s['shared']}/{s['same']} "
                f"vote errors={s['vote_wrong']}/{s['known']} invalid={s['invalid']} unknown={s['unknown']}"
            )
    f = results["F"]["main"]
    for policy, s in f["screens"].items():
        print(
            f"{policy}: reviewed={s['review']} missed vote errors={f['vote_wrong'] - s['found']} "
            f"missed unanimous errors={f['shared'] - s['shared']}"
        )
    print("Paired prompt analysis:", results["F"]["comparison"])
    full, exact, check = data["reuse"]
    print(f"Post-hoc full solves: {full + exact + check} -> {full + check} -> {full}")
    for name, builder in [
        ("overview.svg", report.overview),
        ("report.html", report.html),
    ]:
        dest = ROOT / "docs" / ("V0.5_" + name)
        generated = builder(data).encode("utf-8")
        if args.write:
            dest.write_bytes(generated)
        elif dest.read_bytes().replace(b"\r\n", b"\n") != generated:
            raise ValueError("Stale publication file: " + dest.name)
    print(
        "V0.5 public checks passed. No private records or candidate execution required."
    )


if __name__ == "__main__":
    main()
