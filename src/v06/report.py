"""Generate the two public views strictly from the checked numeric release."""

import json
from pathlib import Path
from . import metrics as mt

NAMES = ("逐项求解", "相同输入缓存", "跨阈值复用")
COLORS = ("#536B7C", "#3967C2", "#007F70")


def overview(data):
    mt.validate(data)
    main = data["pools"]["main"]
    all_pool = data["pools"]["all"]
    complete = [mt.summary(main, "full", 100, m) for m in mt.MODES]
    n = complete[0]["positions"]
    diagnostic = mt.summary(all_pool, "full", 100, "direct")
    saved = 100 * (1 - complete[2]["solves"] / complete[0]["solves"])
    bars = []
    for i, (r, label, color) in enumerate(zip(complete, NAMES, COLORS, strict=True)):
        y = 203 + 56 * i
        bars.append(
            f'<text x="43" y="{y + 6}" font-size="20" font-weight="600">{label}</text>'
        )
        for start, key, scale in [(220, "solves", 1), (677, "ns", 1e6)]:
            maximum = max(v[key] for v in complete)
            width = 279 * r[key] / maximum if maximum else 0
            val = f"{r[key] / scale:.3f}" if key == "ns" else f"{r[key]:g}"
            bars.append(
                f'<rect x="{start}" y="{y - 9}" width="279" height="18" rx="4" fill="#e7edf1"/>'
            )
            bars.append(
                f'<rect x="{start}" y="{y - 9}" width="{width:.3f}" height="18" rx="4" fill="{color}"/>'
            )
            bars.append(
                f'<text x="{start + 375}" y="{y + 7}" font-size="22" text-anchor="end" font-weight="700" fill="{color}">{val}</text>'
            )
    text = (
        "合格组未出现同错，无法估计检出率。"
        if not complete[0]["hits"]
        else f"合格组确认 {complete[0]['hits']:g} 处同错。"
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" role="img" viewBox="0 0 1100 440" width="1100" height="440" aria-labelledby="title desc">
<title id="title">V0.6 核验证据复用</title>
<desc id="desc">全量核验合格组 {n:g} 个同答位置。跨阈值复用比逐项求解少做 {saved:.2f}% 的完整搜索。{text}</desc>
<rect width="1100" height="440" rx="18" fill="#f9fbfc"/>
<path d="M18 0H1082Q1100 0 1100 18V114H0V18Q0 0 18 0" fill="#112e43"/>
<g font-family="system-ui, Microsoft YaHei, PingFang SC, sans-serif" fill="#183549">
<text x="43" y="37" font-weight="700" font-size="16" letter-spacing="2.2" fill="#82e4cc">V0.6　/　核验证据复用</text>
<text x="43" y="85" font-size="30" font-weight="700" fill="white">跨阈值复用减少了 {saved:.2f}% 的完整求解</text>
<text x="1053" y="83" font-size="18" text-anchor="end" fill="#ecf5fa">合格组 · {n:g} 个同答位置 · 12 轮中位数</text>
<g fill="#496475" font-size="17"><text x="43" y="157">方法</text><text x="220" y="157">完整求解次数</text><text x="677" y="157">全量核验耗时（毫秒）</text></g>
{"".join(bars)}
<path d="M43 355H1054" stroke="#cfdee5"/>
<text x="43" y="391" font-size="19" font-weight="600">{text}</text>
<text x="43" y="419" font-size="17" fill="#466174">含未通过公测组的诊断另计，共 {diagnostic["positions"]:g} 个同答位置、{diagnostic["hits"]:g} 个同错位置、{diagnostic["bases"]:g} 个同错底例。</text>
</g></svg>
"""


def html(data):
    mt.validate(data)
    source = Path(__file__).with_name("report.html.template").read_text("utf-8")
    mt.require(source.count("@@DATA@@") == 1, "template placeholder")
    # No records, paths or arbitrary text are accepted by the schema.
    return source.replace(
        "@@DATA@@", json.dumps(data, separators=(",", ":"), sort_keys=True)
    )
