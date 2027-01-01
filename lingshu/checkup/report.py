"""投稿前总检报告：MD / HTML / DOCX / XLSX / manifest。"""

from __future__ import annotations

from ..provenance import stamp_file

import html as _html
import json
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

TITLE = "投稿前总检报告"
ICON = {"PASS": "🟢", "WARN": "🟡", "FAIL": "🔴", "INFO": "⚪", "SKIP": "⚪"}

ROUNDTABLE = [
    ("方法学审稿人", "素材包是否有事实台账、写作工作包、图表副本；图表编号与清单是否齐全；数字能否回到台账。"),
    ("统计/数据审稿人", "若提供 np 结果与草稿，逐条核对数字、基因、通路、成分是否有出处，红线/待核是否清零。"),
    ("学术诚信专员", "参考文献是否逐条核验、DOI 是否写错、有无虚构文献；文内 `[n]` 与文献表是否一一对应；事实引文对照表是否填写。"),
    ("目标期刊编辑", "Word 稿是否可编辑、参考文献格式提示是否处理、材料登记是否留痕（大纲/例文/期刊要求）。"),
]


def english_summary(run: Dict[str, Any]) -> str:
    """由实际总检结果拼出的英文摘要（不重新计算，只陈述已有结论）。"""
    m, c = run["meta"], run["counts"]
    txt = (f"This pre-submission checkup report aggregates the verification status of the manuscript package "
           f"(version {m['version']}, {m['generated_at']}): overall verdict \"{run['verdict']}\" "
           f"(grade {run['grade']}), with PASS {c['PASS']}, WARN {c['WARN']}, FAIL {c['FAIL']}, "
           f"INFO {c['INFO']} and SKIP {c['SKIP']} items.")
    if run.get("numbers_audit"):
        na = run["numbers_audit"]
        txt += (f" Number traceability audit: grade {na['grade']}, traceable rate {na['rate']:.1%} "
                f"(traceable {na['n_green']}, to-verify {na['n_yellow']}, red-line {na['n_red']}, exempt {na['n_exempt']}).")
    if run.get("papercheck"):
        pc = run["papercheck"]
        txt += (f" Internal consistency check (papercheck): score {pc['score']}/100, grade {pc['grade']}, "
                f"high/medium/low findings = {pc['counts']['高']}/{pc['counts']['中']}/{pc['counts']['低']}.")
    txt += (" The report only aggregates existing conclusions without recomputing or modifying files; it does not "
            "replace the supervisor, reviewers or journal editors, and passing this check does not guarantee acceptance.")
    return txt


def _items_df(run: Dict[str, Any]) -> pd.DataFrame:
    rows = [{"序号": i, "分组": it["group_cn"], "检查项": it["title"], "判定": it["status_cn"],
             "状态码": it["status"], "说明": it["detail"], "证据文件": it["evidence"]}
            for i, it in enumerate(run["items"], start=1)]
    return pd.DataFrame(rows, columns=["序号", "分组", "检查项", "判定", "状态码", "说明", "证据文件"])


def _summary_df(run: Dict[str, Any]) -> pd.DataFrame:
    m, c = run["meta"], run["counts"]
    return pd.DataFrame([
        ("总检结论", run["verdict"]), ("等级", run["grade"]),
        ("通过 PASS", c["PASS"]), ("警告 WARN", c["WARN"]), ("不通过 FAIL", c["FAIL"]),
        ("提示 INFO", c["INFO"]), ("未做 SKIP", c["SKIP"]),
        ("素材包目录", m["manuscript"]), ("np 结果目录", m["np"] or "（未提供）"),
        ("草稿文件", m["paper"] or "（未提供）"),
        ("版本", m["version"]), ("生成时间", m["generated_at"]),
    ], columns=["项目", "值"])


def _rules_df() -> pd.DataFrame:
    return pd.DataFrame([
        ("PASS 通过", "该检查项满足要求，无需处理"),
        ("WARN 警告", "不阻断，但投稿/提交前应逐条确认或补齐"),
        ("FAIL 不通过", "硬性阻断项：必须处理后重新运行总检"),
        ("INFO 提示", "仅记录事实，供作者参考"),
        ("SKIP 未做", "本次未提供对应输入（例如未提供 --np 结果目录）"),
    ], columns=["判定", "含义"])


