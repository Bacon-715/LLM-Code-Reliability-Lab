"""Deterministic reports built from approved, aggregate-only columns."""

import json
from pathlib import Path

LABELS = {
    "serial": "顺序续算",
    "rr": "单片轮转",
    "fixed": "双片轮转",
    "direct": "本点打分",
    "cover": "完整覆盖奖励",
    "rescue": "替代奖励",
}


def html(data):
    tpl = Path(__file__).with_name("report.html.template").read_text(encoding="utf-8")
    allowed = ("stats", "groups", "totals", "limits", "mechanism", "summary", "pairs")
    view = {tag: {k: data[tag][k] for k in allowed} for tag in "AB"}
    view["paired"] = data["paired"]
    payload = json.dumps(
        view, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).replace("<", r"\u003c")
    executions = sum(data[t]["collection"]["wasi"] for t in "AB")
    n = next(
        s["n"] for s in data["paired"] if s["protocol"] == "F" and s["slice"] == "total"
    )
    subtitle = f"3 道新题　·　2 款本地模型　·　{n} 对模型回答（共 {2 * n} 份）　·　{executions:,} 次隔离执行"
    return tpl.replace("__SUBTITLE__", subtitle).replace("__DATA__", payload)


def overview(data):
    """Same scale for two budget definitions. Retain the full input denominator."""
    b = data["B"]
    n = b["totals"]["main"]["inputs"]
    positions = b["totals"]["main"]["positions"]
    series = {
        (s["kind"], s["method"]): s["inputs"]
        for s in b["summary"]
        if s["layer"] == "main" and s["pct"] == 25
    }
    pair = next(
        p
        for p in b["pairs"]
        if p["layer"] == "main"
        and p["kind"] == "time"
        and p["control"] == "direct"
        and p["pct"] == 25
        and p["metric"] == "inputs"
    )
    svg = [
        f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 494" width="1000" height="494" role="img" aria-labelledby="title desc">
<title id="title">V0.7 探索性 B 批，25% 预算下六种策略核验的输入数</title>
<desc id="desc">同一批 {n} 个不同输入，每轮先跨规格求和，再取 12 轮中位数。没有共同错误正例。</desc>
<rect width="1000" height="494" rx="18" fill="#f2f6f7"/>
<g font-family="Segoe UI, Microsoft YaHei, Noto Sans CJK SC, sans-serif" fill="#143545">
<rect x="32" y="26" width="72" height="30" rx="7" fill="#143545"/>
<text x="68" y="47" font-size="17" fill="white" text-anchor="middle" font-weight="bold">V0.7</text>
<text x="119" y="48" font-size="23" font-weight="bold">给定 25% 预算，六种策略能核验多少个输入？</text>
<text x="34" y="84" font-size="16" fill="#506779">探索性 B 批  /  公测通过后按生成顺序入组  /  12 轮中位数  /  灰条为全部 {n} 个输入</text>
<rect x="25" y="104" width="950" height="303" rx="12" fill="white"/>
<g font-size="16" font-weight="bold"><text x="46" y="137">策略</text><text x="202" y="137" fill="#087d70">等时间</text><text x="587" y="137" fill="#425fa2">等工作量</text></g>"""
    ]
    for index, (method, label) in enumerate(LABELS.items()):
        y = 173 + index * 40
        svg.append(f'<text x="46" y="{y}" font-size="17">{label}</text>')
        for kind, x, color in (("time", 202, "#078477"), ("work", 587, "#4a65ad")):
            val = series[kind, method]
            svg.append(
                f'<rect x="{x}" y="{y - 13}" width="296" height="14" rx="5" fill="#e7eef1"/><rect x="{x}" y="{y - 13}" width="{296 * val / n:.3f}" height="14" rx="5" fill="{color}"/><text x="{x + 353}" y="{y}" font-size="17" font-weight="bold" text-anchor="end">{val:g}</text>'
            )
    svg.append(f"""<text x="34" y="441" font-size="17" font-weight="bold">等时间下，替代奖励相对本点打分的覆盖量为 {pair["win"]} 胜、{pair["tie"]} 平、{pair["loss"]} 负，配对差值中位数为 {pair["median"]:g} 个输入。</text>
<text x="34" y="470" font-size="16" fill="#91431d">A 批未形成合格组。B 批的 {positions} 个同答位置中未见三份同错，无法估计共同错误检出率。</text>
</g></svg>""")
    return "\n".join(svg) + "\n"
