"""结果输出：表格（CSV/Excel）、方法学段落、单文件 HTML 报告、运行清单。"""

from __future__ import annotations

import base64
import json
import platform
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from .config import APP_NAME, APP_CN, VERSION
from .cache import PROV


# --------------------------------------------------------------------------- #
# 表格
# --------------------------------------------------------------------------- #
def write_tables(tables: Dict[str, pd.DataFrame], out_dir: str | Path, excel_name: str = "results.xlsx") -> Dict[str, Path]:
    out = Path(out_dir)
    csv_dir = out / "tables"
    csv_dir.mkdir(parents=True, exist_ok=True)
    paths: Dict[str, Path] = {}
    for name, df in tables.items():
        if df is None:
            continue
        p = csv_dir / f"{name}.csv"
        df.to_csv(p, index=False, encoding="utf-8-sig")
        paths[name] = p
    xlsx = out / excel_name
    with pd.ExcelWriter(xlsx, engine="openpyxl") as writer:
        for name, df in tables.items():
            if df is None or df.empty:
                continue
            sheet = name[:31]
            df.to_excel(writer, sheet_name=sheet, index=False)
            ws = writer.sheets[sheet]
            for i, col in enumerate(df.columns, start=1):
                width = max(len(str(col)) * 1.8, 10)
                # fillna 后再取长度：pandas ≥2.3 的 astype(str) 会保留 NaN，直接 map(len) 会 TypeError
                sample = int(df[col].head(50).fillna("").astype(str).map(len).max()) if len(df) else 10
                ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = min(max(width, sample * 1.1), 60)
    paths["_excel"] = xlsx
    return paths


def _sha256_map(out: Path) -> dict:
    """输出文件清单的 SHA256（用于核对两次运行是否逐字节一致）。"""
    import hashlib

    mp = {}
    for p in sorted(out.rglob("*")):
        if not p.is_file() or p.name == "run_manifest.json":
            continue
        try:
            h = hashlib.sha256()
            with p.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            mp[str(p.relative_to(out))] = h.hexdigest()[:16]
        except OSError:
            continue
    return mp


def write_manifest(ctx: dict, out_dir: str | Path) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "tool": f"{APP_NAME} ({APP_CN})",
        "version": VERSION,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "pandas": pd.__version__,
        },
        "params": ctx.get("params", {}),
        "disease_resolution": ctx.get("disease_resolution") or {},
        "data_sources": list(PROV.to_list()) + list(ctx.get("data_sources") or []),
        "counts": ctx.get("counts", {}),
        "review_compare": ctx.get("review_compare") or {},
        "evidence_summary": ctx.get("evidence_summary") or [],
        "evidence_records_summary": ctx.get("evidence_records_summary") or [],
        "evidence_records_issues": ctx.get("evidence_records_issues") or [],
        "command": ctx.get("command", ""),
        "outputs": sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()),
        "output_sha256": _sha256_map(out),
    }
    p = out / "run_manifest.json"
    p.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), "utf-8")
    return p


# --------------------------------------------------------------------------- #
# 方法学段落（可直接粘进论文，数字自动填）
# --------------------------------------------------------------------------- #
_HUB_METHOD_CN = {
    "mcc": "最大团中心性 MCC",
    "mnc": "最大邻域分量 MNC",
    "dmnc": "最大邻域分量密度 DMNC",
    "epc": "边渗流分量 EPC",
    "degree": "度 Degree",
    "betweenness": "介数中心性 Betweenness",
    "bottleneck": "瓶颈中心性 Bottleneck",
    "closeness": "接近中心性 Closeness",
    "eccentricity": "离心率 EcCentricity",
    "radiality": "辐射度 Radiality",
    "stress": "应力中心性 Stress",
    "clustering": "聚类系数 Clustering Coefficient",
    "consensus": "多指标排名投票 Consensus",
}


def _hub_method_cn(method) -> str:
    m = str(method or "mcc").lower()
    return _HUB_METHOD_CN.get(m, m)


