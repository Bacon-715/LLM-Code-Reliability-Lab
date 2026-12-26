"""Check the anonymous pilot and the public, handwritten demonstration offline."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from v08 import cards, examples, pilot, report  # noqa: E402

DEMO_SHA = "3f3a16152232673aac31ced74cb21e4adc580aabe3222df9eef1452ad12961f5"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--wasi",
        action="store_true",
        help="rerun the 8 handwritten demonstrations in WASI",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="rebuild the public demo from a fresh WASI run",
    )
    opts = parser.parse_args()
    d = pilot.load()
    out = ROOT / "docs/V0.8_report.html"
    if opts.wasi or opts.write:
        from v08.runtime import runner

        rows = examples.demo(runner())
    else:
        payload = (
            out.read_text(encoding="utf8")
            .split('id="payload">', 1)[1]
            .split("</script>", 1)[0]
        )
        rows = json.loads(payload)["rows"]
    blob = json.dumps(
        rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    cards.require(
        hashlib.sha256(blob).hexdigest() == DEMO_SHA, "demo observations differ"
    )
    cards.require(len(rows) == len(examples.EXAMPLES), "demo count")
    for i, r in enumerate(rows):
        c, category, source = examples.fixture(i)
        cards.require(
            (r["category"], r["title"], r["source"]) == (category, c["title"], source),
            "fixture mismatch",
        )
        cards.require(
            r["matched"] + r["wrong"] + r["unknown"] == len(c["cases"]), "coverage"
        )
    expected = report.render(rows, d)
    if opts.write:
        out.write_bytes(expected.encode("utf8"))
    else:
        cards.require(expected == out.read_text(encoding="utf8"), "outdated report")
    print("V0.8: 8 synthetic demos, offline HTML and aggregate margins verified.")
    for key in ("total", "unique"):
        s = d[key]
        print(
            key,
            s["n"],
            "all outputs correct",
            s["full"],
            "correct with rule findings",
            s["extra"],
            "unresolved",
            s["review"],
        )
    print("No model responses or private submissions loaded.")


if __name__ == "__main__":
    main()
