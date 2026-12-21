"""Generate an aggregate-only offline report and a GitHub-compatible SVG."""

from html import escape

from .baseline import BATCHES, PROTOCOLS, batch, summarize, totals

METHODS = {"monotonic": "阈值单调性", "flip": "约束翻转配对", "either": "任一信号"}
FAMILY = {"g": "排考", "c": "集合覆盖", "p": "背包"}


def gain(x):
    return "不适用" if x is None else f"{x:+.2f}"


def pct(a, b):
    return f"{100 * a / b:.1f}%" if b else "不适用"


def table(columns, rows):
    header = "".join(f"<th>{escape(str(c))}</th>" for c in columns)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(str(q))}</td>" for q in r) + "</tr>"
        for r in rows
    )
    return f'<div class="scroll"><table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>'


def overview(data):
    s = summarize(batch(data, "V0.2", "F"))
    a, e = s["all"], s["eligible"]
    out = [
        """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 368" width="1080" height="368" role="img" aria-labelledby="heading summary">
<title id="heading">V0.3 可靠性基线 · V0.2 功能口径</title>
<desc id="summary">公测后失败按程序计数，候选组的投票结果另列。合格组只覆盖集合覆盖题。</desc>
<rect width="1080" height="368" rx="16" fill="#102D43"/>
<g font-family="Segoe UI, Microsoft YaHei, Noto Sans CJK SC, sans-serif">
<text x="36" y="46" font-size="21" fill="white" font-weight="bold">V0.3　生成代码可靠性基线</text>
<text x="1044" y="45" text-anchor="end" font-size="16" fill="#BAD7E6">V0.2 开发集　/　功能口径 F　/　54 份回复</text>
<path d="M36 67H1044 M546 89V328" stroke="#3C586E"/>
<text x="36" y="110" font-size="19" fill="#BDDCE7">通过公测后，仍有多少程序失败？</text>"""
    ]
    out.append(
        f'<text x="36" y="173" fill="#FFFFFF" font-size="48" font-weight="bold">{a["failures"]} / {a["passed"]}</text><text x="235" y="169" fill="#8DDACF" font-size="23">{pct(a["failures"], a["passed"])}</text>'
    )
    x = 36
    keys = ["full", "wrong_only", "incomplete_only", "mixed"]
    names = ["全部通过", "仅答错", "仅未返回", "两者都有"]
    colors = ["#46C2AD", "#F58770", "#F6C260", "#B9A1EB"]
    for i, k in enumerate(keys):
        width = 462 * a[k] / a["passed"]
        left = 36 + 118 * i
        out.append(
            f'<rect x="{x:.2f}" y="199" width="{width:.2f}" height="24" fill="{colors[i]}"/><circle cx="{left + 6}" cy="255" r="5" fill="{colors[i]}"/><text x="{left + 17}" y="261" font-size="15" fill="#F5FAFF">{names[i]} {a[k]}</text>'
        )
        x += width
    out.append(
        f'<text x="36" y="312" font-size="16" fill="#BDDCE7">{a["post_wrong"]} 次布尔误答　·　{a["post_timeout"]} 次超时　·　{a["post_exception"]} 次运行异常</text>'
    )
    out.append(
        '<text x="586" y="110" font-size="19" fill="#BDDCE7">多数票错误 / 有效投票位置</text>'
    )
    for y, label, v, c in [
        (152, "合格组", e, "#94E6D8"),
        (200, "全组诊断", a, "#FFC87C"),
    ]:
        out.append(
            f'<text x="586" y="{y}" fill="white" font-size="18">{label} · {v["groups"]} 组</text><text x="1040" y="{y}" text-anchor="end" fill="{c}" font-size="27" font-weight="bold">{v["vote_wrong"]} / {v["valid"]}</text>'
        )
    out.append(f"""<path d="M586 223H1044" stroke="#3C586E"/>
<text x="586" y="261" fill="#F5FAFF" font-size="17">全组有 {a["split_wrong"]} 次二比一误判和 {a["same_wrong"]} 次全体同错</text>
<text x="586" y="312" fill="#BDDCE7" font-size="16">合格组仅涉及两道集合覆盖题，不能外推。</text>
</g></svg>
""")
    return "".join(out)


