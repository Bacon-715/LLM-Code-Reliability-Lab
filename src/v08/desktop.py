"""Single-user Windows launcher. Start grading in a separate process for reliable CPU accounting."""

import os
import subprocess
import sys
import tempfile
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import batch, cards, runtime


def launch():
    root = tk.Tk()
    root.title("程序设计课 · 需求复核台 V0.8")
    root.minsize(590, 375)
    frame = ttk.Frame(root, padding=24)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(0, weight=1)

    def text(label, row, **kwargs):
        ttk.Label(frame, text=label, **kwargs).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=5
        )

    text("批量核验 Python 作业", 0, font=("Microsoft YaHei", 16, "bold"))
    text("每份作业为一个 .py 文件，入口是 solve(nums)。全程本地运行。", 1)
    names = {v[0]: k for k, v in cards.TASKS.items()}
    choice = ttk.Combobox(frame, state="readonly", values=[*names, "载入 JSON 任务卡…"])
    choice.current(0)
    choice.grid(row=2, column=0, sticky="ew", pady=8)

    def demo():
        webbrowser.open((batch.ROOT / "docs/V0.8_report.html").as_uri())

    ttk.Button(frame, text="打开公开演示", command=demo).grid(
        row=2, column=1, padx=(12, 0)
    )
    directory = tk.StringVar()

    def pick():
        result = filedialog.askdirectory(parent=root, title="选择作业文件夹")
        if result:
            directory.set(result)

    ttk.Entry(frame, textvariable=directory, state="readonly").grid(
        row=3, column=0, sticky="ew", pady=8
    )
    ttk.Button(frame, text="选择作业目录", command=pick).grid(
        row=3, column=1, padx=(12, 0)
    )
    text("报告含题目和用例，默认保存在 local/v08。请保留原文件以便复算。", 4)
    status = tk.StringVar(value="请选择任务和作业目录。")
    ttk.Label(frame, textvariable=status, wraplength=510).grid(
        row=5, column=0, columnspan=2, sticky="w", pady=10
    )

    def start():
        src = directory.get()
        if not src:
            return pick()
        task = names.get(choice.get()) or filedialog.askopenfilename(
            parent=root, title="选择任务卡", filetypes=[("JSON", "*.json")]
        )
        if not task:
            return
        try:
            card = cards.builtin(task) if task in cards.TASKS else cards.load(task)
            n = len(batch.paths(src))
            runtime.dependencies()
        except (OSError, ValueError) as e:
            messagebox.showerror("无法启动", str(e), parent=root)
            return
        rules = "\n".join(
            ("• " if code != "manual" else "需人工复核 · ") + s
            for code, s in cards.bind(card)
        )
        if not messagebox.askokcancel(
            "确认教学要求",
            card["goal"]
            + "\n\n"
            + rules
            + f"\n\n共 {n} 份作业，每份 {len(card['cases'])} 个用例。",
            parent=root,
        ):
            return
        button.state(["disabled"])
        status.set("正在启动隔离环境…")
        py = Path(sys.executable).with_name("python.exe")
        log = tempfile.TemporaryFile()
        try:
            proc = subprocess.Popen(
                [
                    str(py),
                    "-I",
                    "-B",
                    "-X",
                    "utf8",
                    "-u",
                    str(batch.ROOT / "V0.8_lab.py"),
                    "grade",
                    task,
                    src,
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
        except OSError as e:
            log.close()
            button.state(["!disabled"])
            status.set("启动失败 " + str(e))
            return
        status.set(f"正在本机核验 {n} 份提交，完成后自动打开报告。")

        def poll():
            if proc.poll() is None:
                root.after(400, poll)
                return
            log.seek(0)
            lines = log.read().decode("utf8", errors="replace").splitlines()
            log.close()
            button.state(["!disabled"])
            if (
                proc.returncode
                or not lines
                or not lines[-1].startswith("已生成本地报告 ")
            ):
                status.set(lines[-1] if lines else "未生成报告，请从命令行检查。")
                return
            path = Path(lines[-1].split(" ", 1)[1])
            if (
                path.resolve().is_relative_to(batch.PRIVATE.resolve())
                and path.name == "report.html"
            ):
                status.set("已保存批次 " + path.parent.name)
                webbrowser.open(path.as_uri())

        root.after(400, poll)

    button = ttk.Button(frame, text="确认要求并开始核验", command=start)
    button.grid(row=6, column=0, columnspan=2, sticky="ew", pady=9)
    root.mainloop()
