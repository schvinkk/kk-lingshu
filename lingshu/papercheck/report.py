"""反向核查报告输出：Markdown / HTML / CSV / 可选 Word。"""
from __future__ import annotations

import csv
import html
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List

from ..config import APP_NAME, VERSION
from .checks import LEVEL_CN, score_findings

GUIDE = [
    ("高", "确定性矛盾：同一篇论文内部可用算术/定义直接证伪（如 2E/V≠平均度、支持度>前项频率、分项之和≠合计）。必须回原始数据核对。"),
    ("中", "疑似问题：数列过于规律、统计量缺失、时间线冲突等，需要人工对照原始记录（SPSS/R 输出、原始问卷、田间记录）。"),
    ("低", "表述/规范问题：错别字、术语不统一等，不推翻数据但应修正。"),
]

DISCLAIMER = (
    "本报告只做“论文内部一致性”的确定性复核：每条问题都给出可复算的算式和原文证据，"
    "帮助作者在投稿/答辩前自查，不直接得出“造假”结论。最终结论请以原始数据、原始统计输出和导师/编辑部审核为准。"
)


def write_csv(findings: List[dict], path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["序号", "等级", "规则", "问题", "详情", "证据", "位置", "修改建议"])
        for i, f in enumerate(findings, 1):
            w.writerow([i, f["level"], f["rule"], f["title"], f["detail"], f["evidence"], f["location"], f["suggestion"]])


def render_md(res: Dict) -> str:
    lines = [f"# 论文反向核查报告 · {res['paper_name']}", "",
             f"- 工具：{APP_NAME} Lingshu v{VERSION} · `lingshu papercheck`",
             f"- 生成时间：{res['generated_at']}",
             f"- 原文：`{res['paper_path']}`（{res['chars']} 字 / {res['n_tables']} 张表 / 来源 {res['source']}）",
             f"- **综合评分：{res['score']} / 100（等级 {res['grade']}）**",
             f"- 结论：{res['verdict']}",
             f"- 问题计数：高 {res['counts']['高']} / 中 {res['counts']['中']} / 低 {res['counts']['低']}", "",
             "## 一、怎么读这份报告", ""]
    for lv, desc in GUIDE:
        lines.append(f"- **{lv}**：{desc}")
    lines += ["", f"> {DISCLAIMER}", "", "## 二、逐条问题清单", ""]
    if not res["findings"]:
        lines += ["未检出内部一致性问题（不代表数据一定真实，仍建议用原始统计输出人工复核）。", ""]
    for i, f in enumerate(res["findings"], 1):
        lines.append(f"### {i}. [{f['level']}] {f['rule']} · {f['title']}")
        lines.append("")
        lines.append(f"- **详情**：{f['detail']}")
        if f.get("evidence"):
            lines.append(f"- **证据**：{f['evidence']}")
        if f.get("location"):
            lines.append(f"- **位置**：{f['location']}")
        if f.get("suggestion"):
            lines.append(f"- **建议**：{f['suggestion']}")
        lines.append("")
    lines += ["## 三、圆桌评审（分角色自审）", "",
              "- **统计审稿人**：重点是能否用表内数字复算（平均度、t 值、增长率、有效率）；本次每条“高”级问题都附算式，审稿人可在 1 分钟内复核。",
              "- **科研诚信专员**：不直接定性造假，只指出“自相矛盾”，把最终判断交给原始记录；避免误伤真实数据（如只做舍入容差内的提示）。",
              "- **期刊编辑**：关注样本量口径、统计量完整性（F 值/自由度）、术语规范（中药名错字）——这些是送审前最常见的退稿/返修点。",
              "- **作者/导师视角**：每条问题给“位置 + 建议”，可直接照着改；不制造无法执行的泛泛质疑。",
              "- **局限**：只读文本与表格数值，不接触原始数据库/原始问卷；PDF 版若表格被拆散，表级规则可能漏检，建议同时提供 .docx。",
              "", "## 四、与裸 AI 的对比", "",
              "| 维度 | 直接问大模型 | 灵素 papercheck |",
              "|---|---|---|",
              "| 算术核对 | 容易“看漏”或心算错，且每次说法可能不同 | 确定性代码逐行复算，结果可复现 |",
              "| 证据定位 | 常给笼统评价、不给原文算式 | 每条附“算式 + 原文片段 + 位置” |",
              "| 规则覆盖 | 问什么答什么，容易漏项 | 14 类固定规则全篇扫描（阈值/样本量/统计/术语等） |",
              "| 误伤控制 | 可能编造结论或过度定性 | 只报内部矛盾，附舍入容差与“人工复核”提示 |",
              "", "> 说明：裸 AI 也能发现部分矛盾，但不可复现、无固定口径；本工具把“可复核”固化为 14 条确定性规则，适合答辩/投稿前自查。", ""]
    return "\n".join(lines)