def render_md(run: Dict[str, Any]) -> str:
    m, c = run["meta"], run["counts"]
    L: List[str] = [f"# {TITLE}\n"]
    L.append(f"- 总检结论：**{run['verdict']}**（等级 {run['grade']}）")
    L.append(f"- 统计：通过 {c['PASS']}／警告 {c['WARN']}／不通过 {c['FAIL']}／提示 {c['INFO']}／未做 {c['SKIP']}")
    L.append(f"- 素材包目录：`{m['manuscript']}`；np 结果：`{m['np'] or '（未提供）'}`；草稿：`{m['paper'] or '（未提供）'}`")
    L.append(f"- 版本 {m['version']} · 生成于 {m['generated_at']}\n")

    need = [it for it in run["items"] if it["status"] in ("FAIL", "WARN")]
    L.append("## 一、必须处理 / 建议处理\n")
    if not need:
        L.append("本次总检没有不通过或警告项。\n")
    else:
        L.append("| 判定 | 分组 | 检查项 | 说明 |")
        L.append("| --- | --- | --- | --- |")
        for it in need:
            L.append(f"| {ICON[it['status']]} {it['status_cn']} | {it['group_cn']} | {it['title']} | {it['detail'].replace('|', '/')} |")
        L.append("")

    L.append("## 二、逐项终检清单\n")
    L.append("| # | 分组 | 检查项 | 判定 | 说明 |")
    L.append("| --- | --- | --- | --- | --- |")
    for i, it in enumerate(run["items"], start=1):
        L.append(f"| {i} | {it['group_cn']} | {it['title']} | {ICON[it['status']]} {it['status_cn']} | {it['detail'].replace('|', '/')} |")
    L.append("")

    if run.get("numbers_audit"):
        na = run["numbers_audit"]
        L.append("## 三、数字与表述溯源（np audit）\n")
        L.append(f"- 等级 {na['grade']}，可溯源率 {na['rate']:.1%}：可溯源 {na['n_green']}／待核 {na['n_yellow']}／红线 {na['n_red']}／豁免 {na['n_exempt']}")
        L.append(f"- 报告：`{na['report']}`；明细：`{na['detail']}`\n")

    if run.get("papercheck"):
        pc = run["papercheck"]
        L.append("## 三·二、论文内部一致性（papercheck）\n")
        L.append(f"- 评分 {pc['score']} / 100，等级 **{pc['grade']}**：高 {pc['counts']['高']} · 中 {pc['counts']['中']} · 低 {pc['counts']['低']}")
        L.append(f"- 报告：`{pc['files'].get('html') or pc['files'].get('md')}`；明细：`{pc['files'].get('csv')}`\n")

    L.append("## 四、English Summary\n")
    L.append(english_summary(run) + "\n")
    L.append("## 五、圆桌评审（分角色自审：本总检替你看什么）\n")
    L.append("| 角色 | 关注点 | 仍需人工判断的部分 |")
    L.append("| --- | --- | --- |")
    for role, focus in ROUNDTABLE:
        L.append(f"| {role} | {focus} | 学术价值、创新性、临床意义、目标期刊匹配度 |")
    L.append("")
    L.append("## 六、边界声明\n")
    L.append("- 总检只汇总「素材包清单 + 参考文献核验结果 + 可选数字溯源 + 可选论文反向核查」的已有结论，不重新计算、不修改文件、不替代导师或审稿人。")
    L.append("- 论文反向核查（提供 --paper 草稿时默认自动执行，可用 --no-papercheck 关闭）只做论文内部一致性复核，不接触原始数据、不直接定性造假；每条附算式与原文证据，最终以原始记录与导师/编辑部审核为准。")
    L.append("- 总检通过不代表论文一定被接收；不通过项必须逐条处理后重新运行 `lingshu checkup`。")
    L.append("- 未检索到的文献不等于不存在（中文文献请到 CNKI / 万方 / 维普核对）；查重率/AI 率请用学校或期刊指定平台结果为准。")
    L.append("")
    from ..report_standards import ai_compare_rows, md_table
    L.append("## 七、与裸 AI 的对比\n")
    L.append(md_table(ai_compare_rows("checkup"), ("方面", "只用裸 AI 的常见风险", "灵素的做法")) + "\n")
    return "\n".join(L)


