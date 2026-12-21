"""Render the V0.4 aggregate report. Only numeric summaries go into the browser."""

from pathlib import Path
import json
from .metrics import evaluate

NAMES = {"R": "随机", "B": "边界", "M": "单调性", "T": "约束翻转", "H": "混合"}
PALETTE = ["#5a7691", "#066f61", "#7757a7", "#b75b24", "#2b639f"]


def overview(data):
    result = evaluate(data)
    s = result["F_all"]
    sub = result["F_public"]
    lines = [
        """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 410" width="1080" height="410" role="img" aria-labelledby="title desc">
<title id="title">V0.4 五种方法的程序级检出对照</title>
<desc id="desc">同样的十八份程序，各方法执行十二个隐藏位置。全样本中边界检出十四份，公测通过子集五种方法检出相同的三份。</desc>
<rect width="1080" height="410" rx="18" fill="#f3f7fa"/>
<g font-family="Microsoft YaHei, PingFang SC, Noto Sans CJK SC, sans-serif" fill="#18314b">
<text x="38" y="40" font-size="16" font-weight="bold" fill="#087366">V0.4　 /　需求驱动测试</text>
<text x="38" y="85" font-size="29" font-weight="bold">同样测试 12 次，能检出多少份错误程序？</text>
<text x="1040" y="79" text-anchor="end" font-size="16" fill="#52677a">功能口径　·　三道开发题</text>
<rect x="26" y="108" width="1028" height="244" rx="12" fill="white"/>
<g font-size="16" fill="#536979"><text x="50" y="141">方法</text><text x="192" y="141">全部候选中的检出数</text><text x="730" y="141">公测通过后</text><text x="900" y="141">无效位置</text></g>"""
    ]
    for j, (m, name) in enumerate(NAMES.items()):
        y = 175 + 38 * j
        a = s["methods"][m]
        b = sub["methods"][m]
        lines.append(f'''<text x="50" y="{y}" font-size="18">{name}</text>
<rect x="192" y="{y - 14}" width="390" height="15" rx="4" fill="#e6edf3"/>
<rect x="192" y="{y - 14}" width="{390 * a["count"] / s["n"]:.1f}" height="15" rx="4" fill="{PALETTE[j]}"/>
<g font-size="18" font-weight="bold">
<text x="604" y="{y}">{a["count"]} / {s["n"]}</text>
<text x="751" y="{y}">{b["count"]} / {sub["n"]}</text>
<text x="900" y="{y}">{a["missing"]} / {s["n"] * 12}</text></g>''')
    lines.append("""<text x="38" y="387" font-size="16" fill="#506579">检出按至少一次布尔误答的候选计数。无效位置按全体执行计数，仍占预算。未检出不能证明程序正确。</text>
</g></svg>""")
    return "\n".join(lines) + "\n"


def html(data):
    payload = dict(
        scopes=evaluate(data),
        names=NAMES,
        colors=PALETTE,
        costs=data["costs"],
        pilot=data["pilot"],
        meta=data["meta"],
    )
    src = Path(__file__).with_name("report.html.template").read_text("utf-8")
    safe = json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).replace("<", r"\u003c")
    return src.replace("@@METRICS@@", safe)
