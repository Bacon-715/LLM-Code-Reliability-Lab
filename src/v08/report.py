"""Self-contained offline reviewer. Live batches never receive a source or a pilot panel."""

import json
from pathlib import Path

from .cards import require
from .evaluate import LABELS


def render(rows, study=None):
    if study is None:
        require(
            all(set(r).isdisjoint({"source", "file", "sha256", "path"}) for r in rows),
            "private columns",
        )
    payload = {"labels": LABELS, "rows": rows, "study": study}
    blob = json.dumps(
        payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )
    blob = blob.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    page = Path(__file__).with_name("review.html.template").read_text(encoding="utf8")
    return page.replace("__PAYLOAD__", blob)
