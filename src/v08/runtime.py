"""Reuse the pinned V0.1 WASI runner with a separate in-memory guest program."""

import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from .cards import require

SRC = Path(__file__).resolve().parents[1]
SB = SRC / "sandbox"
WHEEL = "wasmtime-51.0.0-py3-none-win_amd64.whl"
ARCHIVES = ("python-3.11.9-wasi_sdk-16.zip", WHEEL)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def dependencies(local=None, install=False):
    require(os.name == "nt" and sys.maxsize > 2**32, "本地隔离执行需要 Windows x64")
    spec = json.loads((SRC / "dependencies.json").read_bytes())
    sums = json.loads((SRC / "environment.json").read_bytes())["download_sha256"]
    msg = "缺少隔离组件。请先运行 V0.8_lab.py prepare"
    for name in ARCHIVES:
        key = "sandbox/" + name
        dst = SB / name
        if install and not dst.exists():
            SB.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=SB) as folder:
                tmp = Path(folder) / name
                if local:
                    shutil.copyfile(Path(local) / name, tmp)
                else:
                    with (
                        urllib.request.urlopen(spec[key][0], timeout=90) as r,
                        tmp.open("wb") as f,
                    ):
                        require(r.url.startswith("https://"), "HTTPS required")
                        shutil.copyfileobj(r, f)
                require(digest(tmp) == sums[key], "隔离组件校验失败")
                tmp.rename(dst)
        require(dst.is_file(), msg)
        require(digest(dst) == sums[key], "隔离组件校验失败")
    vendor = SB / "vendor"
    with zipfile.ZipFile(SB / WHEEL) as archive:
        known = set()
        for n in archive.namelist():
            if n.endswith("/"):
                continue
            known.add(n)
            dst = vendor / n
            require(
                dst.resolve().is_relative_to(vendor.resolve()), "invalid archive path"
            )
            if install and not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                with dst.open("xb") as f:
                    f.write(archive.read(n))
            require(dst.is_file(), msg)
            if not n.endswith(".dist-info/RECORD"):
                require(dst.read_bytes() == archive.read(n), "wasmtime 文件不匹配")
        for f in vendor.rglob("*"):
            require(not f.is_symlink() and not f.is_junction(), "unexpected link")
            if f.is_file() and "__pycache__" not in f.parts:
                require(
                    f.relative_to(vendor).as_posix() in known, "unexpected vendor file"
                )


def runner():
    dependencies()
    # Separate instance so the original runner and its historical file hash stay intact.
    spec = importlib.util.spec_from_file_location("_course_wasi", SRC / "isolation.py")
    vm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vm)
    vm.GUEST = Path(__file__).with_name("guest.py.in").read_text(encoding="utf-8")
    return vm.Runner()
