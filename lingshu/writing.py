"""论文写作工作包：把真实结果、作者大纲与参考例文整理成可核查的写作底稿。

设计原则：
- 所有数字都来自真实输出（manifest / tables），逐条登记到 ``事实台账.csv``；
- 参考例文只抽取“结构信息”（标题层级、章节、篇幅、哈希），不复制原文；
- 作者提供的大纲/思路原文保留；
- 不生成任何虚构文献；内置方法学引用单独进入核验清单，用户文献必须另行核对原文。
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

import pandas as pd

from .config import VERSION

# --------------------------------------------------------------------------- #
# 读取与结构抽取
# --------------------------------------------------------------------------- #
_HEADING_RE = re.compile(
    r"^(?:#{1,6}\s+\S|"
    r"(?:摘要|关键词|abstract|keywords?|引言|前言|背景|目的|"
    r"资料与方法|材料与方法|对象与方法|方法|methods?|"
    r"结果|results?|讨论|discussion|结论|conclusions?|"
    r"局限性?|不足|参考文献|references|致谢|acknowledg(?:e)?ments?)\b.*)$",
    re.IGNORECASE,
)
_NUM_HEADING_RE = re.compile(r"^\s*(?:[一二三四五六七八九十]+[、.．]|\d+(?:\.\d+){0,2}[、.．)）]?\s*)\S.{0,60}$")


def _sha256_12(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _read_docx_paragraphs(path: Path) -> List[str]:
    try:
        from docx import Document
    except Exception:
        return []
    try:
        doc = Document(str(path))
    except Exception:
        return []
    out: List[str] = []
    for p in doc.paragraphs:
        txt = (p.text or "").strip()
        if txt:
            style = ""
            try:
                style = (p.style.name or "") if p.style is not None else ""
            except Exception:
                style = ""
            if style.lower().startswith(("heading", "title", "标题")):
                out.append("## " + txt)
            else:
                out.append(txt)
    return out


def _read_pdf_paragraphs(path: Path) -> List[str]:
    try:
        from pypdf import PdfReader  # type: ignore
    except Exception:
        try:
            from PyPDF2 import PdfReader  # type: ignore
        except Exception:
            return []
    try:
        reader = PdfReader(str(path))
        texts: List[str] = []
        for page in reader.pages[:40]:
            t = page.extract_text() or ""
            texts.extend(line.strip() for line in t.splitlines() if line.strip())
        return texts
    except Exception:
        return []


def read_material_text(path: str | Path, max_chars: int | None = None) -> Dict:
    """读取大纲/例文文本；失败时返回可解释的 note，不抛异常。"""
    p = Path(path)
    suffix = p.suffix.lower()
    paras: List[str] = []
    note = ""
    if suffix == ".docx":
        paras = _read_docx_paragraphs(p)
        if not paras:
            note = "未能读取 .docx 段落（可能缺 python-docx 或文件为空）"
    elif suffix == ".doc":
        note = "旧版 .doc 暂不自动解析；请另存为 .docx / .pdf / .txt 后重跑，或由能读取 .doc 的 AI 阅读原文并登记结构"
    elif suffix == ".pdf":
        paras = _read_pdf_paragraphs(p)
        if not paras:
            note = "未能解析 PDF 文本（缺 pypdf 或扫描版 PDF）；已登记文件元信息，请人工或由可读 PDF 的 AI 阅读原文"
    else:
        try:
            raw = p.read_text("utf-8")
        except UnicodeDecodeError:
            try:
                raw = p.read_text("gbk")
            except Exception:
                raw = p.read_text("utf-8", errors="replace")
                note = "按 UTF-8 读取时存在无法识别字符，已尽量保留可读文本"
        paras = [line.strip() for line in raw.splitlines() if line.strip()]
    text = "\n".join(paras)
    if max_chars is not None and len(text) > max_chars:
        text = text[:max_chars]
        note = (note + "；" if note else "") + f"内容较长，工作包仅展示前 {max_chars} 字，完整文件见登记路径"
    return {"paragraphs": paras, "text": text, "note": note}


def _extract_headings(paragraphs: Sequence[str], limit: int = 16) -> List[str]:
    headings: List[str] = []
    for raw in paragraphs:
        line = raw.strip()
        if not line:
            continue
        is_md = line.startswith("#")
        clean = line.lstrip("#").strip()
        if is_md or _HEADING_RE.match(line) or _NUM_HEADING_RE.match(line):
            if len(clean) <= 60 and clean not in headings:
                headings.append(clean)
        if len(headings) >= limit:
            break
    return headings


def scan_material(path: str | Path, role: str) -> Dict:
    p = Path(path)
    info = read_material_text(p)
    paras = info["paragraphs"]
    headings = _extract_headings(paras)
    title = headings[0] if headings else (paras[0][:60] if paras else p.stem)
    note = info["note"]
    if not note and (p.suffix.lower() == ".pdf" or not paras):
        note = "已登记元信息；请确认 AI 能读取原文后再作为结构参考"
    return {
        "file": str(p),
        "file_name": p.name,
        "role": role,
        "format": p.suffix.lower().lstrip(".") or "unknown",
        "chars": sum(len(x) for x in paras),
        "n_paragraphs": len(paras),
        "headings": " / ".join(headings) if headings else "（未识别到明确章节标题）",
        "title_guess": title,
        "sha256_12": _sha256_12(p) if p.exists() else "",
        "note": note or "已读取结构信息（不复制原文）",
    }


# --------------------------------------------------------------------------- #
# 事实台账
# --------------------------------------------------------------------------- #
def _read_json(path: Path) -> Dict:
    try:
        import json

        return json.loads(path.read_text("utf-8"))
    except Exception:
        return {}


def _read_csv(path: Path) -> Optional[pd.DataFrame]:
    try:
        if path.exists():
            return pd.read_csv(path)
    except Exception:
        return None
    return None


def _fmt_value(v) -> str:
    if isinstance(v, (list, tuple, set)):
        return "、".join(str(x) for x in v)
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, float):
        if v != v:
            return "—"
        return f"{v:g}"
    return str(v)


def collect_facts(
    np_dir: Optional[Path] = None,
    rx_dir: Optional[Path] = None,
    dock_dir: Optional[Path] = None,
) -> List[Dict[str, str]]:
    """从真实运行输出抽取可核查的事实行，每条都带来源文件与定位。"""
    rows: List[Dict[str, str]] = []

    def add(module: str, metric: str, value, unit: str, source: str, locator: str, note: str = "") -> None:
        if value is None:
            return
        if isinstance(value, float) and value != value:
            return
        if isinstance(value, str) and value.strip() == "":
            return
        rows.append({
            "模块": module,
            "指标": metric,
            "数值": _fmt_value(value),
            "单位/说明": unit,
            "来源文件": source,
            "来源字段/定位": locator,
            "备注": note,
        })

    # ---------------- 网络药理学 ----------------
    if np_dir is not None:
        np_dir = Path(np_dir)
        man_path = np_dir / "run_manifest.json"
        man = _read_json(man_path)
        src = f"{np_dir.name or 'np'}/run_manifest.json"
        if man:
            add("全局", "工具版本", str(man.get("version", VERSION)), "灵素版本", src, "version")
            add("全局", "输出生成时间", str(man.get("generated_at", "")), "ISO 时间", src, "generated_at")
            counts = man.get("counts", {}) or {}
            labels = [
                ("n_compounds", "活性成分数", "个"),
                ("n_target_genes", "成分-靶点基因数", "个"),
                ("n_disease_targets", "疾病相关靶点数", "个"),
                ("n_shared", "共同靶点数", "个"),
                ("n_ppi_nodes", "PPI 网络节点数", "个"),
                ("n_ppi_edges", "PPI 网络边数", "条"),
                ("n_modules", "MCODE 核心模块数", "个"),
                ("n_go_sig", "显著 GO 条目数", "个"),
                ("n_kegg_sig", "显著 KEGG 通路数", "条"),
                ("n_reactome_sig", "显著 Reactome 通路数", "条"),
                ("n_ctp_nodes", "成分-靶点-通路网络节点数", "个"),
                ("n_ctp_edges", "成分-靶点-通路网络边数", "条"),
                ("background_size", "富集分析背景基因数", "个"),
            ]
            for key, label, unit in labels:
                if key in counts:
                    add("网络药理学", label, counts.get(key), unit, src, f"counts.{key}")
            params = man.get("params", {}) or {}
            # 若数据源不提供 DL 字段（SymMap 自动建包等），methods_zh.md 会写明「未施加 DL」；
            # 此时事实台账不得列出“DL 筛选阈值 0.18”这种容易被误写成已做 DL 筛选的条目。
            methods_path = np_dir / "methods_zh.md"
            dl_unscreened = False
            try:
                if methods_path.exists() and "未施加 DL" in methods_path.read_text("utf-8"):
                    dl_unscreened = True
            except OSError:
                dl_unscreened = False
            param_labels = [
                ("ob", "OB 筛选阈值", "%"),
                ("dl", "DL 筛选阈值", "无量纲"),
                ("ppi_score", "PPI 最低互作置信度", "STRING 打分"),
                ("fdr", "FDR（q 值）阈值", "无量纲"),
                ("hub_method", "枢纽基因排序方法", ""),
                ("hub_top_n", "枢纽基因数", "个"),
                ("disease_max_targets", "疾病靶点保留上限", "个"),
                ("top_pathways", "通路网络保留通路数", "条"),
            ]
            for key, label, unit in param_labels:
                if key in params and not (key == "dl" and dl_unscreened):
                    add("网络药理学", label, params.get(key), unit, src, f"params.{key}")
            if dl_unscreened:
                add(
                    "网络药理学", "DL 筛选口径",
                    f"未施加 DL 筛选（数据源不提供 DL 字段；仅按 OB ≥ {params.get('ob', '—')}% 筛选）",
                    "—", f"{np_dir.name or 'np'}/methods_zh.md", "资料与方法（筛选口径）",
                    "论文正文必须如实写明未施加 DL 筛选，不得写成做过 DL≥{} 筛选".format(params.get("dl", 0.18)),
                )
            for i, ds in enumerate(man.get("data_sources") or []):
                if isinstance(ds, dict):
                    name = ds.get("source") or ds.get("name") or ""
                    if name:
                        date = str(ds.get("retrieved_at", ""))[:10]
                        add(
                            "数据来源", "数据源", f"{name}" + (f"（检索日期 {date}）" if date else ""),
                            "—", src, f"data_sources[{i}]", str(ds.get("note", ""))[:160],
                        )
            ev = man.get("evidence_summary") or []
            if ev:
                add("证据分级", "证据分级汇总", f"{len(ev)} 条证据分级记录", "条", src,
                    "evidence_summary", "证据分级不等于实验验证，写作时按 L1–L4 口径表述")

        hub = _read_csv(np_dir / "tables" / "hub_genes.csv")
        if hub is not None and not hub.empty and "node" in hub.columns:
            h = hub.sort_values("rank") if "rank" in hub.columns else hub
            add("网络药理学", "枢纽基因前列", h["node"].head(5).tolist(), "按排序前 5",
                f"{np_dir.name or 'np'}/tables/hub_genes.csv", "node（前 5）")
        kegg = _read_csv(np_dir / "tables" / "kegg.csv")
        if kegg is not None and not kegg.empty and "description" in kegg.columns:
            k = kegg.copy()
            if "significant" in k.columns:
                ks = k[k["significant"].astype(str).str.lower() == "true"]
                if not ks.empty:
                    k = ks
            if "p_adjust" in k.columns:
                k = k.sort_values("p_adjust")
            add("网络药理学", "显著 KEGG 通路前列", k["description"].head(3).tolist(), "按显著性前 3",
                f"{np_dir.name or 'np'}/tables/kegg.csv", "description（前 3）")

    # ---------------- 处方分析 ----------------
    if rx_dir is not None:
        rx_dir = Path(rx_dir)
        man_path = rx_dir / "run_manifest.json"
        man = _read_json(man_path)
        src = f"{rx_dir.name or 'rx'}/run_manifest.json"
        if man:
            counts = man.get("counts", {}) or {}
            labels = [
                ("n_formulas", "方剂数", "首"),
                ("n_herbs", "药物数", "味"),
                ("n_records", "药味-方剂记录数", "条"),
                ("n_rules", "关联规则数", "条"),
                ("n_nodes", "共现网络节点数", "个"),
                ("n_edges", "共现网络边数", "条"),
                ("n_communities", "Louvain 核心药组/社团数", "个"),
                ("n_formula_clusters", "类方簇数", "个"),
                ("n_attr_herbs", "性味归经匹配药味数", "味"),
                ("n_pmi_pairs", "PMI 药对数", "对"),
                ("n_mie_pairs", "MIE 药对数", "对"),
                ("n_core_groups", "MIE 核心药组数", "个"),
                ("n_new_formulas", "候选新方数", "首"),
                ("n_dose_herbs", "含可解析剂量药味数", "味"),
                ("n_blocked_formulas", "术语规范化阻断方剂数", "首"),
            ]
            for key, label, unit in labels:
                if key in counts:
                    add("处方数据挖掘", label, counts.get(key), unit, src, f"counts.{key}")
            params = man.get("params", {}) or {}
            for key, label, unit in [
                ("min_support", "关联规则最小支持度", "比例"),
                ("min_confidence", "关联规则最小置信度", "比例"),
                ("min_lift", "关联规则最小提升度", "倍数"),
                ("min_count", "高频药物最小频次", "次"),
                ("corr_degree", "MIE 相关度", "无量纲"),
                ("penalty_degree", "MIE 惩罚度", "无量纲"),
            ]:
                if key in params:
                    add("处方数据挖掘", label, params.get(key), unit, src, f"params.{key}")
        freq = _read_csv(rx_dir / "tables" / "herb_frequency.csv")
        if freq is not None and not freq.empty and "herb" in freq.columns:
            vals = []
            for _, r in freq.head(5).iterrows():
                if "count" in r and pd.notna(r["count"]):
                    vals.append(f"{r['herb']}（{int(r['count'])} 次）")
                else:
                    vals.append(str(r["herb"]))
            add("处方数据挖掘", "高频药物前列", "、".join(vals), "频次前 5",
                f"{rx_dir.name or 'rx'}/tables/herb_frequency.csv", "herb/count（前 5）")
        rules = _read_csv(rx_dir / "tables" / "rules.csv")
        if rules is not None and not rules.empty and "rule" in rules.columns:
            add("处方数据挖掘", "关联规则前列", "；".join(rules["rule"].head(3).astype(str).tolist()), "前 3 条",
                f"{rx_dir.name or 'rx'}/tables/rules.csv", "rule（前 3）")

    # ---------------- 分子对接 ----------------
    if dock_dir is not None:
        dock_dir = Path(dock_dir)
        csv_path = dock_dir / "analysis" / "docking_results.csv"
        if not csv_path.exists():
            cand = list(dock_dir.glob("**/analysis/docking_results.csv"))
            if cand:
                csv_path = cand[0]
        df = _read_csv(csv_path)
        if df is not None and not df.empty:
            rel = str(csv_path.relative_to(dock_dir)) if dock_dir in csv_path.parents else csv_path.name
            if "status" in df.columns:
                ok = df[df["status"].astype(str).str.lower() == "ok"]
            else:
                ok = df
            add("分子对接", "对接总组数", len(df), "组", f"{dock_dir.name or 'dock'}/{rel}", "行数")
            add("分子对接", "对接成功组数", len(ok), "组", f"{dock_dir.name or 'dock'}/{rel}",
                "status == ok")
            if not ok.empty and {"gene", "compound", "best_affinity_kcal_mol"}.issubset(ok.columns):
                best = ok.sort_values("best_affinity_kcal_mol").iloc[0]
                add("分子对接", "最低结合能组合",
                    f"{best['gene']}–{best['compound']}（{_fmt_value(best['best_affinity_kcal_mol'])} kcal/mol）",
                    "—", f"{dock_dir.name or 'dock'}/{rel}",
                    "best_affinity_kcal_mol 最小值", "分子对接为计算模拟，需实验验证")

    for i, r in enumerate(rows, start=1):
        r["fact_id"] = f"F{i:03d}"
    order = ["fact_id", "模块", "指标", "数值", "单位/说明", "来源文件", "来源字段/定位", "备注"]
    return [{k: r.get(k, "") for k in order} for r in rows]


# --------------------------------------------------------------------------- #
# 生成工作包
# --------------------------------------------------------------------------- #
def _write_docx(path: Path, title: str, blocks: Sequence[dict]) -> bool:
    try:
        from docx import Document
        from docx.oxml.ns import qn
        from docx.shared import Pt
    except Exception:
        return False

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(11)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")

    def set_cn(run, font: str = "宋体") -> None:
        run.font.name = "Times New Roman"
        run._element.rPr.rFonts.set(qn("w:eastAsia"), font)

    tp = doc.add_heading(title, level=0)
    for r in tp.runs:
        set_cn(r, "黑体")
    for b in blocks:
        t = b["type"]
        if t == "h":
            hd = doc.add_heading(b["text"], level=min(3, b["level"]))
            for r in hd.runs:
                set_cn(r, "黑体")
        elif t == "p":
            para = doc.add_paragraph(b["text"])
            para.paragraph_format.first_line_indent = Pt(22)
            for r in para.runs:
                set_cn(r)
        elif t == "li":
            para = doc.add_paragraph(b["text"], style="List Bullet")
            for r in para.runs:
                set_cn(r)
        elif t == "table":
            cp = doc.add_paragraph(b["caption"])
            for r in cp.runs:
                set_cn(r, "黑体")
            df = b["df"]
            tbl = doc.add_table(rows=1, cols=len(df.columns))
            tbl.style = "Table Grid"
            for i, col in enumerate(df.columns):
                cell = tbl.rows[0].cells[i]
                cell.text = str(col)
                for r in cell.paragraphs[0].runs:
                    set_cn(r, "黑体")
            for _, row in df.iterrows():
                cells = tbl.add_row().cells
                for i, val in enumerate(row.tolist()):
                    cells[i].text = str(val)
    doc.save(str(path))
    try:
        from .provenance import stamp_file
        stamp_file(path)
    except Exception:  # noqa: BLE001
        pass
    return True


def _blocks_to_md(blocks: Sequence[dict]) -> str:
    out: List[str] = []
    for b in blocks:
        t = b["type"]
        if t == "h":
            out.append("#" * max(1, min(4, b["level"])) + " " + b["text"])
        elif t == "p":
            out.append(b["text"])
        elif t == "li":
            out.append(f"- {b['text']}")
        elif t == "table":
            df = b["df"]
            out.append(f"**{b['caption']}**")
            cols = [str(c) for c in df.columns]
            out.append("| " + " | ".join(cols) + " |")
            out.append("| " + " | ".join(["---"] * len(cols)) + " |")
            for _, row in df.iterrows():
                vals = [str(v).replace("|", "/").replace("\n", " ") for v in row.tolist()]
                out.append("| " + " | ".join(vals) + " |")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def write_writing_pack(
    out_dir: str | Path,
    np_dir: Optional[str | Path] = None,
    rx_dir: Optional[str | Path] = None,
    dock_dir: Optional[str | Path] = None,
    outline_path: Optional[str | Path] = None,
    example_paths: Optional[Sequence[str | Path]] = None,
    target_journal: Optional[str] = None,
    title: Optional[str] = None,
    author: Optional[str] = None,
    internal_refs: Optional[Sequence[Dict[str, str]]] = None,
) -> Dict:
    """生成写作工作包：事实台账、材料登记、文献核验清单、写作底稿（md/docx）。"""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    np_dir_p = Path(np_dir) if np_dir else None
    rx_dir_p = Path(rx_dir) if rx_dir else None
    dock_dir_p = Path(dock_dir) if dock_dir else None

    facts = collect_facts(np_dir_p, rx_dir_p, dock_dir_p)
    facts_path = out / "事实台账.csv"
    pd.DataFrame(facts).to_csv(facts_path, index=False, encoding="utf-8-sig")

    materials: List[dict] = []
    outline_info: Optional[Dict] = None
    if outline_path:
        op = Path(outline_path)
        outline_info = scan_material(op, "作者大纲/思路")
        outline_info["note"] = "作者原文已保留在工作包第 2 节，写作时优先遵循"
        outline_info["text"] = read_material_text(op, max_chars=12000)["text"]
        materials.append({k: v for k, v in outline_info.items() if k != "text"})
    example_infos: List[Dict] = []
    for ex in example_paths or []:
        info = scan_material(ex, "参考例文")
        example_infos.append(info)
        materials.append(info)

    mat_cols = ["file", "file_name", "role", "format", "chars", "n_paragraphs", "headings", "title_guess", "sha256_12", "note"]
    mat_df = pd.DataFrame(materials, columns=mat_cols) if materials else pd.DataFrame(columns=mat_cols)
    materials_path = out / "用户材料登记.csv"
    mat_df.to_csv(materials_path, index=False, encoding="utf-8-sig")

    # 文献核验清单：先登记内置方法学引用（仍需作者按原文/目标期刊核对），用户文献需另行添加
    ref_rows = []
    for i, r in enumerate(internal_refs or [], start=1):
        ref_rows.append({
            "ref_id": f"R{i:02d}",
            "citation_key": r.get("key", ""),
            "citation": r.get("citation", ""),
            "source": "references.bib（内置方法学引用）",
            "verification_status": "请作者核对原文与目标期刊格式后引用",
            "notes": "不得把未读原文的文献写成已证实观点；机制/背景文献需另行登记并核对",
        })
    ref_cols = ["ref_id", "citation_key", "citation", "source", "verification_status", "notes"]
    ref_df = pd.DataFrame(ref_rows, columns=ref_cols)
    ref_check_path = out / "文献核验清单.csv"
    ref_df.to_csv(ref_check_path, index=False, encoding="utf-8-sig")

    # 事实/引文对照表模板：AI 或作者写草稿时逐句填写
    claim_cols = [
        "段落编号", "草稿句子或论点", "引用的事实fact_id", "对应数值/表述",
        "文献ref_id", "文献来源与核验状态", "是否已核对原文", "备注",
    ]
    claim_path = out / "事实引文对照表模板.csv"
    pd.DataFrame(columns=claim_cols).to_csv(claim_path, index=False, encoding="utf-8-sig")

    # ---------------- 写作工作包正文（Markdown + Word） ----------------
    blocks: List[dict] = []

    def h(text: str, level: int = 2) -> None:
        blocks.append({"type": "h", "text": text, "level": level})

    def p(text: str) -> None:
        if text:
            blocks.append({"type": "p", "text": text})

    def li(text: str) -> None:
        if text:
            blocks.append({"type": "li", "text": text})

    def table(caption: str, df: pd.DataFrame, max_rows: int = 30) -> None:
        if df is not None and not df.empty:
            blocks.append({"type": "table", "caption": caption, "df": df.head(max_rows).copy()})

    h("论文写作工作包（事实 + 大纲 + 例文结构 + 写作规则）", 1)
    meta = [
        f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}；工具：灵素 Lingshu v{VERSION}",
        f"题目：{title or '（未指定）'}" + (f"；作者：{author}" if author else ""),
        (f"目标期刊/写作要求：{target_journal}" if target_journal else "目标期刊/格式：未指定（写作前请确认）"),
    ]
    for m in meta:
        p(m)
    p("本工作包用于在“真实结果 + 作者大纲/思路 + 参考例文”基础上严谨写作："
      "所有正文数字必须能对应到 `事实台账.csv` 的 fact_id；所有文献必须可核验。")

    h("1. 写作红线（作者与 AI 都必须遵守）")
    for t in [
        "正文中出现的每个统计数字、样本量、靶点数、通路数、P/q 值、结合能，都必须来自 `事实台账.csv` 或本次结果文件，并在草稿旁标注 fact_id（如 [F003]）；不得改写、换算、外推或编造。",
        "不得编造参考文献、作者、年份、期刊、DOI、PMID、链接或引文原话；未核对原文的文献只能写入 `文献核验清单.csv` 并标为「待核对」，正文用 `[待核对文献]` 占位。",
        "只看到标题/摘要时不得声称读过全文；需要引用具体方法或结论时，让作者提供原文或核对后再写。",
        "用户提供的参考例文只用于学习结构、论证顺序、图表表达与语言风格，不得整句照搬，也不得把例文的数据/结果移花接木到本研究。",
        "用户提供的大纲/思路优先遵循；大纲中当前结果无法支撑的部分，写成 `[待补证据：……]`，不得硬写或编造。",
        "网络药理学、网络邻近度、分子对接与处方数据挖掘均属于计算预测/数据规律，须在讨论与局限中说明需实验验证；候选新方不是临床处方。",
        "方法学引用只使用 `references.bib` 中已登记条目或作者核对过原文的文献；投稿前按目标期刊格式（如 GB/T 7714、Vancouver、APA）统一核对。",
    ]:
        li(t)

    h("2. 作者提供的大纲 / 思路")
    if outline_info:
        p(f"来源：`{outline_info['file']}`（SHA-256 前 16 位：{outline_info['sha256_12']}；"
          f"{outline_info['chars']} 字符）。以下保留作者原文，写作时优先按此结构组织：")
        for line in (outline_info.get("text") or "").splitlines():
            line = line.strip()
            if line:
                p(line)
        if outline_info.get("note"):
            p(f"说明：{outline_info['note']}")
    else:
        p("未提供大纲/思路文件。默认建议采用 IMRaD 结构：摘要 → 引言 → 资料与方法 → 结果 → 讨论 → 结论 → 局限 → 参考文献；"
          "如作者有自定义思路，请通过 `lingshu manuscript --outline 大纲.md`（或 `study --outline`）传入，不要由 AI 擅自替换作者观点。")

    h("3. 参考例文结构参考（只学结构，不搬内容）")
    if example_infos:
        table("表 1 参考例文登记与结构摘要", mat_df[mat_df["role"] == "参考例文"][
            ["file_name", "format", "chars", "n_paragraphs", "headings", "sha256_12", "note"]])
        p("使用规则：只借鉴例文的章节顺序、论证推进、图表安排与表达方式；不得复制原文句子、图注、数据或结论。"
          "若需要引用例文中的文献或方法，必须回到原始文献核对并登记到 `文献核验清单.csv`。")
    else:
        p("未提供参考例文。可上传 1–3 篇公开论文（PDF/DOCX/TXT/MD）后重新运行，工作包会抽取章节结构与篇幅信息供写法参考（不复制原文）。")

    h("4. 已核实事实台账（正文数字必须引用 fact_id）")
    if facts:
        table("表 2 事实台账摘要（完整版见 事实台账.csv）", pd.DataFrame(facts), max_rows=40)
        p(f"共 {len(facts)} 条事实，完整字段（含来源字段/定位与备注）见 `事实台账.csv`。"
          "写作时建议在每句含数字的句子末尾标注对应 fact_id；交付前逐条核对。")
    else:
        p("未发现可登记的 run_manifest / tables。请先运行 `lingshu rx` / `lingshu np` / `lingshu study`，再生成写作工作包。")

    h("5. 建议写作骨架（结合已核实事实）")
    skeleton = [
        "摘要：从事实台账选 5–8 个核心数字（如方剂/药味数、活性成分数、共同靶点数、关键通路），标明 fact_id；不写未核实的机制结论。",
        "引言：研究背景与科学问题，需引用作者核对过的文献（[待核对文献] 占位）；结合例文结构但用自己的论述与数据；不得编造流行病学数字。",
        "资料与方法：使用 `论文素材包.md` 的方法段与 `references.bib`，逐项核对参数（OB/DL/PPI/FDR/阈值）与数据来源；数据源限制（如未施加 DL 筛选）必须如实写明。",
        "结果：按事实台账分模块写（网络药理学 / 处方数据挖掘 / 分子对接），每个数字标 [Fxxx]；图表编号以 `论文素材包.md` 图表清单为准重新编排。",
        "讨论：把本研究结果与作者提供/核对过的文献对比；区分「本研究观察到」「文献报道」「推测」三类表述；结合例文的论证方式但不得复制。",
        "局限与结论：写明计算预测属性、数据库收录偏差、阈值与样本局限、需实验/临床验证；结论措辞与研究设计强度匹配，不夸大。",
    ]
    for s in skeleton:
        li(s)

    h("6. 待补证据与人工确认清单")
    pending = [
        "核对正文所有数字与 `事实台账.csv` 的 fact_id 一致，图表编号与 `论文素材包.md` 一致。",
        "逐段填写 `事实引文对照表模板.csv`：每句含数字/文献的表述对应 fact_id 或 ref_id，核对人签字/记录。",
        "背景/机制文献：由作者提供并核对原文后登记到 `文献核验清单.csv`；未核对的不写入正式引用。",
        "作者信息、单位、基金、作者贡献、利益冲突、数据可用性声明、伦理审批（如涉及患者/临床数据）。",
        "目标期刊格式与字数/图表数量限制。",
    ]
    if np_dir_p is not None:
        pending.append("网络药理学：核对 `methods_zh.md` / 合规自检中的 DL 筛选口径（数据源无 DL 字段时必须写「未施加 DL 筛选」）；"
                       "说明数据源版本与检索日期；评估是否将参数敏感性分析写入正文或补充材料。")
    if rx_dir_p is not None:
        pending.append("处方数据挖掘：写明处方来源、时间范围、纳入/排除标准、炮制/别名/剂量处理口径；涉及患者数据时补伦理说明；"
                       "候选新方必须标注为数据挖掘假说，不作为临床处方。")
    if dock_dir_p is not None:
        pending.append("分子对接：写明软件/版本、受体结构（PDB ID）、对接盒子与参数；说明对接是计算机模拟，不能替代实验。")
    if not outline_info:
        pending.append("未提供作者大纲：确认默认 IMRaD 结构是否符合导师/期刊要求；如有自定义思路请提供大纲后重跑。")
    if not example_infos:
        pending.append("未提供参考例文：如需结构参考，可提供 1–3 篇公开论文。")
    pending.append("若使用参考例文：完成查重与改写，确保未复制原文句子/数据。")
    for x in pending:
        li("[ ] " + x)

    h("7. 给 AI 的写作提示词（可直接复制）")
    p("> 请阅读本目录的 `写作工作包.md`、`事实台账.csv`、`用户材料登记.csv`、`文献核验清单.csv`、`论文素材包.md`、`references.bib`。"
      "如有作者大纲，严格按大纲顺序组织；如有参考例文，只学习结构与论证方式，不复制原文句子或数据。"
      "正文每个数字都必须能在 `事实台账.csv` 找到 fact_id 并在草稿旁标注 [Fxxx]；"
      "没有证据支撑的内容写成 `[待补证据：……]`；不得编造任何文献、作者、年份、期刊、DOI、PMID 或引语，"
      "只引用 `references.bib` 内置方法学条目或用户提供并核对过原文的文献；未核对文献用 `[待核对文献]` 占位。"
      "完成后交付：可编辑 Word 草稿、填好的 `事实引文对照表模板.csv`（或同结构表）、仍需作者补充的清单。")

    md_path = out / "写作工作包.md"
    md_path.write_text(_blocks_to_md(blocks), "utf-8")
    try:
        from .provenance import stamp_file
        stamp_file(md_path)
    except Exception:  # noqa: BLE001
        pass
    docx_path = out / "写作工作包.docx"
    docx_ok = _write_docx(docx_path, title or "论文写作工作包", blocks)

    return {
        "writing_pack_md": md_path,
        "writing_pack_docx": docx_path if docx_ok else None,
        "facts_csv": facts_path,
        "materials_csv": materials_path,
        "references_check_csv": ref_check_path,
        "claim_map_template_csv": claim_path,
        "n_facts": len(facts),
        "n_materials": len(materials),
        "has_outline": bool(outline_info),
        "n_examples": len(example_infos),
    }