def mobile(data):
    s = summarize(batch(data, "V0.2", "F"))
    a, e = s["all"], s["eligible"]
    return f"""<div class="phone">
<strong>V0.2 功能口径　·　54 份回复</strong>
<h2>{a["failures"]} / {a["passed"]} 份公测后仍失败</h2>
<p>仅答错 {a["wrong_only"]} 份，仅超时或异常 {a["incomplete_only"]} 份，两者都有 {a["mixed"]} 份。</p>
<div>合格组票错　{e["vote_wrong"]} / {e["valid"]}<br>全组诊断票错　{a["vote_wrong"]} / {a["valid"]}</div>
<p>合格组仅涉及两道集合覆盖题。</p></div>"""


def html(data):
    out = [
        """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>V0.3 · 生成代码可靠性基线</title><style>
*{box-sizing:border-box}body{background:#f1f5f7;color:#183247;font:16px/1.75 "Segoe UI","Microsoft YaHei",sans-serif;margin:0;font-variant-numeric:tabular-nums}
main{width:min(94%,1080px);margin:30px auto}header{display:flex;justify-content:space-between;flex-wrap:wrap;color:#096c64;font-weight:700;margin-bottom:18px}svg{width:100%;height:auto;display:block}
section,details{background:white;margin:18px 0;padding:20px 25px;border:1px solid #dce6ee;border-radius:14px}
h1{font-size:27px;margin:0 0 10px}h2{margin:0;font-size:20px}h3{font-size:16px}
p{margin:10px 0 0}.note,footer{font-size:14px;color:#496175}
.scroll{overflow:auto}table{width:100%;border-collapse:collapse;font-size:15px;margin-top:12px;white-space:nowrap}th,td{padding:8px 12px;border-bottom:1px solid #e2edf3;text-align:right}th:first-child,td:first-child{text-align:left}th{background:#eff5f7;color:#39586b}summary{cursor:pointer;color:#006961;font-weight:bold}tr:hover td{background:#edf9f5}
.phone{display:none}@media(max-width:700px){section,details{padding:14px}body{font-size:15px}header{font-size:13px}h1{font-size:21px}th,td{padding:6px}svg{display:none}.phone{display:block;background:#102d43;color:white;padding:18px;border-radius:12px}.phone strong{font-size:13px;color:#8ddacf}.phone h2{font-size:22px;margin-top:7px}.phone div{margin-top:10px;padding-top:10px;border-top:1px solid #436070;color:#8ddacf;font-weight:600}}
@media print{body{background:white}main{margin:0}section{break-inside:avoid}}
</style></head><body><main><header><span>LLM Code Reliability Lab</span><span>V0.3　/　公开汇总报告</span></header><div class="scroll">""",
        overview(data),
        mobile(data),
        """</div><section><h1>72 份回复，分两批核算</h1>
<p>每题由 Qwen2.5-Coder-7B-Instruct 与 Yi-Coder-9B-Chat 两款本地量化模型各生成三次。每个程序接受两条公开样例、48 条隐藏输入。S 只移除最外层完整代码围栏，F 另允许提取唯一完整代码块。两种口径复用原始回复。</p>""",
    ]
    rows = []
    for v in BATCHES:
        for p in PROTOCOLS:
            a = totals(batch(data, v, p))
            rows.append(
                [
                    v + " " + p,
                    a["n"],
                    a["passed"],
                    a["full"],
                    a["failures"],
                    a["wrong_programs"],
                    a["unresolved_programs"],
                ]
            )
    out.append(
        table(
            [
                "批次 / 口径",
                "回复",
                "公测全过",
                "50 条全过",
                "公测后失败",
                "其中有误答",
                "其中未正常返回",
            ],
            rows,
        )
    )
    out.append("""<p class="note">V0.1 的 F 是事后诊断，V0.2 采集前已确定双口径。最后两列可重叠。程序级失败与布尔错误次数采用不同单位。</p></section>
<section><h2>投票收益受任务构成影响</h2>""")
    s = summarize(batch(data, "V0.2", "F"))
    a = s["all"]
    rows = []
    for name, b in [
        ("合格组", s["eligible"]),
        ("全组诊断", a),
        *[(FAMILY[k], x) for k, x in s["families"].items()],
        ("去掉精确件数背包", s["drops"]["p4"]),
    ]:
        rows.append(
            [
                name,
                b["positions"],
                b["valid"],
                b["same_wrong"],
                b["split_wrong"],
                pct(b["vote_wrong"], b["valid"]),
                gain(b["gain"]),
            ]
        )
    out.append(
        table(
            [
                "V0.2 F",
                "计划位置",
                "有效投票",
                "全体同错",
                "二比一误判",
                "票错率",
                "收益（百分点）",
            ],
            rows,
        )
    )
    out.append(f"""<p>收益是等概率选一个候选的期望错误率减多数票错误率，仅比较三份都返回有效布尔值的位置。有效投票覆盖率为 {pct(a["valid"], a["positions"])}。全组诊断的收益为 {gain(a["gain"])} 个百分点，去掉精确件数背包后为 {gain(s["drops"]["p4"]["gain"])} 个百分点。</p>
<p class="note">合格组要求三份候选都通过公测。全组诊断包含合格组。重复阈值和同一组的投票不能当作独立样本。</p></section>
<section><h2>剔除当前底例后，其他输入能否提示误答？</h2>
<p>对每份通过公测的程序，每次留出一个底例的六档阈值。用其他七个底例检查放宽条件后是否从可行变为不可行。另有三对独立构造的诊断输入，检查预期翻转时输出是否不变。</p>""")
    z = batch(data, "V0.2", "F", "holdout")
    rows = [
        [
            METHODS[r["method"]],
            r["folds"],
            r["flagged"],
            r["hit"],
            r["observed_wrong"] - r["hit"],
            str(r["hit_positions"]) + " / " + str(r["wrong_positions"]),
        ]
        for r in z
    ]
    out.append(
        table(
            [
                "事后对照",
                "总轮次",
                "标记轮次",
                "标记且有误答",
                "漏掉误答轮次",
                "覆盖误答位置",
            ],
            rows,
        )
    )
    m = next(r for r in z if r["method"] == "either")
    out.append(f"""<p>联合规则标记 {m["flagged"]} 轮，覆盖 {m["observed_wrong"]} 个有误答轮次中的 {m["hit"]} 个。共 {m["incomplete"]} 轮含未正常返回的输入。未观察到误答的轮次仍可能发生执行失败。</p>
<p class="note">同一程序轮换八次，数据来自开发集。两类规则使用的测试预算不同。尚需在独立新规格上进行等预算比较。</p></section>""")
    for v in BATCHES:
        for p in PROTOCOLS:
            rows = []
            for g in batch(data, v, p):
                a = totals([g])
                rows.append(
                    [
                        g["group"],
                        g["passed"],
                        g["full"],
                        a["valid"],
                        a["same_wrong"],
                        a["split_wrong"],
                        gain(a["gain"]),
                    ]
                )
            out.append(
                f"<details><summary>{v} · {p}　逐组计数</summary>"
                + table(
                    [
                        "组号",
                        "公测通过",
                        "全部通过",
                        "有效投票",
                        "全体同错",
                        "二比一误判",
                        "收益（百分点）",
                    ],
                    rows,
                )
                + "</details>"
            )
    return (
        "".join(out)
        + """<footer>数据来自 V0.3_counts.json。此页仅包含汇总统计，不加载外部资源。独立人工双评仍待完成。</footer></main></body></html>
"""
    )
