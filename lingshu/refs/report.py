"""参考文献核验报告：HTML / MD / DOCX / XLSX / manifest。"""

from __future__ import annotations

from ..provenance import stamp_file

import datetime as _dt
import json
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from .verify import STATUS_CN

TITLE = "参考文献核验报告"


def _summary_df(run: Dict[str, Any]) -> pd.DataFrame:
    m, s = run["meta"], run["summary"]
    rows = [("参考文献文件", m["refs_path"]), ("格式", m["ref_format"]), ("条目数", s["n_refs"]),
            ("已核实 verified", s["counts"]["verified"]),
            ("疑似吻合 probable（需人工复核）", s["counts"]["probable"]),
            ("DOI 与标题不符 mismatch", s["counts"]["mismatch"]),
            ("DOI 查无此号 doi_not_found", s["counts"]["doi_not_found"]),
            ("未检索到 not_found", s["counts"]["not_found"]),
            ("缺标题 missing_title", s["counts"]["missing_title"]),
            ("网络失败 network_error", s["counts"]["network_error"]),
            ("离线未核验 not_checked_offline", s["counts"]["not_checked_offline"]),
            ("需要处理（mismatch+doi_not_found+not_found+缺标题）", s["needs_attention"]),
            ("结构问题条数", s["n_structural_issues"]),
            ("正文文件", m["text_path"] or "（未提供）"),
            ("模式", "离线（仅结构检查）" if m["offline"] else "联网 Crossref 核验"),
            ("生成时间", m["generated_at"]), ("版本", m["version"])]
    if run.get("citation_check"):
        c = run["citation_check"]
        rows.append(("文内引用核对", f"正文引用编号 {c['n_citation_marks']} 处；引用了但表中没有：{c['cited_not_listed'] or '无'}；表中有但正文未引：{c['listed_not_cited'] or '无'}"))
    return pd.DataFrame(rows, columns=["项目", "值"])


def _results_df(run: Dict[str, Any]) -> pd.DataFrame:
    rows = []
    for r in run["results"]:
        bm = r.get("best_match") or {}
        rows.append({"编号": r["index"], "状态": r["status_cn"], "status": r["status"], "标题（原条目）": r["title"],
                     "年份": r["year"], "期刊": r["journal"], "DOI（原条目）": r["doi"],
                     "标题相似度": r.get("title_similarity"), "年份一致": r.get("year_match"),
                     "Crossref DOI": bm.get("doi", ""), "Crossref 标题": bm.get("title", ""),
                     "Crossref 年份": bm.get("year", ""), "Crossref 期刊": bm.get("journal", ""),
                     "Crossref 作者": bm.get("authors", ""), "建议 DOI": r.get("suggested_doi", ""),
                     "问题": "；".join(r.get("issues") or []), "备注": r.get("note", ""),
                     "核验方式": r.get("checked_by", "")})
    return pd.DataFrame(rows) if rows else pd.DataFrame(columns=["编号", "状态", "标题（原条目）"])


def _issues_df(run: Dict[str, Any]) -> pd.DataFrame:
    iss = run["structural_issues"]
    return pd.DataFrame(iss, columns=["index", "code", "message"]) if iss else pd.DataFrame(columns=["index", "code", "message"])


def _md_table(df: pd.DataFrame) -> str:
    if df is None or len(df) == 0:
        return "（无）"
    cols = list(df.columns)
    out = ["| " + " | ".join(str(c) for c in cols) + " |", "|" + "|".join(["---"] * len(cols)) + "|"]
    for _, row in df.iterrows():
        cells = []
        for v in row.values:
            s = "" if v is None else ("—" if isinstance(v, float) and pd.isna(v) else str(v))
            cells.append(s.replace("|", "｜").replace("\n", " "))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def english_summary(run: Dict[str, Any]) -> str:
    s = run["summary"]
    c = s["counts"]
    txt = (
        f"This report verifies {s['n_refs']} references against Crossref records "
        f"({'offline structural check only' if run['meta'].get('offline') else 'online verification'}): "
        f"verified {c['verified']}, probable (manual check needed) {c['probable']}, DOI-title mismatch {c['mismatch']}, "
        f"DOI not found {c['doi_not_found']}, not found {c['not_found']}, missing title {c['missing_title']}, "
        f"network error {c['network_error']} and offline not checked {c['not_checked_offline']}; "
        f"{s['needs_attention']} items require author action and {s['n_structural_issues']} structural issues were detected. "
        "Decisions rely only on reproducible character similarity, year difference and DOI records; references are "
        "never invented or completed by the tool, and a not-found result does not prove non-existence."
    )
    cc = run.get("citation_check")
    if cc:
        txt += (f" In-text citations: {cc['n_citation_marks']} citation marks; cited-but-unlisted: "
                f"{cc['cited_not_listed'] or 'none'}; listed-but-uncited: {cc['listed_not_cited'] or 'none'}.")
    return txt


