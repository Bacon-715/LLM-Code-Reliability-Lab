"""Build the GitHub overview and stand-alone public report from counters only."""

import json
from pathlib import Path

from .metrics import evaluate, percent


def overview(data):
    stats = evaluate(data)["F"]
    s = stats["main"]
    a = s["screens"]["split"]
    key = stats["comparison"]
    missed = s["vote_wrong"] - a["found"]
    good = s["distribution"][0]
    same_pct = percent(s["shared"], s["same"])
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 410" role="img" aria-labelledby="title desc">
<title id="title">V0.5　合格组三候选误判分解</title>
<desc id="desc">在 {s["positions"]} 个组内测试位置，三份同答 {s["same"]} 次，其中同错 {s["shared"]} 次。只查分歧会漏掉 {missed} 次多数票错误。</desc>
<style>text{{font-family:system-ui,"Microsoft YaHei",sans-serif;fill:#19364c;font-size:18px}}.title{{font-size:27px;font-weight:700}}.muted{{fill:#516878}}.k{{font-weight:700;font-size:23px}}.red{{fill:#ad3f2c}}.white{{fill:white}}.tiny{{font-size:16px}}</style>
<rect width="1000" height="410" rx="17" fill="#f2f6f6"/>
<text x="34" y="46" class="title">只查候选分歧，会漏掉多少多数票错误？</text>
<text x="966" y="44" text-anchor="end" class="muted">V0.5　/　功能口径</text>
<text x="34" y="81" class="muted">{s["groups"]} 组合格 · 每组 48 个隐藏输入 · 同一组在一个输入上的三份返回计一个位置</text>
<path d="M223 187 H250 V141 H285 M250 187 V244 H285 M507 141 H554 M507 244 H554" fill="none" stroke="#94aaa9" stroke-width="3"/>
<rect x="34" y="113" width="189" height="159" rx="10" fill="#193c53"/>
<text x="128" y="183" text-anchor="middle" class="white title">{s["positions"]}</text>
<text x="128" y="218" text-anchor="middle" class="white">全部合格位置</text>
<rect x="285" y="105" width="222" height="73" rx="10" fill="#d4ebe5"/>
<text x="396" y="149" text-anchor="middle" class="k">三份同答　{s["same"]}</text>
<rect x="285" y="207" width="222" height="73" rx="10" fill="#dce7f7"/>
<text x="396" y="251" text-anchor="middle" class="k">存在分歧　{s["split"]}</text>
<rect x="554" y="105" width="412" height="73" rx="10" fill="#fff"/>
<text x="574" y="134" class="k red">三份同错　{s["shared"]} / {s["same"]}　({same_pct})</text>
<text x="574" y="163" class="muted tiny">其余 {good} 个位置三份全对</text>
<rect x="554" y="207" width="412" height="73" rx="10" fill="#fff"/>
<text x="574" y="236" class="k">多数误判　{a["found"]} / {s["split"]}</text>
<text x="574" y="265" class="muted tiny">本批分歧集中在一组</text>
<path d="M34 305 H966" stroke="#cbdbdd"/>
<text x="34" y="342" class="k red">{s["vote_wrong"]} 次多数票误判中，分歧筛查漏掉 {missed} 次（{percent(missed, s["vote_wrong"])}）。</text>
<text x="34" y="378" class="muted tiny">同错集中在 {s["spread"][1]} 道题的 {s["spread"][3]} 个底例。仅 {key["pairs"]} 对提示条件同时合格，结论限于本轮开发试评。</text>
</svg>
"""


def html(data):
    stats = evaluate(data)
    payload = {
        p: {
            "views": stats[p],
            "arms": data[p]["arms"],
            "programs": data[p]["programs"],
            "paired": data[p]["paired"],
            "transitions": data[p]["transitions"],
        }
        for p in "FS"
    }
    payload["reuse"] = data["reuse"]
    tpl = Path(__file__).with_name("report.html.template").read_text("utf8")
    if tpl.count("@@STATS@@") != 1:
        raise ValueError("expected one public payload")
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return tpl.replace("@@STATS@@", raw.replace("<", r"\u003c"))
