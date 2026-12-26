"""Local, pseudonymous batches. File names and digests remain in the local index."""

import hashlib
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path

from . import cards, report
from .evaluate import MAX_BYTES, evaluate
from .runtime import runner

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT / "local" / "v08"


def save(path, data):
    with path.open("xb") as f:
        f.write((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def version():
    return {
        name: fingerprint(
            Path(__file__).with_name(name).read_bytes().replace(b"\r\n", b"\n")
        )
        for name in ("guest.py.in", "cards.py", "evaluate.py", "runtime.py", "batch.py")
    }


def paths(folder):
    directory = Path(folder)
    cards.require(directory.is_dir(), "请选择含有 .py 文件的文件夹")
    files = sorted(
        (p for p in directory.iterdir() if p.suffix.lower() == ".py"),
        key=lambda p: p.name,
    )
    cards.require(1 <= len(files) <= 100, "每批请准备 1 至 100 个 .py 文件")
    cards.require(
        all(p.is_file() and not p.is_symlink() and not p.is_junction() for p in files),
        "只接受普通文件",
    )
    return files


def snapshot(directory):
    index = {}
    src = {}
    for i, path in enumerate(paths(directory), 1):
        cards.require(
            path.stat().st_size <= MAX_BYTES, "单个文件超过 16 KiB，未运行本批"
        )
        raw = path.read_bytes()
        cards.require(len(raw) <= MAX_BYTES, "文件发生变化，请重新检查")
        token = f"S{i:03d}"
        index[token] = {"file": path.name, "sha256": fingerprint(raw)}
        try:
            src[token] = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            src[token] = None
    return index, src


def analyze(vm, card, sources, progress=None):
    rows = []
    for token, src in sources.items():
        if progress:
            progress(f"核验 {token}  ·  {len(rows) + 1} / {len(sources)}")
        outcome = evaluate(vm, src, card)
        rows.append(dict(id=token, title=card["title"], goal=card["goal"], **outcome))
    return rows


def grade(card, directory, progress=None):
    cards.parse(card)
    index, src = snapshot(directory)
    if progress:
        progress("启动本地 WASI 隔离环境")
    vm = runner()
    rows = analyze(vm, card, src, progress)
    tag = (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        + "-"
        + secrets.token_hex(3)
    )
    out = PRIVATE / tag
    out.mkdir(parents=True, exist_ok=False)
    save(out / "index.json", index)
    save(out / "task.json", card)
    save(
        out / "observations.json",
        dict(
            version=version(),
            card=fingerprint((out / "task.json").read_bytes()),
            rows=rows,
        ),
    )
    (out / "report.html").write_bytes(report.render(rows).encode())
    return out


def replay(folder, directory, progress=None):
    folder = Path(folder)

    def read(name):
        return json.loads((folder / name).read_bytes())

    original = read("observations.json")
    cards.require(original["version"] == version(), "核验器版本不一致")
    cards.require(
        original["card"] == fingerprint((folder / "task.json").read_bytes()),
        "任务卡已更改，请重新建批",
    )
    card = cards.load(folder / "task.json")
    index, src = snapshot(directory)
    cards.require(
        index == read("index.json"), "提交文件、名称或内容发生变化，拒绝按原批次复算"
    )
    rows = analyze(runner(), card, src, progress)
    cards.require(rows == original["rows"], "两轮观测不一致，请人工检查")
    cards.require(
        report.render(rows).encode() == (folder / "report.html").read_bytes(),
        "本地报告与复算结果不一致",
    )
    return len(rows)