def methods_zh(ctx: dict) -> str:
    c = ctx.get("counts", {})
    p = ctx.get("params", {})
    herbs = "、".join(ctx.get("herbs", []))
    disease = ctx.get("disease", "")
    _res = ctx.get("disease_resolution") or {}
    from .disease_names import full_display as _full_disp
    _disease_disp = _full_disp(_res.get("name_cn") or _res.get("query") or disease) or disease
    _res_line = ""
    if _res.get("resolved_id"):
        if _res.get("method") == "灵素疾病别名表":
            _res_line = (
                f"原始输入「{_res.get('query', '')}」经灵素疾病别名表匹配到别名「{_res.get('matched_alias', '')}」，"
                f"对应 Open Targets 条目 {_res['resolved_id']}（{_res.get('resolved_name', '')}）"
                + (f"；映射口径：{str(_res.get('note', '')).rstrip('。')}。" if _res.get("note") else "。")
            )
        elif _res.get("method") == "Open Targets 全文检索":
            _res_line = f"检索词「{_res.get('query', '')}」由 Open Targets 全文检索解析为 {_res['resolved_id']}。"
    lines = [
        f"## 资料与方法\n",
        f"### 1. 活性成分筛选",
        f"以「{herbs}」为研究对象，成分与靶点数据来自 {ctx.get('pack_source', '本工具数据包')}"
        f"（数据包：{ctx.get('pack_name', '-')}；检索/构建时间 {ctx.get('pack_retrieved_at') or ctx.get('retrieved_date', '-')}）。"
        + (f"数据来源文献：{str(ctx.get('pack_citation')).rstrip('.')}。" if ctx.get("pack_citation") else "")
        + (ctx.get("screen_text_zh") or
           (f"按口服生物利用度 OB ≥ {p.get('ob', 30):g}% 筛选活性成分（该数据源未提供类药性 DL 字段，未施加 DL 筛选），"
            f"共获得活性成分 {c.get('n_compounds', 0)} 个。"
            if ctx.get("dl_available") is False else
            f"按口服生物利用度 OB ≥ {p.get('ob', 30):g}%、类药性 DL ≥ {p.get('dl', 0.18):g} 为阈值筛选活性成分，"
            f"共获得活性成分 {c.get('n_compounds', 0)} 个。")),
        f"\n### 2. 成分靶点与疾病靶点",
        f"成分靶点经统一基因名（HGNC symbol）规范化后共 {c.get('n_compound_targets', 0)} 个，去重后 {c.get('n_target_genes', 0)} 个。"
        f"疾病「{_disease_disp}」相关靶点检索自 {ctx.get('disease_source', 'Open Targets Platform')}"
        f"（检索日期 {ctx.get('retrieved_date', '-')}），保留综合关联评分最高的 {c.get('n_disease_targets', 0)} 个靶点。"
        + (_res_line + " " if _res_line else "")
        + f"两者取交集，得到共同靶点 {c.get('n_shared', 0)} 个（韦恩图见图 1）。"
        + (f" {ctx.get('evidence_note')}" if ctx.get("evidence_note") else ""),
        f"\n### 3. 蛋白互作（PPI）网络与枢纽基因",
        f"将共同靶点导入 STRING 数据库（物种 Homo sapiens，最低互作置信度 {p.get('ppi_score', 400)/1000:.1f}），"
        f"构建 PPI 网络，得到节点 {c.get('n_ppi_nodes', 0)} 个、边 {c.get('n_ppi_edges', 0)} 条。"
        f"计算 CytoHubba 全套 12 项拓扑指标（Degree、Betweenness、Bottleneck、Closeness、Clustering、"
        f"EcCentricity、Radiality、Stress、MCC、MNC、DMNC、EPC），以 {_hub_method_cn(p.get('hub_method'))} "
        f"排序前 {p.get('hub_top_n', 10)} 位作为枢纽基因（图 4）"
        + (f"（{ctx.get('counts', {}).get('hub_tie_note')}）" if ctx.get('counts', {}).get('hub_tie_note') else "")
        + f"，"
        f"并以 MCODE 算法（Node Score Cutoff = 0.2、K-Core = 2）识别功能模块 {c.get('n_modules', 0)} 个。"
        + (f" {c.get('string_mismatch_note')}。" if c.get("string_mismatch_note") else ""),
        f"\n### 4. GO 与 KEGG 富集分析",
        f"采用超几何检验对共同靶点进行基因本体（GO）与京都基因与基因组百科全书（KEGG）通路富集，"
        f"背景集为该注释库全部已注释基因（N = {c.get('background_size', 0)}），"
        f"采用 Benjamini-Hochberg 法校正，以 q ≤ {p.get('fdr', 0.05):g} 为差异显著。"
        f"共获得显著 GO 条目 {c.get('n_go_sig', 0)} 个、显著 KEGG 通路 {c.get('n_kegg_sig', 0)} 个。"
        + (f"其中 {c.get('n_kegg_caution')} 条属于 KEGG「人类疾病」大类下的感染性疾病/肿瘤/物质依赖通路；"
           f"此类通路与人类信号通路共享大量基因（如 TNF、IL6、AKT1），富集显著并不提示相应治疗作用，"
           f"结果解读时应结合疾病背景讨论，避免直接推断抗感染或抗肿瘤效应（表中 pathway_subclass 列可逐条核对）。"
           if c.get("n_kegg_caution") else ""),
        (
            f"\n需要说明的是，上述 {c.get('n_compounds', 0)} 个成分中有 {c.get('n_review_flagged')} 个被标记为需人工复核"
            f"（初级代谢物、溶剂、加工产物或疑似跨药材错配，逐条见 tables/compound_review.csv）。"
            f"这些成分按原样保留在分析中以保证可追溯，但其活性成分身份应结合原始文献与 TCMSP 原表核对；"
            f"删除后核心结论是否稳定，见敏感性分析（np sensitivity 或 --drop-review 复跑）。"
            if c.get("n_review_flagged") else ""
        ),
        (f"\n{ctx.get('review_compare_note')}。" if ctx.get("review_compare_note") else ""),
        f"\n### 5. 成分-靶点-通路网络",
        f"选取富集最显著的前 {p.get('top_pathways', 20)} 条通路，与成分、靶点共同构建成分-靶点-通路（C-T-P）网络"
        f"（节点 {c.get('n_ctp_nodes', 0)} 个、边 {c.get('n_ctp_edges', 0)} 条），以度值评价节点重要性。",
        f"\n### 6. 统计学与可复现性",
        f"全部分析由开源工具 {APP_NAME} v{VERSION} 完成，运行参数、数据来源与抓取时间记录于 run_manifest.json，"
        f"随机布局种子固定为 42，图表可由同一命令逐位复现。",
    ]
    return "\n".join(lines)