def render_md(run: Dict[str, Any]) -> str:
    lines = [f"# {TITLE}", "", f"> {run['declaration']}", "",
             f"> 版本 {run['meta']['version']} · 生成于 {run['meta']['generated_at']} · 模式：{'离线' if run['meta']['offline'] else 'Crossref 联网核验'}", "",
             "## 1. 总览", "", _md_table(_summary_df(run)), "",
             "## 2. 判定口径", ""]
    for k, v in run["verify_rules"].items():
        lines.append(f"- `{k}`：{v}")
    lines += ["", "## 3. 逐条核验", "", _md_table(_results_df(run)), "",
              "## 4. 结构问题（缺字段 / 重复 / 中文文献提示）", "", _md_table(_issues_df(run)), ""]
    if run.get("citation_check"):
        c = run["citation_check"]
        lines += ["## 5. 文内引用核对", "",
                  f"- 正文引用编号出现 {c['n_citation_marks']} 处，覆盖编号：{c['cited_numbers']}",
                  f"- 引用了但参考文献表中没有：{c['cited_not_listed'] or '无'}",
                  f"- 参考文献表中有但正文未引用：{c['listed_not_cited'] or '无'}", ""]
    lines += ["## 6. 适用范围与局限", ""] + [f"- {x}" for x in run["limitations"]] + ["",
              "## 7. 圆桌评审（分角色自审）", "",
              "- **期刊编辑**：每条参考文献都能给出 DOI/Crossref 记录与相似度，审稿意见里「文献查无此文」类问题在投稿前就能发现。",
              "- **方法学审稿人**：判定只看可复核的字符相似度、年份差与 DOI 记录，不把「搜不到」说成「不存在」，中文文献单独提示去 CNKI/万方核对。",
              "- **学术诚信**：不补写、不生成文献；疑似 DOI 写错只提示 Crossref 命中的 DOI 由作者核对，从流程上堵住「AI 编文献」。",
              "- **与裸 AI 的差异**：裸 AI 会热心地替你「补全」参考文献甚至编出不存在的 DOI；本模块只核对作者给出的条目，把 verified / probable / not_found / network_error 逐条列出，并把网络失败明确标成「未核验」。", "",
              "## 8. English Summary", "", english_summary(run), ""]
    return "\n".join(lines)