def _badge(lv: str) -> str:
    color = {"高": "#c0392b", "中": "#d68910", "低": "#2471a3"}.get(lv, "#555")
    return f'<span style="display:inline-block;padding:2px 8px;border-radius:10px;color:#fff;background:{color};font-size:12px">{html.escape(lv)}</span>'


def render_html(res: Dict) -> str:
    rows = []
    for i, f in enumerate(res["findings"], 1):
        rows.append(f"""<div class="card">
<div class="card-h"><span class="idx">{i}</span>{_badge(f['level'])}<span class="rule">{html.escape(f['rule'])}</span></div>
<h3>{html.escape(f['title'])}</h3>
<p><b>详情：</b>{html.escape(f['detail'])}</p>
{f"<p><b>证据：</b><code>{html.escape(f['evidence'])}</code></p>" if f.get('evidence') else ""}
{f"<p><b>位置：</b>{html.escape(f['location'])}</p>" if f.get('location') else ""}
{f"<p><b>建议：</b>{html.escape(f['suggestion'])}</p>" if f.get('suggestion') else ""}
</div>""")
    guide = "".join(f"<li><b>{k}</b>：{html.escape(v)}</li>" for k, v in GUIDE)
    body = "\n".join(rows) or "<p>未检出内部一致性问题。</p>"
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>论文反向核查报告 · {html.escape(res['paper_name'])}</title>
<style>
body{{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;max-width:980px;margin:24px auto;padding:0 18px;color:#222;line-height:1.65;background:#f7f8fa}}
.hero{{background:linear-gradient(135deg,#123a5c,#1f6f8b);color:#fff;padding:22px 26px;border-radius:14px}}
.hero h1{{margin:0 0 6px;font-size:22px}} .hero .score{{font-size:34px;font-weight:800}}
.stats{{display:flex;gap:12px;margin:16px 0}} .stat{{flex:1;background:#fff;border-radius:10px;padding:12px;text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.06)}}
.card{{background:#fff;border-radius:10px;padding:14px 18px;margin:12px 0;box-shadow:0 1px 4px rgba(0,0,0,.06);border-left:4px solid #ccc}}
.card-h{{display:flex;align-items:center;gap:8px;font-size:13px;color:#666}} .idx{{font-weight:700;color:#123a5c}}
.rule{{margin-left:4px}} h3{{margin:8px 0 6px;font-size:16px}} code{{background:#f0f2f5;padding:2px 6px;border-radius:4px;font-size:13px;word-break:break-all}}
.note{{background:#fff8e1;border:1px solid #f2d17a;border-radius:8px;padding:10px 14px;font-size:14px}}
table{{width:100%;border-collapse:collapse;background:#fff}} th,td{{border:1px solid #e3e6ea;padding:8px;text-align:left;font-size:14px}} th{{background:#eef3f7}}
h2{{margin-top:26px}}
</style></head><body>
<div class="hero"><h1>论文反向核查报告 · {html.escape(res['paper_name'])}</h1>
<div>{APP_NAME} Lingshu v{VERSION} · `lingshu papercheck` · {res['generated_at']}</div>
<div class="score">综合评分 {res['score']} / 100（等级 {res['grade']}）</div>
<div>{html.escape(res['verdict'])}</div></div>
<div class="stats"><div class="stat"><b>高</b><br>{res['counts']['高']}</div><div class="stat"><b>中</b><br>{res['counts']['中']}</div><div class="stat"><b>低</b><br>{res['counts']['低']}</div><div class="stat"><b>字数/表格</b><br>{res['chars']} / {res['n_tables']}</div></div>
<h2>怎么读这份报告</h2><ul>{guide}</ul>
<p class="note">{html.escape(DISCLAIMER)}</p>
<h2>逐条问题清单</h2>{body}
<h2>圆桌评审（分角色自审）</h2>
<ul>
<li><b>统计审稿人</b>：每条“高”级问题都能在 1 分钟内用表内数字复算。</li>
<li><b>科研诚信专员</b>：只指出“自相矛盾”，不下“造假”定论，最终交给原始记录判断，避免误伤。</li>
<li><b>期刊编辑</b>：关注样本量口径、统计量完整性、术语规范等送审前常见硬伤。</li>
<li><b>作者/导师</b>：每条给出位置与修改建议，可直接照单修改。</li>
<li><b>局限</b>：只读文本与表格，不接触原始数据；PDF 表格若被拆散可能漏检，建议同时给 .docx。</li>
</ul>
<h2>与裸 AI 的对比</h2>
<table><tr><th>维度</th><th>直接问大模型</th><th>灵素 papercheck</th></tr>
<tr><td>算术核对</td><td>容易看漏/心算错，每次说法可能不同</td><td>确定性代码复算，可复现</td></tr>
<tr><td>证据定位</td><td>常给笼统评价</td><td>附“算式 + 原文片段 + 位置”</td></tr>
<tr><td>规则覆盖</td><td>问什么答什么，容易漏项</td><td>14 类固定规则全篇扫描</td></tr>
<tr><td>误伤控制</td><td>可能过度定性或编造</td><td>只报内部矛盾，附舍入容差与人工复核提示</td></tr>
</table></body></html>"""


def render_docx(res: Dict, path: Path) -> bool:
    try:
        from docx import Document  # type: ignore
    except Exception:
        return False
    d = Document()
    d.add_heading(f"论文反向核查报告 · {res['paper_name']}", level=0)
    d.add_paragraph(f"{APP_NAME} Lingshu v{VERSION} · lingshu papercheck · {res['generated_at']}")
    d.add_paragraph(f"综合评分：{res['score']} / 100（等级 {res['grade']}）")
    d.add_paragraph(f"结论：{res['verdict']}")
    d.add_paragraph(f"问题计数：高 {res['counts']['高']} / 中 {res['counts']['中']} / 低 {res['counts']['低']}")
    d.add_heading("怎么读这份报告", level=1)
    for k, v in GUIDE:
        d.add_paragraph(f"{k}：{v}", style="List Bullet")
    d.add_paragraph(DISCLAIMER)
    d.add_heading("逐条问题清单", level=1)
    if not res["findings"]:
        d.add_paragraph("未检出内部一致性问题。")
    for i, f in enumerate(res["findings"], 1):
        d.add_heading(f"{i}. [{f['level']}] {f['rule']} · {f['title']}", level=2)
        d.add_paragraph(f"详情：{f['detail']}")
        if f.get("evidence"):
            d.add_paragraph(f"证据：{f['evidence']}")
        if f.get("location"):
            d.add_paragraph(f"位置：{f['location']}")
        if f.get("suggestion"):
            d.add_paragraph(f"建议：{f['suggestion']}")
    d.add_heading("圆桌评审（分角色自审）", level=1)
    for t in ["统计审稿人：每条高级问题均附算式，可 1 分钟复算。",
              "科研诚信专员：只指出自相矛盾，不下造假定论，避免误伤真实数据。",
              "期刊编辑：样本量口径、统计量完整性、术语规范是送审前常见退修点。",
              "作者/导师：每条给位置与修改建议，可直接照单修改。",
              "局限：只读文本与表格，不接触原始数据；PDF 表格被拆散时可能漏检，建议同时给 .docx。"]:
        d.add_paragraph(t, style="List Bullet")
    d.add_heading("与裸 AI 的对比", level=1)
    tb = d.add_table(rows=1, cols=3)
    tb.style = "Light Grid Accent 1" if "Light Grid Accent 1" in [s.name for s in d.styles] else None
    for i, h in enumerate(["维度", "直接问大模型", "灵素 papercheck"]):
        tb.rows[0].cells[i].text = h
    for row in [("算术核对", "容易看漏/心算错，每次说法可能不同", "确定性代码复算，可复现"),
                ("证据定位", "常给笼统评价", "附算式 + 原文片段 + 位置"),
                ("规则覆盖", "问什么答什么，容易漏项", "14 类固定规则全篇扫描"),
                ("误伤控制", "可能过度定性或编造", "只报内部矛盾，附舍入容差与人工复核提示")]:
        cells = tb.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = v
    d.save(str(path))
    return True