def methods_en(ctx: dict) -> str:
    c = ctx.get("counts", {})
    p = ctx.get("params", {})
    return (
        f"## Materials and Methods\n\n"
        f"**Active compound screening.** Compounds of {', '.join(ctx.get('herbs', []))} were retrieved from "
        f"{ctx.get('pack_source', 'the built-in data pack')} "
        + (f"({ctx.get('pack_citation')}) " if ctx.get("pack_citation") else "")
        + (f"and filtered by OB >= {p.get('ob', 30):g}% (DL data were not available in this source, so no DL filter was applied), "
           f"yielding {c.get('n_compounds', 0)} active compounds.\n\n"
           if not ctx.get("dl_available", True) else
           f"and filtered by OB >= {p.get('ob', 30):g}% and DL >= {p.get('dl', 0.18):g}, "
           f"yielding {c.get('n_compounds', 0)} active compounds.\n\n")
        + f"**Target collection.** Compound targets were normalized to HGNC symbols "
        f"({c.get('n_target_genes', 0)} unique genes). Disease targets for {ctx.get('disease', '')} were obtained from "
        f"{ctx.get('disease_source', 'Open Targets Platform')} (retrieved {ctx.get('retrieved_date', '-')}); the top "
        f"{c.get('n_disease_targets', 0)} targets by overall association score were retained. Intersection yielded "
        f"{c.get('n_shared', 0)} shared targets. "
        + (f"{ctx.get('evidence_note_en')} " if ctx.get("evidence_note_en") else "")
        + f"\n\n**PPI network and hub genes.** Shared targets were mapped to STRING (Homo sapiens, minimum interaction score "
        f"{p.get('ppi_score', 400)/1000:.1f}), producing a network with {c.get('n_ppi_nodes', 0)} nodes and "
        f"{c.get('n_ppi_edges', 0)} edges. Degree, betweenness, closeness, MCC, MNC and EPC were computed; the top "
        f"{p.get('hub_top_n', 10)} genes ranked by {str(p.get('hub_method', 'MCC')).upper()} were defined as hub genes. "
        f"MCODE (node score cutoff 0.2, k-core 2) identified {c.get('n_modules', 0)} modules.\n\n"
        f"**Enrichment.** GO and KEGG over-representation analysis used the hypergeometric test with the full annotated "
        f"gene universe (N = {c.get('background_size', 0)}) and Benjamini-Hochberg correction (q <= "
        f"{p.get('fdr', 0.05):g}). {c.get('n_go_sig', 0)} GO terms and {c.get('n_kegg_sig', 0)} KEGG pathways were "
        f"significant.\n\n"
        f"**Reproducibility.** All analyses were performed with {APP_NAME} v{VERSION}; parameters, data provenance and "
        f"timestamps are recorded in run_manifest.json; layout seeds are fixed at 42.\n"
    )