def render_html(run: Dict[str, Any]) -> str:
    import html as _h
    md = render_md(run)
    out: List[str] = []
    in_table = False
    for l in md.splitlines():
        if l.startswith("|"):
            cells = [c.strip() for c in l.strip("|").split("|")]
            if set("".join(cells)) <= set("-| "):
                continue
            if not in_table:
                out.append("<table class='t'><tr>" + "".join(f"<th>{_h.escape(c)}</th>" for c in cells) + "</tr>")
                in_table = True
            else:
                out.append("<tr>" + "".join(f"<td>{_h.escape(c)}</td>" for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</table>")
            in_table = False
        if l.startswith("### "):
            out.append(f"<h3>{_h.escape(l[4:])}</h3>")
        elif l.startswith("## "):
            out.append(f"<h2>{_h.escape(l[3:])}</h2>")
        elif l.startswith("# "):
            out.append(f"<h1>{_h.escape(l[2:])}</h1>")
        elif l.startswith("> "):
            out.append(f"<blockquote>{_h.escape(l[2:])}</blockquote>")
        elif l.startswith("- "):
            out.append(f"<p class='li'>• {_h.escape(l[2:])}</p>")
        elif l.strip():
            out.append(f"<p>{_h.escape(l)}</p>")
    if in_table:
        out.append("</table>")
    return ("<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><title>" + TITLE + "</title>"
            "<style>body{font-family:-apple-system,'Microsoft YaHei',sans-serif;max-width:1180px;margin:28px auto;padding:0 18px;color:#1f2937;line-height:1.6}"
            "h1{font-size:26px}h2{border-left:5px solid #0f766e;padding-left:10px;margin-top:28px}"
            "blockquote{background:#f0fdfa;border-left:4px solid #14b8a6;margin:6px 0;padding:8px 12px;color:#334155}"
            "table.t{border-collapse:collapse;width:100%;font-size:12.5px;margin:8px 0 16px}"
            "table.t td,table.t th{border:1px solid #cbd5e1;padding:5px 7px;text-align:left;vertical-align:top}"
            "table.t th{background:#f1f5f9}.li{margin:4px 0}</style></head><body>" + "\n".join(out) + "</body></html>")


def write_docx(run: Dict[str, Any], path: Path) -> None:
    from docx import Document
    doc = Document()
    doc.add_heading(TITLE, level=0)
    doc.add_paragraph(run["declaration"])
    doc.add_paragraph(f"版本 {run['meta']['version']} · 生成于 {run['meta']['generated_at']} · 模式：{'离线' if run['meta']['offline'] else 'Crossref 联网核验'}")

    def add_table(df: pd.DataFrame, max_rows: int = 200):
        if df is None or len(df) == 0:
            doc.add_paragraph("（无）")
            return
        d = df.head(max_rows)
        t = doc.add_table(rows=1, cols=len(d.columns))
        t.style = "Table Grid"
        for i, c in enumerate(d.columns):
            t.rows[0].cells[i].text = str(c)
        for _, row in d.iterrows():
            cells = t.add_row().cells
            for i, v in enumerate(row.values):
                cells[i].text = "" if v is None else ("" if isinstance(v, float) and pd.isna(v) else str(v))

    doc.add_heading("1. 总览", level=1); add_table(_summary_df(run))
    doc.add_heading("2. 判定口径", level=1)
    for k, v in run["verify_rules"].items():
        doc.add_paragraph(f"{k}：{v}", style="List Bullet")
    doc.add_heading("3. 逐条核验", level=1); add_table(_results_df(run))
    doc.add_heading("4. 结构问题", level=1); add_table(_issues_df(run))
    if run.get("citation_check"):
        c = run["citation_check"]
        doc.add_heading("5. 文内引用核对", level=1)
        doc.add_paragraph(f"正文引用编号 {c['n_citation_marks']} 处；引用了但表中没有：{c['cited_not_listed'] or '无'}；表中有但正文未引：{c['listed_not_cited'] or '无'}")
    doc.add_heading("6. 适用范围与局限", level=1)
    for x in run["limitations"]:
        doc.add_paragraph(x, style="List Bullet")
    doc.add_heading("7. 圆桌评审（分角色自审）", level=1)
    doc.add_paragraph("期刊编辑 / 方法学审稿人 / 学术诚信 / 与裸 AI 的差异：只核对作者给出的条目，不补写不编造，网络失败明确标「未核验」。")
    doc.add_heading("8. English Summary", level=1)
    doc.add_paragraph(english_summary(run))
    doc.save(str(path))


def save_all(run: Dict[str, Any], out_dir: str | Path) -> Dict[str, str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: Dict[str, str] = {}
    p = out / "refs报告.md"; p.write_text(render_md(run), encoding="utf-8"); stamp_file(p); paths["md"] = str(p)
    p = out / "refs报告.html"; p.write_text(render_html(run), encoding="utf-8"); stamp_file(p); paths["html"] = str(p)
    p = out / "refs报告.docx"; write_docx(run, p); stamp_file(p); paths["docx"] = str(p)
    p = out / "refs结果.xlsx"
    with pd.ExcelWriter(p, engine="openpyxl") as xw:
        _summary_df(run).to_excel(xw, sheet_name="总览", index=False)
        _results_df(run).to_excel(xw, sheet_name="逐条核验", index=False)
        _issues_df(run).to_excel(xw, sheet_name="结构问题", index=False)
        if run.get("citation_check"):
            c = run["citation_check"]
            pd.DataFrame([{"项目": "引用了但表中没有的编号", "值": ", ".join(map(str, c["cited_not_listed"])) or "无"},
                          {"项目": "表中有但正文未引用的编号", "值": ", ".join(map(str, c["listed_not_cited"])) or "无"},
                          {"项目": "正文引用标记数", "值": c["n_citation_marks"]}]).to_excel(xw, sheet_name="文内引用核对", index=False)
        pd.DataFrame([{"status": k, "说明": v, "次数": run["summary"]["counts"][k]} for k, v in run["verify_rules"].items()]).to_excel(
            xw, sheet_name="判定口径", index=False)
    paths["xlsx"] = str(p)
    p = out / "refs_manifest.json"
    p.write_text(json.dumps({"module": "refs", "version": run["meta"]["version"], "generated_at": run["meta"]["generated_at"],
                             "refs_path": run["meta"]["refs_path"], "n_refs": run["meta"]["n_refs"],
                             "summary": run["summary"], "citation_check": run.get("citation_check"),
                             "files": {k: Path(v).name for k, v in paths.items()}},
                            ensure_ascii=False, indent=2), encoding="utf-8")
    paths["manifest"] = str(p)
    return paths
