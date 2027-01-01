"""ethnic_medicine 报告：HTML / MD / DOCX / XLSX / manifest。"""

from __future__ import annotations

from ..provenance import stamp_file

import datetime as _dt
import json
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from . import vocab

TITLE = "民族医药数据审计与体系内分析报告"


def _fmt(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and pd.isna(v):
        return ""
    return str(v)


def _tbl(headers: List[str], rows: List[List[Any]]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(_fmt(x).replace("|", "｜").replace("\n", " ") for x in r) + " |")
    return "\n".join(out)


def _issue_df(run: Dict[str, Any]) -> pd.DataFrame:
    rows = run["contract"]["blocks"] + run["contract"]["warnings"]
    return pd.DataFrame(rows or [{"code": "", "message": "无阻断项", "scope": "", "ref": "", "severity": ""}],
                        columns=["code", "message", "scope", "ref", "severity"])


def _node_df(run: Dict[str, Any]) -> pd.DataFrame:
    ns = run["subgraph"]["nodes"]
    df = pd.DataFrame(ns) if ns else pd.DataFrame(columns=["id", "type", "name", "system"])
    for col in ("native_name", "translit", "tcm_name", "botanical_name", "mapping_status", "term_source"):
        if col in df.columns:
            df[col] = df[col].fillna("")
    return df


def _edge_df(run: Dict[str, Any]) -> pd.DataFrame:
    es = run["subgraph"]["edges"]
    return pd.DataFrame(es) if es else pd.DataFrame(columns=["source", "target", "relation", "source_ref", "source_unverified", "usable_for_downstream"])


def _anchor_df(run: Dict[str, Any]) -> pd.DataFrame:
    rows = run["anchor"]["rows"]
    cols = ["record_id", "ethnic_name", "translit", "tcm_name", "tcm_status", "botanical_name", "botanical_status",
            "taxon_id", "mapping_basis", "flora_basis", "flora_confidence", "note"]
    return pd.DataFrame(rows, columns=cols) if rows else pd.DataFrame(columns=cols)


def _mapping_df(run: Dict[str, Any]) -> pd.DataFrame:
    ms = run["cross_mapping"]["mappings"]
    rows = []
    for m in ms:
        rows.append({**{k: m.get(k) for k in ("source_system", "source_term", "target_system", "target_term",
                                                "mapping_type", "confidence", "mapping_basis", "source_ref")},
                     "differences": "；".join(m.get("differences", [])),
                     "usable_for_downstream": "是" if m.get("usable_for_downstream") else "否"})
    cols = ["source_system", "source_term", "target_system", "target_term", "mapping_type", "confidence",
            "mapping_basis", "source_ref", "differences", "usable_for_downstream"]
    return pd.DataFrame(rows, columns=cols) if rows else pd.DataFrame(columns=cols)


def _unmapped_df(run: Dict[str, Any]) -> pd.DataFrame:
    terms = run["cross_mapping"].get("unmapped_terms", [])
    return pd.DataFrame({"unmapped_term": terms}) if terms else pd.DataFrame(columns=["unmapped_term"])


def _summary_df(run: Dict[str, Any]) -> pd.DataFrame:
    m, c, sg = run["meta"], run["contract"], run["subgraph"]
    rows = [
        ("体系", f"{m['system']}（{m['system_cn']}）"),
        ("数据文件", m["source"]),
        ("记录数 / 药味数 / 映射数", f"{c['n_records']} / {c['n_herbs']} / {c['n_mappings']}"),
        ("门禁阻断项 / 警告项", f"{c['n_blocks']} / {c['n_warnings']}"),
        ("子图谱节点 / 边", f"{sg['n_nodes']} / {sg['n_edges']}"),
        ("子图谱版本", sg["subgraph_version"]),
        ("术语标准版本（数据自带）", "；".join(c["term_standard_versions"]) or "（未提供）"),
        ("三名锚定条目", run["anchor"]["check"]["n_rows"]),
        ("可用于下游的映射", f"{run['cross_mapping']['n_usable_for_downstream']} / {run['cross_mapping']['n_mappings']}"),
        ("未映射术语", "；".join(run["cross_mapping"]["unmapped_terms"]) or "无"),
        ("生成时间", m["generated_at"]),
        ("版本", m["version"]),
    ]
    return pd.DataFrame(rows, columns=["项目", "值"])


def _formula_text(run: Dict[str, Any]) -> List[str]:
    out = ["## 5. 体系内方剂分析", ""]
    if not run["formula_analyses"]:
        out.append("（该体系下没有可分析的方剂记录）")
        return out
    for fa in run["formula_analyses"]:
        out.append(f"### {fa['formula_name_native'] or fa['formula_name_translit']}（{fa['record_id']}）")
        out.append("")
        out.append(f"- 分析范围：{fa['analysis_scope']}" + (f"（{fa.get('scope_label')}）" if fa.get("scope_label") else ""))
        out.append(f"- 药味数：{fa['n_herbs']}　" + "、".join(h["ethnic_name"] for h in fa["herbs"]))
        chk = fa.get("in_system_syndrome_check", {})
        out.append(f"- 体系内治则检查：{chk.get('status', '')} —— {chk.get('note', '')}")
        if fa.get("blocked"):
            out.append(f"- **阻断**：`{fa['error_code']}` —— {fa['message']}")
        tc = fa.get("tcm_comparison")
        if tc:
            out.append(f"- 跨体系对比：{tc.get('scope_label', '')}")
            if tc.get("blocked"):
                out.append(f"  - 阻断：`{tc['error_code']}` —— {tc['message']}")
            else:
                out.append(f"  - 使用映射：{tc['mapping_used']['source_term']} → {tc['mapping_used']['target_term']}"
                           f"（{tc['mapping_used']['mapping_type']}，{tc['mapping_used']['confidence']}）")
                out.append(f"  - 参与对比的药味：{'、'.join(tc['tcm_herbs_used'])}；partial 未参与：{'、'.join(tc['herbs_partial_excluded']) or '无'}；"
                           f"unmapped 未参与：{'、'.join(tc['herbs_unmapped_excluded']) or '无'}")
                res = tc["clinic_formula_syndrome_match"]
                out.append(f"  - tcm_clinic 方证术语匹配：match_score = {res.get('match_score')}，"
                           f"未纳入功用库的药味：{'、'.join(res.get('unmapped_herbs') or []) or '无'}，"
                           f"未匹配治则维度：{'、'.join(res.get('unmatched_dimensions') or []) or '无'}；"
                           f"blocked = {res.get('blocked', False)}；详见 JSON / 附件")
        out.append("")
    return out


def _english_summary(run: Dict[str, Any]) -> str:
    """由实际运行结果拼出的英文摘要（只陈述结构与审计事实，不做疗效或诊断判断）。"""
    m = run["meta"]
    sg = run["subgraph"]
    ct = run["contract"]
    try:
        n_anchor = int(len(_anchor_df(run)))
    except Exception:  # noqa: BLE001
        n_anchor = 0
    try:
        n_map = int(len(_mapping_df(run)))
    except Exception:  # noqa: BLE001
        n_map = 0
    n_unmapped = len(run.get("cross_mapping", {}).get("unmapped_terms", []))
    return (
        f"This report documents a within-system analysis of the {m.get('system_cn', m.get('system', ''))} "
        f"({m.get('system', '')}) medical system using Lingshu v{m.get('version', '')}. "
        f"The system subgraph (version {sg.get('subgraph_version', '')}) contains {sg.get('n_nodes', 0)} nodes and "
        f"{sg.get('n_edges', 0)} edges; contract checks reported {ct.get('n_blocks', 0)} blocks and "
        f"{ct.get('n_warnings', 0)} warnings. Three-name anchoring (ethnic name - TCM name - botanical name) covers "
        f"{n_anchor} records; {n_map} cross-system mappings are listed and {n_unmapped} unmapped terms are kept separate "
        "and never merged. Terms are preserved in their original scripts and only mappings with explicit, citable "
        "evidence are usable downstream; unverified sources are flagged and excluded from downstream mapping. "
        "Cross-system comparisons are presented only on explicit request and are labelled as non-within-system analyses; "
        "no diagnosis, efficacy claim or automatic scoring is produced."
    )


def render_md(run: Dict[str, Any]) -> str:
    m = run["meta"]
    lines = [f"# {TITLE}", "",
             f"> {run['declaration']}",
             "> ", f"> 版本 {m['version']} · 生成于 {m['generated_at']} · 体系 {m['system']}（{m['system_cn']}）", ""]
    lines += ["## 1. 体系概览", "", _tbl(["项目", "值"], _summary_df(run).values.tolist()), ""]

    lines += ["## 2. 门禁自检（契约问题）", ""]
    issues = run["contract"]["blocks"] + run["contract"]["warnings"]
    if issues:
        lines.append(_tbl(["级别", "代码", "说明", "范围", "引用"], [[i["severity"], i["code"], i["message"], i["scope"], i["ref"]] for i in issues]))
    else:
        lines.append("无阻断项、无警告项。")
    lines.append("")

    sg = run["subgraph"]
    lines += [f"## 3. 体系内子图谱（{m['system']}）", "",
              f"子图谱版本 `{sg['subgraph_version']}`，节点 {sg['n_nodes']} 个、边 {sg['n_edges']} 条。", ""]
    lines.append(_tbl(["id", "type", "name", "system"], [[n["id"], n["type"], n["name"], n["system"]] for n in sg["nodes"]]) or "（无节点）")
    lines.append("")
    if sg["edges"]:
        lines.append(_tbl(["source", "relation", "target", "source_ref", "来源已核实", "可用于下游"],
                          [[e["source"], e["relation"], e["target"], e["source_ref"], "否" if e["source_unverified"] else "是",
                            "是" if e["usable_for_downstream"] else "否"] for e in sg["edges"]]))
        lines.append("")

    lines += ["## 4. 三名锚定（ethnic_name — tcm_name — botanical_name）", ""]
    adf = _anchor_df(run)
    lines.append(_tbl(["record_id", "民族药名（原生）", "translit", "中医名", "中医名状态", "植物学名", "植物名状态", "taxon_id", "依据"],
                      adf[["record_id", "ethnic_name", "translit", "tcm_name", "tcm_status", "botanical_name",
                           "botanical_status", "taxon_id", "mapping_basis"]].values.tolist()) if len(adf) else "（无药味记录）")
    lines.append("")

    lines += ["## 5. 跨体系映射", ""]
    mdf = _mapping_df(run)
    if len(mdf):
        lines.append(_tbl(["源体系", "源术语", "目标体系", "目标术语", "映射类型", "置信度", "依据", "差异维度", "可用于下游"],
                          mdf[["source_system", "source_term", "target_system", "target_term", "mapping_type",
                               "confidence", "mapping_basis", "differences", "usable_for_downstream"]].values.tolist()))
    else:
        lines.append("（无映射记录）")
    lines += ["", f"**未映射术语（单列，绝不合并）**：{'；'.join(run['cross_mapping']['unmapped_terms']) or '无'}", ""]

    ftxt = _formula_text(run)
    lines += ["## 6. 体系内方剂分析", ""] + ftxt[2:]

    lines += ["## 7. 适用范围与局限", ""] + [f"- {x}" for x in run["limitations"]] + [""]
    lines += ["## 8. 圆桌评审（分角色自审）", "",
              "- **民族医药文献专家**：字段保留原生书写并以典籍定位为证据；无定位的边标 source_unverified，不用于下游映射。",
              "- **中医术语专家**：不给默认映射，equivalent 必须有依据；跨体系对比只在显式请求时出现并标注「非体系内分析」。",
              "- **统计/方法学审稿人**：不做无数据支撑的自动打分；本模块只做结构、映射与一致性审计。",
              "- **数据合规审稿人**：不推断、不补全术语含义；guard 5 条硬边界扫描 AI 输出。",
              "- **与裸 AI 的差异**：裸 AI 容易把「隆证」直接说成「中医肝风/气滞」或编造典籍页码；本模块把每条映射的依据、置信度、能否用于下游写成可校验字段，缺依据就阻断。", "",
              "## 9. English Summary", "", _english_summary(run), ""]
    return "\n".join(lines)


def render_html(run: Dict[str, Any]) -> str:
    import html as _h
    md = render_md(run)

    def _line(l: str) -> str:
        if l.startswith("### "):
            return f"<h3>{_h.escape(l[4:])}</h3>"
        if l.startswith("## "):
            return f"<h2>{_h.escape(l[3:])}</h2>"
        if l.startswith("# "):
            return f"<h1>{_h.escape(l[2:])}</h1>"
        if l.startswith("> "):
            return f"<blockquote>{_h.escape(l[2:])}</blockquote>"
        if l.startswith("|"):
            return ""
        if l.startswith("- "):
            return f"<p class='li'>• {_h.escape(l[2:])}</p>"
        if not l.strip():
            return ""
        return f"<p>{_h.escape(l)}</p>"

    body_html = []
    in_table = False
    for l in md.splitlines():
        if l.startswith("|"):
            cells = [c.strip() for c in l.strip("|").split("|")]
            if set("".join(cells)) <= set("-| "):
                continue
            if not in_table:
                body_html.append("<table class='t'><tr>" + "".join(f"<th>{_h.escape(c)}</th>" for c in cells) + "</tr>")
                in_table = True
            else:
                body_html.append("<tr>" + "".join(f"<td>{_h.escape(c)}</td>" for c in cells) + "</tr>")
            continue
        if in_table:
            body_html.append("</table>")
            in_table = False
        body_html.append(_line(l))
    if in_table:
        body_html.append("</table>")
    return ("<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><title>" + TITLE + "</title>"
            "<style>body{font-family:-apple-system,'Microsoft YaHei',sans-serif;max-width:1080px;margin:28px auto;padding:0 18px;color:#1f2937;line-height:1.65}"
            "h1{font-size:26px}h2{border-left:5px solid #0f766e;padding-left:10px;margin-top:30px}h3{margin-top:20px}"
            "blockquote{background:#f0fdfa;border-left:4px solid #14b8a6;margin:6px 0;padding:8px 12px;color:#334155}"
            "table.t{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0 16px}table.t td,table.t th{border:1px solid #cbd5e1;padding:5px 7px;text-align:left;vertical-align:top}"
            "table.t th{background:#f1f5f9}.li{margin:4px 0}</style></head><body>" + "\n".join(body_html) + "</body></html>")


def write_docx(run: Dict[str, Any], path: Path) -> None:
    from docx import Document
    doc = Document()
    doc.add_heading(TITLE, level=0)
    doc.add_paragraph(run["declaration"])
    doc.add_paragraph(f"版本 {run['meta']['version']} · 生成于 {run['meta']['generated_at']} · 体系 {run['meta']['system']}（{run['meta']['system_cn']}）")

    def add_table(df: pd.DataFrame):
        if df is None or len(df) == 0:
            doc.add_paragraph("（无数据）")
            return
        t = doc.add_table(rows=1, cols=len(df.columns))
        t.style = "Table Grid"
        for i, c in enumerate(df.columns):
            t.rows[0].cells[i].text = str(c)
        for _, row in df.iterrows():
            cells = t.add_row().cells
            for i, v in enumerate(row.values):
                cells[i].text = _fmt(v)

    doc.add_heading("1. 体系概览", level=1); add_table(_summary_df(run))
    doc.add_heading("2. 门禁自检（契约问题）", level=1); add_table(_issue_df(run))
    sg = run["subgraph"]
    doc.add_heading(f"3. 体系内子图谱（{run['meta']['system']}）", level=1)
    doc.add_paragraph(f"子图谱版本 {sg['subgraph_version']}，节点 {sg['n_nodes']} 个、边 {sg['n_edges']} 条。")
    add_table(_node_df(run)); add_table(_edge_df(run))
    doc.add_heading("4. 三名锚定（ethnic_name — tcm_name — botanical_name）", level=1); add_table(_anchor_df(run))
    doc.add_heading("5. 跨体系映射", level=1); add_table(_mapping_df(run)); add_table(_unmapped_df(run))
    doc.add_heading("6. 体系内方剂分析", level=1)
    if not run["formula_analyses"]:
        doc.add_paragraph("（该体系下没有可分析的方剂记录）")
    for fa in run["formula_analyses"]:
        doc.add_heading(f"{fa['formula_name_native'] or fa['formula_name_translit']}（{fa['record_id']}）", level=2)
        doc.add_paragraph(f"分析范围：{fa['analysis_scope']} {fa.get('scope_label', '')}")
        doc.add_paragraph("药味：" + "、".join(h["ethnic_name"] for h in fa["herbs"]))
        chk = fa.get("in_system_syndrome_check", {})
        doc.add_paragraph(f"体系内治则检查：{chk.get('status', '')} —— {chk.get('note', '')}")
        if fa.get("blocked"):
            doc.add_paragraph(f"阻断：{fa['error_code']} —— {fa['message']}")
        tc = fa.get("tcm_comparison")
        if tc:
            doc.add_paragraph(f"跨体系对比（{tc.get('scope_label', '')}）")
            if tc.get("blocked"):
                doc.add_paragraph(f"阻断：{tc['error_code']} —— {tc['message']}")
            else:
                res = tc["clinic_formula_syndrome_match"]
                doc.add_paragraph(f"使用映射：{tc['mapping_used']['source_term']} → {tc['mapping_used']['target_term']}；"
                                  f"参与药味：{'、'.join(tc['tcm_herbs_used'])}；match_score={res.get('match_score')}；"
                                  f"未纳入功用库的药味：{'、'.join(res.get('unmapped_herbs') or []) or '无'}")
    doc.add_heading("7. 适用范围与局限", level=1)
    for x in run["limitations"]:
        doc.add_paragraph(x, style="List Bullet")
    doc.add_heading("8. 圆桌评审（分角色自审）", level=1)
    for x in ["民族医药文献专家：保留原生书写，典籍定位为证据；无定位边标 source_unverified，不用于下游映射。",
              "中医术语专家：无默认映射；equivalent 必须有依据；跨体系对比须显式请求并标注非体系内分析。",
              "方法学审稿人：不做无数据支撑的自动打分。",
              "合规审稿人：AI 边界 5 条硬规则扫描。"]:
        doc.add_paragraph(x, style="List Bullet")
    doc.add_heading("9. English Summary", level=1)
    doc.add_paragraph(_english_summary(run))
    doc.save(str(path))


def save_all(run: Dict[str, Any], out_dir: str | Path) -> Dict[str, str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: Dict[str, str] = {}
    p = out / "ethnic_medicine报告.md"; p.write_text(render_md(run), encoding="utf-8"); stamp_file(p); paths["md"] = str(p)
    p = out / "ethnic_medicine报告.html"; p.write_text(render_html(run), encoding="utf-8"); stamp_file(p); paths["html"] = str(p)
    p = out / "ethnic_medicine报告.docx"; write_docx(run, p); stamp_file(p); paths["docx"] = str(p)
    p = out / "ethnic_medicine结果.xlsx"
    sheets = {"体系概览": _summary_df(run), "问题": _issue_df(run), "子图谱_节点": _node_df(run), "子图谱_边": _edge_df(run),
              "三名锚定": _anchor_df(run), "跨体系映射": _mapping_df(run), "未映射项": _unmapped_df(run)}
    with pd.ExcelWriter(p, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name, index=False)
    paths["xlsx"] = str(p)
    p = out / "ethnic_medicine_manifest.json"
    manifest = {"module": "ethnic_medicine", "version": run["meta"]["version"], "generated_at": run["meta"]["generated_at"],
                "system": run["meta"]["system"], "subgraph_version": run["subgraph"]["subgraph_version"],
                "n_blocks": run["contract"]["n_blocks"], "n_warnings": run["contract"]["n_warnings"],
                "files": {k: Path(v).name for k, v in paths.items()},
                "notes": ["所有内置受控词表为教学整理，待核实；正式发表前须核对标准原文与版本号"]}
    p.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    paths["manifest"] = str(p)
    return paths