# --------------------------------------------------------------------------- #
# HTML 报告
# --------------------------------------------------------------------------- #
_CSS = """
:root{--ink:#1b1f24;--sub:#5b6672;--line:#e3e8ee;--accent:#3C5488;--bg:#fbfcfd}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
  font:15px/1.75 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:980px;margin:0 auto;padding:40px 22px 80px}
h1{font-size:26px;margin:0 0 6px;letter-spacing:.5px}
h2{font-size:19px;margin:38px 0 12px;padding-left:10px;border-left:4px solid var(--accent)}
h3{font-size:16px;margin:22px 0 8px}
.sub{color:var(--sub);font-size:13px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:22px 0 8px}
.kpi{background:#fff;border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.kpi b{display:block;font-size:24px;color:var(--accent);line-height:1.2}
.kpi span{color:var(--sub);font-size:12px}
figure{margin:18px 0 26px;background:#fff;border:1px solid var(--line);border-radius:10px;padding:14px}
figure img{width:100%;display:block}
figcaption{color:var(--sub);font-size:12.5px;margin-top:8px;text-align:center}
table{width:100%;border-collapse:collapse;font-size:13px;background:#fff;margin:10px 0 20px}
th,td{border-bottom:1px solid var(--line);padding:7px 9px;text-align:left;vertical-align:top}
th{background:#f3f6fa;font-weight:600;position:sticky;top:0}
code{background:#f3f6fa;padding:1px 5px;border-radius:4px;font-size:12.5px}
details{background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin:10px 0}
summary{cursor:pointer;font-weight:600;font-size:14px}
.note{border-left:3px solid #E64B35;background:#fff7f5;padding:10px 14px;border-radius:6px;font-size:13.5px;margin:16px 0}
footer{margin-top:50px;color:var(--sub);font-size:12px;border-top:1px solid var(--line);padding-top:16px}
"""


def _img_tag(p: Path, caption: str) -> str:
    data = base64.b64encode(p.read_bytes()).decode("ascii")
    return (
        f"<figure><img src='data:image/png;base64,{data}' alt='{caption}'/>"
        f"<figcaption>{caption}</figcaption></figure>"
    )


