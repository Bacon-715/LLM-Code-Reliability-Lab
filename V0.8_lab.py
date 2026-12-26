"""本地 Python 作业核验。无参数启动教师界面，命令行支持建卡、批量核验和复算。"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from v08 import batch, cards, runtime  # noqa:E402


def choose(source):
    return cards.builtin(source) if source in cards.TASKS else cards.load(source)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="action")
    subs.add_parser("samples", help="生成四份手写排序示例，供桌面或命令行演练")
    prepare = subs.add_parser("prepare", help="仅安装两项已固定版本的 WASI 组件")
    prepare.add_argument("--from-dir", type=Path, help="已下载组件所在目录，离线安装")
    template = subs.add_parser("template", help="创建可编辑的本地任务卡")
    template.add_argument("task", choices=cards.TASKS)
    grade = subs.add_parser("grade", help="按任务卡核验文件夹内全部 .py 文件")
    grade.add_argument("task", help="sort、dedup、shift 或本地 JSON 任务卡")
    grade.add_argument("directory", type=Path)
    replay = subs.add_parser("replay", help="用原提交重新核验已保存的批次")
    replay.add_argument("batch", type=Path)
    replay.add_argument("directory", type=Path)
    a = p.parse_args()
    if a.action is None:
        from v08.desktop import launch

        launch()
    elif a.action == "samples":
        from v08.examples import EXAMPLES

        folder = batch.PRIVATE / "practice"
        folder.mkdir(parents=True, exist_ok=True)
        for i, (task, _, source) in enumerate(EXAMPLES, 1):
            if task == "sort":
                f = folder / f"demo_{i:02d}.py"
                if not f.exists():
                    with f.open("xb") as out:
                        out.write((source + "\n").encode())
        print("稳定排序演示作业（保留已有修改）", folder)
    elif a.action == "prepare":
        runtime.dependencies(a.from_dir, True)
        print("WASI 组件校验通过")
    elif a.action == "template":
        batch.PRIVATE.mkdir(parents=True, exist_ok=True)
        f = batch.PRIVATE / (a.task + ".json")
        if not f.exists():
            batch.save(f, cards.builtin(a.task))
        print("任务卡（保留已有修改）", f)
    elif a.action == "grade":
        folder = batch.grade(choose(a.task), a.directory, print)
        print("已生成本地报告", folder / "report.html")
    else:
        n = batch.replay(a.batch, a.directory, print)
        print("复算一致", n, "份提交")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ImportError, RuntimeError) as exc:
        raise SystemExit(f"未完成核验 · {exc}") from None