def render_html(run: Dict[str, Any]) -> str:
    m, c = run["meta"], run["counts"]
    esc = _html.escape
    from ..report_standards import ai_compare_rows, html_table
    color = {"PASS": "#1b7f3b", "WARN": "#a86b00", "FAIL": "#c0392b", "INFO": "#555", "SKIP": "#555"}
    rows = []
    for i, it in enumerate(run["items"], start=1):
        rows.append(
            f"<tr><td>{i}</td><td>{esc(it['group_cn'])}</td><td>{esc(it['title'])}</td>"
            f"<td style='color:{color[it['status']]};font-weight:600'>{ICON[it['status']]} {esc(it['status_cn'])}</td>"
            f"<td>{esc(it['detail'])}</td></tr>")
    rt = "".join(f"<tr><td>{esc(r)}</td><td>{esc(f)}</td><td>学术价值、创新性、临床意义、目标期刊匹配度</td></tr>" for r, f in ROUNDTABLE)
    na_html = ""
    if run.get("numbers_audit"):
        na = run["numbers_audit"]
        na_html = (f"<h2>数字与表述溯源（np audit）</h2><p>等级 {esc(str(na['grade']))}，可溯源率 {na['rate']:.1%}："
                   f"可溯源 {na['n_green']}／待核 {na['n_yellow']}／红线 {na['n_red']}／豁免 {na['n_exempt']}；"
                   f"报告：<code>{esc(str(na['report']))}</code></p>")
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>{TITLE}</title>
<style>body{{font-family:-apple-system,'Microsoft YaHei',sans-serif;max-width:1000px;margin:30px auto;padding:0 18px;color:#222;line-height:1.6}}
h1{{border-bottom:3px solid #2c6e49;padding-bottom:8px}}table{{border-collapse:collapse;width:100%;margin:10px 0}}th,td{{border:1px solid #ddd;padding:6px 8px;text-align:left;vertical-align:top;font-size:14px}}th{{background:#f4f7f4}}
.verdict{{font-size:20px;font-weight:700;padding:12px 16px;border-radius:8px;background:#f4f7f4;border-left:6px solid #2c6e49}}
code{{background:#f4f4f4;padding:1px 4px;border-radius:3px;word-break:break-all}}</style></head><body>
<h1>{TITLE}</h1>
<p class="verdict">总检结论：{esc(run['verdict'])}（等级 {esc(run['grade'])}）</p>
<p>通过 {c['PASS']}／警告 {c['WARN']}／不通过 {c['FAIL']}／提示 {c['INFO']}／未做 {c['SKIP']} · 版本 {esc(m['version'])} · 生成于 {esc(m['generated_at'])}</p>
<p>素材包：<code>{esc(m['manuscript'])}</code>；np 结果：<code>{esc(str(m['np'] or '（未提供）'))}</code>；草稿：<code>{esc(str(m['paper'] or '（未提供）'))}</code></p>
<h2>逐项终检清单</h2><table><thead><tr><th>#</th><th>分组</th><th>检查项</th><th>判定</th><th>说明</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
{na_html}
<h2>English Summary</h2><p>{esc(english_summary(run))}</p>
<h2>圆桌评审（分角色自审：本总检替你看什么）</h2><table><thead><tr><th>角色</th><th>关注点</th><th>仍需人工判断</th></tr></thead><tbody>{rt}</tbody></table>
<h2>与裸 AI 的对比</h2>{html_table(ai_compare_rows("checkup"), ("方面", "只用裸 AI 的常见风险", "灵素的做法"))}
<h2>边界声明</h2><ul>
<li>总检只汇总「素材包清单 + 参考文献核验结果 + 可选数字溯源」的已有结论，不重新计算、不修改文件、不替代导师或审稿人。</li>
<li>总检通过不代表论文一定被接收；不通过项必须逐条处理后重新运行 <code>lingshu checkup</code>。</li>
<li>未检索到的文献不等于不存在（中文文献请到 CNKI / 万方 / 维普核对）；查重率/AI 率以学校或期刊指定平台结果为准。</li></ul>
</body></html>"""


def write_docx(run: Dict[str, Any], path: Path) -> None:
    from docx import Document
    doc = Document()
    doc.add_heading(TITLE, level=0)
    doc.add_paragraph(f"总检结论：{run['verdict']}（等级 {run['grade']}）")
    c = run["counts"]
    doc.add_paragraph(f"通过 {c['PASS']}／警告 {c['WARN']}／不通过 {c['FAIL']}／提示 {c['INFO']}／未做 {c['SKIP']}　"
                      f"版本 {run['meta']['version']} · 生成于 {run['meta']['generated_at']}")
    doc.add_heading("逐项终检清单", level=1)
    df = _items_df(run)
    t = doc.add_table(rows=1, cols=5)
    t.style = "Table Grid"
    for i, col in enumerate(["序号", "分组", "检查项", "判定", "说明"]):
        t.rows[0].cells[i].text = col
    for _, row in df.iterrows():
        cells = t.add_row().cells
        for i, col in enumerate(["序号", "分组", "检查项", "判定", "说明"]):
            cells[i].text = str(row[col])
    if run.get("numbers_audit"):
        na = run["numbers_audit"]
        doc.add_heading("数字与表述溯源（np audit）", level=1)
        doc.add_paragraph(f"等级 {na['grade']}，可溯源率 {na['rate']:.1%}：可溯源 {na['n_green']}／待核 {na['n_yellow']}／"
                          f"红线 {na['n_red']}／豁免 {na['n_exempt']}；报告：{na['report']}")
    doc.add_heading("English Summary", level=1)
    doc.add_paragraph(english_summary(run))
    doc.add_heading("圆桌评审（分角色自审）", level=1)
    rt = doc.add_table(rows=1, cols=3)
    rt.style = "Table Grid"
    for i, col in enumerate(["角色", "关注点", "仍需人工判断"]):
        rt.rows[0].cells[i].text = col
    for r, f in ROUNDTABLE:
        cells = rt.add_row().cells
        cells[0].text, cells[1].text, cells[2].text = r, f, "学术价值、创新性、临床意义、目标期刊匹配度"
    from ..report_standards import ai_compare_rows
    doc.add_heading("与裸 AI 的对比", level=1)
    at = doc.add_table(rows=1, cols=3)
    at.style = "Table Grid"
    for i, col in enumerate(["方面", "只用裸 AI 的常见风险", "灵素的做法"]):
        at.rows[0].cells[i].text = col
    for a, b, cc in ai_compare_rows("checkup"):
        cells = at.add_row().cells
        cells[0].text, cells[1].text, cells[2].text = a, b, cc
    doc.add_heading("边界声明", level=1)
    doc.add_paragraph("总检只汇总已有核验结论，不重新计算、不修改文件、不替代导师或审稿人；"
                      "未检索到的文献不等于不存在（中文文献请到 CNKI/万方/维普核对）；查重率/AI 率以学校或期刊指定平台为准。")
    doc.save(str(path))


def save_all(run: Dict[str, Any], out_dir: str | Path) -> Dict[str, str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files: Dict[str, str] = {}
    p = out / "终检报告.md"; p.write_text(render_md(run), encoding="utf-8"); stamp_file(p); files["md"] = str(p)
    p = out / "终检报告.html"; p.write_text(render_html(run), encoding="utf-8"); stamp_file(p); files["html"] = str(p)
    p = out / "终检报告.docx"
    try:
        write_docx(run, p); stamp_file(p); files["docx"] = str(p)
    except Exception:
        files["docx"] = ""
    p = out / "终检清单.xlsx"
    with pd.ExcelWriter(p, engine="openpyxl") as xw:
        _summary_df(run).to_excel(xw, sheet_name="总览", index=False)
        _items_df(run).to_excel(xw, sheet_name="检查项", index=False)
        _rules_df().to_excel(xw, sheet_name="判定口径", index=False)
    files["xlsx"] = str(p)
    p = out / "checkup_manifest.json"
    p.write_text(json.dumps({"module": "checkup", "version": run["meta"]["version"], "generated_at": run["meta"]["generated_at"],
                             "verdict": run["verdict"], "grade": run["grade"], "ok": run["ok"],
                             "counts": run["counts"], "meta": run["meta"],
                             "files": {k: Path(v).name for k, v in files.items() if v}},
                            ensure_ascii=False, indent=2), encoding="utf-8")
    files["manifest"] = str(p)
    return files