def _table_html(df: pd.DataFrame, max_rows: int = 12, cols: Optional[List[str]] = None) -> str:
    if df is None or df.empty:
        return "<p class='sub'>（无结果）</p>"
    d = df.copy()
    if cols:
        keep = [c for c in cols if c in d.columns]
        d = d[keep]
    d = d.head(max_rows)
    head = "".join(f"<th>{c}</th>" for c in d.columns)
    body = []
    for _, r in d.iterrows():
        cells = []
        for c in d.columns:
            v = r[c]
            if isinstance(v, float):
                v = f"{v:.3g}"
            cells.append(f"<td>{v}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    more = ""
    if len(df) > max_rows:
        more = f"<p class='sub'>仅显示前 {max_rows} 条，完整结果见 Excel / tables 目录。</p>"
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>{more}"


def html_report(
    ctx: dict,
    out_dir: str | Path,
    figures: Dict[str, Path],
    tables: Dict[str, pd.DataFrame],
    methods_md: str,
) -> Path:
    out = Path(out_dir)
    c = ctx.get("counts", {})
    title = ctx.get("title", "中药网络药理学分析报告")
    from .report_standards import ai_compare_rows, html_table, roundtable_rows
    from .disease_names import full_display as _full_disp
    _dis_disp = _full_disp((ctx.get("disease_resolution") or {}).get("name_cn") or ctx.get("disease", "")) or "-"
    _herbs_en = "、".join(ctx.get("herbs", [])) or "the herbal formula"
    _en_summary = (
        f"This report presents a network pharmacology analysis of {_herbs_en} for {_dis_disp}. "
        f"Data sources and retrieval dates are recorded in run_manifest.json (pack: {ctx.get('pack_name', '-')}). "
        f"A total of {c.get('n_compounds', 0)} active compounds, {c.get('n_target_genes', 0)} compound targets, "
        f"{c.get('n_disease_targets', 0)} disease targets and {c.get('n_shared', 0)} shared targets were obtained. "
        f"The protein-protein interaction network contained {c.get('n_ppi_nodes', 0)} nodes and {c.get('n_ppi_edges', 0)} edges, "
        f"with {c.get('n_modules', 0)} MCODE modules, {c.get('n_go_sig', 0)} significant GO terms and "
        f"{c.get('n_kegg_sig', 0)} significant KEGG pathways (BH-adjusted q <= threshold). "
        "All results are computational predictions generated by deterministic, reproducible steps and require "
        "experimental validation; docking affinities are reported only when Vina was actually executed."
    )
    kpis = [
        ("活性成分", c.get("n_compounds", 0)),
        ("成分靶点", c.get("n_target_genes", 0)),
        ("疾病靶点", c.get("n_disease_targets", 0)),
        ("共同靶点", c.get("n_shared", 0)),
        ("PPI 节点", c.get("n_ppi_nodes", 0)),
        ("PPI 边", c.get("n_ppi_edges", 0)),
        ("MCODE 模块", c.get("n_modules", 0)),
        ("显著通路", c.get("n_kegg_sig", 0)),
    ]
    kpi_html = "".join(f"<div class='kpi'><b>{v}</b><span>{k}</span></div>" for k, v in kpis)

    parts = [
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>",
        f"<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>{title}</title><style>{_CSS}</style></head><body><div class='wrap'>",
        f"<h1>{title}</h1>",
        f"<p class='sub'>{APP_NAME}（{APP_CN}）v{VERSION} · 生成于 {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        f" · 数据包 {ctx.get('pack_name', '-')} · 疾病 {_dis_disp}</p>",
        "<div class='kpis'>" + kpi_html + "</div>",
        "<div class='note'>本报告由开源工具自动生成，所有统计量均可在 <code>run_manifest.json</code> 记录的参数与数据源下逐位复现。"
        "网络药理学的结论属于<b>计算预测</b>，需实验验证后方可作为机制证据。</div>",
    ]

    fig_titles = [
        ("venn", "图 1　成分靶点与疾病靶点交集"),
        ("ct_network", "图 2　成分-靶点网络"),
        ("ppi", "图 3　共同靶点 PPI 网络"),
        ("hub", "图 4　枢纽基因排序"),
        ("go", "图 5　GO 功能富集"),
        ("kegg", "图 6　KEGG 通路富集"),
        ("ctp", "图 7　成分-靶点-通路网络"),
        ("module", "图 8　MCODE 模块"),
    ]
    for key, cap in fig_titles:
        if key in figures and Path(figures[key]).exists():
            parts.append(_img_tag(Path(figures[key]), cap))
    extra_caps = {"reactome": "Reactome 通路富集", "wikipathways": "WikiPathways 通路富集",
                  "biocarta": "BioCarta 通路富集", "kegg_2021_human": "KEGG 通路富集"}
    shown = {k for k, _ in fig_titles}
    for key, path in figures.items():
        if key in shown or Path(path).suffix.lower() == ".pdf":
            continue
        if Path(path).exists():
            parts.append(_img_tag(Path(path), extra_caps.get(key, f"{key} 富集")))

    parts.append("<h2>核心结果表</h2>")
    parts.append("<h3>活性成分</h3>" + _table_html(tables.get("compounds"), 12))
    parts.append("<h3>共同靶点（按关联成分数排序）</h3>" + _table_html(tables.get("shared_targets"), 15))
    parts.append("<h3>枢纽基因</h3>" + _table_html(tables.get("hub_genes"), 10))
    parts.append("<h3>KEGG 通路（前 15）</h3>" + _table_html(tables.get("kegg"), 15))
    parts.append("<h3>MCODE 模块</h3>" + _table_html(tables.get("modules"), 10))
    parts.append("<h3>证据分级汇总（成分-靶点关系来源性质）</h3>" + _table_html(tables.get("evidence_summary"), 10))
    core_tbls = {"compounds", "compound_targets", "disease_targets", "shared_targets", "ppi_edges",
                 "ppi_nodes", "hub_genes", "modules", "ctp_nodes", "ctp_edges", "venn_counts",
                 "go_bp", "go_cc", "go_mf", "kegg"}
    for key, df in tables.items():
        if key in core_tbls or df is None or getattr(df, "empty", True):
            continue
        parts.append(f"<h3>{key}（前 15）</h3>" + _table_html(df, 15))

    parts.append("<h2>方法学（可直接引用）</h2>")
    parts.append(f"<details open><summary>中文方法段落</summary><pre style='white-space:pre-wrap;font-size:13px'>{methods_md}</pre></details>")

    parts.append("<h2>English Summary</h2>")
    parts.append(f"<pre style='white-space:pre-wrap;font-size:13px'>{_en_summary}</pre>")
    parts.append("<h2>圆桌评审（分角色自审）</h2>")
    parts.append(html_table(roundtable_rows("np"), ("角色", "本报告替用户看了什么", "仍需人工判断")))
    parts.append("<h2>与裸 AI 的对比</h2>")
    parts.append(html_table(ai_compare_rows("np"), ("方面", "只用裸 AI 的常见风险", "灵素的做法")))
    parts.append("<h2>数据来源</h2>")
    src = PROV.to_list()
    if src:
        rows = "".join(
            f"<tr><td>{s['source']}</td><td style='word-break:break-all'>{s['url']}</td>"
            f"<td>{s['retrieved_at']}</td></tr>"
            for s in src
        )
        parts.append(f"<table><thead><tr><th>来源</th><th>接口</th><th>抓取时间</th></tr></thead><tbody>{rows}</tbody></table>")
    parts.append(
        f"<footer>由 灵素 {APP_NAME}（schvinkk/kk-lingshu）v{VERSION} 生成 · 原创作者 Schvinkk · ZFluentK · 原创标识 LS-SCHVINKK · 非商业使用许可（禁止收费/转售/付费代写） · "
        f"<a href='https://github.com/schvinkk/kk-lingshu'>github.com/schvinkk/kk-lingshu</a></footer>"
    )
    parts.append("</div></body></html>")

    p = out / "report.html"
    p.write_text("\n".join(parts), "utf-8")
    try:
        extra_caps_local = extra_caps
        fig_list = [(key, cap, figures.get(key)) for key, cap in fig_titles if figures.get(key)]
        for key, path in figures.items():
            if key not in shown and Path(path).suffix.lower() != ".pdf" and Path(path).exists():
                fig_list.append((key, extra_caps_local.get(key, f"{key} 富集"), path))
        tbl_list = [
            ("活性成分", tables.get("compounds"), 20),
            ("共同靶点（按关联成分数排序）", tables.get("shared_targets"), 20),
            ("枢纽基因", tables.get("hub_genes"), 15),
            ("KEGG 通路（前 20）", tables.get("kegg"), 20),
            ("MCODE 模块", tables.get("modules"), 15),
            ("证据分级汇总", tables.get("evidence_summary"), 10),
        ]
        src_all = list(PROV.to_list()) + list(ctx.get("data_sources") or [])
        _write_docx_report(
            out, title=title,
            subtitle=f"{APP_NAME}（{APP_CN}）v{VERSION} · 数据包 {ctx.get('pack_name', '-')} · 疾病 {_dis_disp}",
            kpis=kpis, figures=fig_list, tables=tbl_list, methods_md=methods_md,
            sources=src_all,
            note="本报告由开源工具自动生成，所有统计量均可在 run_manifest.json 记录的参数与数据源下逐位复现。网络药理学结论属于计算预测，需实验验证后方可作为机制证据。",
            filename="网络药理学报告.docx",
            english_md=_en_summary, roundtable=roundtable_rows("np"), ai_compare=ai_compare_rows("np"),
        )
    except Exception:
        pass
    return p


def html_simple(
    title: str,
    subtitle: str,
    kpis: List[tuple],
    figures: Dict[str, Path],
    captions: Dict[str, str],
    tables: Dict[str, pd.DataFrame],
    methods_md: str,
    out_dir: str | Path,
    english_md: str = "",
    roundtable: Optional[List[tuple]] = None,
    ai_compare: Optional[List[tuple]] = None,
) -> Path:
    """通用单文件报告（处方分析等）。可选附 English Summary / 圆桌评审 / 与裸 AI 的对比。"""
    from .report_standards import html_table
    out = Path(out_dir)
    parts = [
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>{title}</title><style>{_CSS}</style></head><body><div class='wrap'>",
        f"<h1>{title}</h1><p class='sub'>{subtitle}</p>",
        "<div class='kpis'>"
        + "".join(f"<div class='kpi'><b>{v}</b><span>{k}</span></div>" for k, v in kpis)
        + "</div>",
        "<div class='note'>本报告由开源工具自动生成；关联规则与聚类结果属于<b>数据规律</b>，需结合中医理论判读，"
        "不可直接等同于临床疗效证据。</div>",
    ]
    for key, p in figures.items():
        if p and Path(p).exists():
            parts.append(_img_tag(Path(p), captions.get(key, key)))
    parts.append("<h2>核心结果表</h2>")
    for name, df in tables.items():
        parts.append(f"<h3>{name}</h3>" + _table_html(df, 15))
    parts.append("<h2>方法学</h2><details open><summary>方法段落</summary>")
    parts.append(f"<pre style='white-space:pre-wrap;font-size:13px'>{methods_md}</pre></details>")
    if english_md:
        parts.append("<h2>English Summary</h2>")
        parts.append(f"<pre style='white-space:pre-wrap;font-size:13px'>{english_md}</pre>")
    if roundtable:
        parts.append("<h2>圆桌评审（分角色自审）</h2>")
        parts.append(html_table(roundtable, ("角色", "本报告替用户看了什么", "仍需人工判断")))
    if ai_compare:
        parts.append("<h2>与裸 AI 的对比</h2>")
        parts.append(html_table(ai_compare, ("方面", "只用裸 AI 的常见风险", "灵素的做法")))
    parts.append(
        f"<footer>由 灵素 {APP_NAME}（schvinkk/kk-lingshu）v{VERSION} 生成 · 原创作者 Schvinkk · ZFluentK · 原创标识 LS-SCHVINKK · 非商业使用许可（禁止收费/转售/付费代写） · "
        f"<a href='https://github.com/schvinkk/kk-lingshu'>github.com/schvinkk/kk-lingshu</a></footer>"
    )
    parts.append("</div></body></html>")
    p = out / "report.html"
    p.write_text("\n".join(parts), "utf-8")
    try:
        _write_docx_report(
            out, title=title, subtitle=subtitle, kpis=kpis,
            figures=[(k, captions.get(k, k), figures[k]) for k in figures if figures.get(k)],
            tables=[(name, df, 20) for name, df in tables.items()],
            methods_md=methods_md,
            note="本报告由开源工具自动生成；关联规则与聚类结果属于数据规律，需结合中医理论判读，不可直接等同于临床疗效证据。",
            filename="处方分析报告.docx",
            english_md=english_md, roundtable=roundtable, ai_compare=ai_compare,
        )
    except Exception:
        pass
    return p


# --------------------------------------------------------------------------- #
# Word（.docx）报告导出：与 HTML 报告同源数据，方便导师/合作者直接修改、批注
# --------------------------------------------------------------------------- #
def _docx_cn(run, size=None, bold=None, east="宋体"):
    from docx.oxml.ns import qn
    from docx.shared import Pt

    run.font.name = "Times New Roman"
    rpr = run._element.get_or_add_rPr()
    rpr.rFonts.set(qn("w:eastAsia"), east)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold


def _docx_add_df(doc, df: pd.DataFrame, max_rows: int = 20, font_size: float = 8.0) -> None:
    from docx.shared import Pt

    if df is None or getattr(df, "empty", True):
        return
    d = df.head(max_rows)
    cols = [str(c) for c in d.columns]
    t = doc.add_table(rows=1, cols=len(cols))
    try:
        t.style = "Light Grid Accent 1"
    except Exception:
        pass
    for i, cname in enumerate(cols):
        t.rows[0].cells[i].text = cname
        for para in t.rows[0].cells[i].paragraphs:
            for r in para.runs:
                _docx_cn(r, size=font_size, bold=True)
    for _, row in d.iterrows():
        cells = t.add_row().cells
        for i, cname in enumerate(d.columns):
            v = row[cname]
            try:
                if pd.isna(v):
                    v = ""
            except Exception:
                pass
            if isinstance(v, float):
                v = f"{v:.4g}"
            cells[i].text = str(v)
            for para in cells[i].paragraphs:
                for r in para.runs:
                    _docx_cn(r, size=font_size)
    doc.add_paragraph()


def _docx_add_methods(doc, text: str) -> None:
    import re

    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        line = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
        if line.startswith("### "):
            doc.add_heading(line[4:].strip(), level=2)
        elif line.startswith("## "):
            doc.add_heading(line[3:].strip(), level=1)
        elif line.startswith("# "):
            doc.add_heading(line[2:].strip(), level=1)
        elif line.startswith("- "):
            para = doc.add_paragraph(style="List Bullet")
            r = para.add_run(line[2:].strip())
            _docx_cn(r, size=10.5)
        else:
            para = doc.add_paragraph()
            r = para.add_run(line)
            _docx_cn(r, size=10.5)


def _write_docx_report(
    out_dir,
    title: str,
    subtitle: str,
    kpis: List[tuple],
    figures: List[tuple],
    tables: List[tuple],
    methods_md: str,
    sources: Optional[List[dict]] = None,
    note: str = "",
    filename: str = "report.docx",
    english_md: str = "",
    roundtable: Optional[List[tuple]] = None,
    ai_compare: Optional[List[tuple]] = None,
):
    """把一次分析写成可直接编辑的 Word 报告（标题、KPI、图、表、方法学、标准三件套、数据来源）。"""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt

    out = Path(out_dir)
    doc = Document()
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Inches(0.85)

    h = doc.add_heading(level=0)
    r = h.add_run(title)
    _docx_cn(r, size=20, bold=True, east="黑体")

    if subtitle:
        para = doc.add_paragraph()
        r = para.add_run(subtitle)
        _docx_cn(r, size=9)
        r.font.color.rgb = None

    if kpis:
        per_row = 4
        n_rows = (len(kpis) + per_row - 1) // per_row
        t = doc.add_table(rows=n_rows, cols=per_row)
        try:
            t.style = "Light Grid Accent 1"
        except Exception:
            pass
        for i, (k, v) in enumerate(kpis):
            cell = t.rows[i // per_row].cells[i % per_row]
            cell.text = ""
            p1 = cell.paragraphs[0]
            p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
            rv = p1.add_run(str(v))
            _docx_cn(rv, size=13, bold=True)
            p2 = cell.add_paragraph()
            p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
            rk = p2.add_run(str(k))
            _docx_cn(rk, size=8)
        doc.add_paragraph()

    if note:
        para = doc.add_paragraph()
        r = para.add_run("说明：" + note)
        _docx_cn(r, size=9, bold=True)

    fig_shown = 0
    for key, cap, path in figures:
        if not path:
            continue
        pp = Path(path)
        if not pp.exists() or pp.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            continue
        doc.add_picture(str(pp), width=Inches(6.2))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        pc = doc.add_paragraph()
        pc.alignment = WD_ALIGN_PARAGRAPH.CENTER
        rc = pc.add_run(cap or key)
        _docx_cn(rc, size=9, bold=True)
        fig_shown += 1
    if fig_shown:
        doc.add_page_break()

    if tables:
        doc.add_heading("核心结果表", level=1)
        for name, df, max_rows in tables:
            if df is None or getattr(df, "empty", True):
                continue
            doc.add_heading(str(name), level=2)
            n = len(df)
            _docx_add_df(doc, df, max_rows=max_rows)
            if n > max_rows:
                para = doc.add_paragraph()
                r = para.add_run(f"（共 {n} 行，此处展示前 {max_rows} 行；完整数据见同目录 Excel 与 tables/ 目录）")
                _docx_cn(r, size=8, bold=True)

    if methods_md:
        doc.add_heading("方法学（可直接引用、按投稿格式修改）", level=1)
        _docx_add_methods(doc, methods_md)

    if english_md:
        doc.add_heading("English Summary", level=1)
        for para_txt in [t.strip() for t in str(english_md).split("\n\n") if t.strip()]:
            para = doc.add_paragraph()
            r = para.add_run(para_txt)
            _docx_cn(r, size=10)
    if roundtable:
        doc.add_heading("圆桌评审（分角色自审）", level=1)
        _docx_add_df(doc, pd.DataFrame(roundtable, columns=["角色", "本报告替用户看了什么", "仍需人工判断"]), max_rows=20, font_size=8)
    if ai_compare:
        doc.add_heading("与裸 AI 的对比", level=1)
        _docx_add_df(doc, pd.DataFrame(ai_compare, columns=["方面", "只用裸 AI 的常见风险", "灵素的做法"]), max_rows=20, font_size=8)
    if sources:
        doc.add_heading("数据来源与抓取时间", level=1)
        src_df = pd.DataFrame(sources)
        _docx_add_df(doc, src_df, max_rows=50, font_size=8)

    foot = doc.add_paragraph()
    r = foot.add_run(f"由 灵素 {APP_NAME}（schvinkk/kk-lingshu）v{VERSION} 生成 · 原创作者 Schvinkk · ZFluentK · 原创标识 LS-SCHVINKK · 非商业使用许可（禁止收费/转售/付费代写） · https://github.com/schvinkk/kk-lingshu")
    _docx_cn(r, size=8)

    p = out / filename
    doc.save(str(p))
    try:
        from .provenance import stamp_file
        stamp_file(p)
    except Exception:  # noqa: BLE001
        pass
    return p
