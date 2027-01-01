"""论文素材包：把一次（或多次）分析的结果，汇总成可直接改写的中文论文草稿。

输入可以任意组合：网络药理学输出目录（``np run``）、处方分析输出目录（``rx run``）、
对接结果目录（含 ``analysis/docking_results.csv``）。输出：

- ``论文素材包.md``：方法、结果（含真实数字与表格）、讨论要点、图表清单、参考文献；
- ``论文素材包.docx``（已安装 python-docx 时）：同一内容的 Word 版；
- ``references.bib``：方法学引用 BibTeX，可直接导入 Zotero / EndNote；
- ``tables/`` 与 ``figures/``：关键表格与图片的副本，按论文用编号命名；
- ``manifest.json``：本素材包收录了哪些数据、来自哪次运行；
- ``写作工作包.md`` / ``写作工作包.docx``：事实台账 + 作者大纲 + 例文结构 + 写作红线 + 待补清单 + AI 写作提示词；
- ``事实台账.csv`` / ``用户材料登记.csv`` / ``文献核验清单.csv``：可逐条核查的事实与材料来源。

所有数字均取自各目录的 ``run_manifest.json`` 与 ``tables/*.csv``，不做任何编造；
缺失的部分会标注「本次未提供」。用户可通过 ``outline`` / ``examples`` 传入作者大纲与参考例文
（例文只抽取结构信息，不复制原文）。
"""

from __future__ import annotations

import re

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import pandas as pd

from .config import VERSION
from .citestyles import styles_to_markdown

# --------------------------------------------------------------------------- #
# 方法学参考文献（BibTeX + GB/T 7714 展示格式）
# --------------------------------------------------------------------------- #
REFERENCES = [
    {
        "key": "ru2014tcmsp",
        "gb": "RU J, LI P, WANG J, et al. TCMSP: a database of systems pharmacology for drug discovery from herbal medicines[J]. Journal of Cheminformatics, 2014, 6: 13.",
        "bib": "@article{ru2014tcmsp, title={TCMSP: a database of systems pharmacology for drug discovery from herbal medicines}, author={Ru, Jialin and Li, Peng and Wang, Jinan and Zhou, Wei and Li, Bohui and Liu, Zihuai and Liu, Yinfeng and Liu, Jincai and Wang, Wenna and Gao, Xiaoping and others}, journal={Journal of Cheminformatics}, volume={6}, pages={13}, year={2014}}",
    },
    {
        "key": "xu2012ob",
        "gb": "XU X, ZHANG W, HUANG C, et al. A novel chemometric method for the prediction of human oral bioavailability[J]. International Journal of Molecular Sciences, 2012, 13(6): 6964-6982.",
        "bib": "@article{xu2012ob, title={A novel chemometric method for the prediction of human oral bioavailability}, author={Xu, Xiaojian and Zhang, Wenying and Huang, Cheng and Lu, Yongliang and Wang, Aiping and others}, journal={International Journal of Molecular Sciences}, volume={13}, number={6}, pages={6964--6982}, year={2012}}",
    },
    {
        "key": "tao2016batman",
        "gb": "TAO W, YANG L, ZHUANG Y, et al. BATMAN-TCM: a bioinformatics analysis tool for molecular mechanism of traditional Chinese medicine[J]. Bioinformatics, 2016, 32(2): 309-311.",
        "bib": "@article{tao2016batman, title={BATMAN-TCM: a bioinformatics analysis tool for molecular mechanism of traditional Chinese medicine}, author={Tao, Wu and Yang, Lixia and Zhuang, Yin and others}, journal={Bioinformatics}, volume={32}, number={2}, pages={309--311}, year={2016}}",
    },
    {
        "key": "szklarczyk2023string",
        "gb": "SZKLARCZYK D, KIRCHNER R, KOUTROULI M, et al. The STRING database in 2023: protein-protein association networks and functional enrichment analyses for any sequenced genome of interest[J]. Nucleic Acids Research, 2023, 51(D1): D638-D646.",
        "bib": "@article{szklarczyk2023string, title={The STRING database in 2023: protein-protein association networks and functional enrichment analyses for any sequenced genome of interest}, author={Szklarczyk, Damian and Kirchner, Rebecca and Koutrouli, Mikaela and others}, journal={Nucleic Acids Research}, volume={51}, number={D1}, pages={D638--D646}, year={2023}}",
    },
    {
        "key": "ochoa2023opentargets",
        "gb": "OCHOA D, HERRICH M, KIM Y, et al. The next-generation Open Targets Platform: reimagined, redesigned, rebuilt[J]. Nucleic Acids Research, 2023, 51(D1): D1353-D1359.",
        "bib": "@article{ochoa2023opentargets, title={The next-generation Open Targets Platform: reimagined, redesigned, rebuilt}, author={Ochoa, David and others}, journal={Nucleic Acids Research}, volume={51}, number={D1}, pages={D1353--D1359}, year={2023}}",
    },
    {
        "key": "ashburner2000go",
        "gb": "ASHBURNER M, BALL C A, BLAKE J A, et al. Gene Ontology: tool for the unification of biology[J]. Nature Genetics, 2000, 25(1): 25-29.",
        "bib": "@article{ashburner2000go, title={Gene Ontology: tool for the unification of biology}, author={Ashburner, Michael and others}, journal={Nature Genetics}, volume={25}, number={1}, pages={25--29}, year={2000}}",
    },
    {
        "key": "kanehisa2000kegg",
        "gb": "KANEHISA M, GOTO S. KEGG: Kyoto Encyclopedia of Genes and Genomes[J]. Nucleic Acids Research, 2000, 28(1): 27-30.",
        "bib": "@article{kanehisa2000kegg, title={KEGG: Kyoto Encyclopedia of Genes and Genomes}, author={Kanehisa, Minoru and Goto, Susumu}, journal={Nucleic Acids Research}, volume={28}, number={1}, pages={27--30}, year={2000}}",
    },
    {
        "key": "chen2013enrichr",
        "gb": "CHEN E Y, TAN C M, KOU Y, et al. Enrichr: interactive and collaborative HTML5 gene list enrichment analysis tool[J]. BMC Bioinformatics, 2013, 14: 128.",
        "bib": "@article{chen2013enrichr, title={Enrichr: interactive and collaborative HTML5 gene list enrichment analysis tool}, author={Chen, Edward Y and Tan, Christopher M and Kou, Yan and others}, journal={BMC Bioinformatics}, volume={14}, pages={128}, year={2013}}",
    },
    {
        "key": "benjamini1995fdr",
        "gb": "BENJAMINI Y, HOCHBERG Y. Controlling the false discovery rate: a practical and powerful approach to multiple testing[J]. Journal of the Royal Statistical Society: Series B, 1995, 57(1): 289-300.",
        "bib": "@article{benjamini1995fdr, title={Controlling the false discovery rate: a practical and powerful approach to multiple testing}, author={Benjamini, Yoav and Hochberg, Yosef}, journal={Journal of the Royal Statistical Society: Series B}, volume={57}, number={1}, pages={289--300}, year={1995}}",
    },
    {
        "key": "trott2010vina",
        "gb": "TROTT O, OLSON A J. AutoDock Vina: improving the speed and accuracy of docking with a new scoring function, efficient optimization, and multithreading[J]. Journal of Computational Chemistry, 2010, 31(2): 455-461.",
        "bib": "@article{trott2010vina, title={AutoDock Vina: improving the speed and accuracy of docking with a new scoring function, efficient optimization, and multithreading}, author={Trott, Oleg and Olson, Arthur J}, journal={Journal of Computational Chemistry}, volume={31}, number={2}, pages={455--461}, year={2010}}",
    },
    {
        "key": "eberhardt2021vina12",
        "gb": "EBERHARDT J, SANTOS-MARTINS D, TILLACK A F, et al. AutoDock Vina 1.2.0: new docking methods, expanded force field, and Python bindings[J]. Journal of Chemical Information and Modeling, 2021, 61(8): 3891-3898.",
        "bib": "@article{eberhardt2021vina12, title={AutoDock Vina 1.2.0: new docking methods, expanded force field, and Python bindings}, author={Eberhardt, Jerome and Santos-Martins, Diogo and Tillack, Andreas F and Forli, Stefano}, journal={Journal of Chemical Information and Modeling}, volume={61}, number={8}, pages={3891--3898}, year={2021}}",
    },
    {
        "key": "shannon2003cytoscape",
        "gb": "SHANNON P, MARKIEL A, OZIER O, et al. Cytoscape: a software environment for integrated models of biomolecular interaction networks[J]. Genome Research, 2003, 13(11): 2498-2504.",
        "bib": "@article{shannon2003cytoscape, title={Cytoscape: a software environment for integrated models of biomolecular interaction networks}, author={Shannon, Paul and others}, journal={Genome Research}, volume={13}, number={11}, pages={2498--2504}, year={2003}}",
    },
    {
        "key": "bader2003mcode",
        "gb": "BADER G D, HOGUE C W V. An automated method for finding molecular complexes in large protein interaction networks[J]. BMC Bioinformatics, 2003, 4: 2.",
        "bib": "@article{bader2003mcode, title={An automated method for finding molecular complexes in large protein interaction networks}, author={Bader, Gary D and Hogue, Christopher W V}, journal={BMC Bioinformatics}, volume={4}, pages={2}, year={2003}}",
    },
    {
        "key": "chin2014cytohubba",
        "gb": "CHIN C H, CHEN S H, WU H H, et al. cytoHubba: identifying hub objects and sub-networks from complex interactome[J]. BMC Systems Biology, 2014, 8(Suppl 4): S11.",
        "bib": "@article{chin2014cytohubba, title={cytoHubba: identifying hub objects and sub-networks from complex interactome}, author={Chin, Chia-Hsien and Chen, Shu-Hwa and Wu, Hsin-Hung and others}, journal={BMC Systems Biology}, volume={8}, number={Suppl 4}, pages={S11}, year={2014}}",
    },
    {
        "key": "blondel2008louvain",
        "gb": "BLONDEL V D, GUILLAUME J L, LAMBIOTTE R, et al. Fast unfolding of communities in large networks[J]. Journal of Statistical Mechanics: Theory and Experiment, 2008, 2008(10): P10008.",
        "bib": "@article{blondel2008louvain, title={Fast unfolding of communities in large networks}, author={Blondel, Vincent D and Guillaume, Jean-Loup and Lambiotte, Renaud and Lefebvre, Etienne}, journal={Journal of Statistical Mechanics: Theory and Experiment}, volume={2008}, number={10}, pages={P10008}, year={2008}}",
    },
    {
        "key": "agrawal1994apriori",
        "gb": "AGRAWAL R, SRIKANT R. Fast algorithms for mining association rules[C]//Proceedings of the 20th International Conference on Very Large Data Bases (VLDB). 1994: 487-499.",
        "bib": "@inproceedings{agrawal1994apriori, title={Fast algorithms for mining association rules}, author={Agrawal, Rakesh and Srikant, Ramakrishnan}, booktitle={Proceedings of the 20th International Conference on Very Large Data Bases (VLDB)}, pages={487--499}, year={1994}}",
    },
    {
        "key": "jaccard1912",
        "gb": "JACCARD P. The distribution of the flora in the alpine zone[J]. New Phytologist, 1912, 11(2): 37-50.",
        "bib": "@article{jaccard1912, title={The distribution of the flora in the alpine zone}, author={Jaccard, Paul}, journal={New Phytologist}, volume={11}, number={2}, pages={37--50}, year={1912}}",
    },
]

# 图注：文件名 → 图题
FIGURE_CAPTIONS = {
    "01_venn": "活性成分靶点与疾病靶点韦恩图",
    "02_ct_network": "活性成分-靶点相互作用网络",
    "03_ppi": "共同靶点蛋白互作（PPI）网络",
    "04_hub_genes": "枢纽基因拓扑指标",
    "05_go_enrichment": "GO 功能富集分析",
    "06_kegg_enrichment": "KEGG 通路富集分析",
    "07_ctp_network": "成分-靶点-通路（C-T-P）网络",
    "08_top_module": "PPI 网络核心模块（MCODE）",
    "09_reactome_enrichment": "Reactome 通路富集分析",
    "01_herb_frequency": "药物使用频次",
    "02_cooccurrence_network": "高频药物共现网络",
    "03_association_rules": "关联规则分布（气泡=提升度）",
    "04_cluster_dendrogram": "高频药物聚类树",
    "05_herb_attributes": "高频药物性味归经分布",
    "06_formula_clusters": "方剂聚类树（类方识别）",
    "07_formula_similarity": "方剂 Jaccard 相似度矩阵（按类方簇排序）",
    "affinity_heatmap": "分子对接结合能热图",
}


def _read_json(path: Path) -> Optional[dict]:
    try:
        return json.loads(path.read_text("utf-8"))
    except Exception:
        return None


def _read_csv(path: Path) -> Optional[pd.DataFrame]:
    try:
        return pd.read_csv(path)
    except Exception:
        return None


def _fmt(x, digits: int = 2) -> str:
    try:
        v = float(x)
    except Exception:
        return str(x)
    if v != v:
        return "—"
    if abs(v) >= 1e4 or (0 < abs(v) < 1e-3):
        return f"{v:.{digits}e}"
    return f"{v:.{digits}f}".rstrip("0").rstrip(".") if "." in f"{v:.{digits}f}" else f"{v:.{digits}f}"


class _Doc:
    """极简文档模型：同时输出 Markdown 与 Word。"""

    def __init__(self) -> None:
        self.blocks: List[dict] = []

    def h(self, text: str, level: int = 1) -> None:
        self.blocks.append({"type": "h", "level": level, "text": text})

    def p(self, text: str) -> None:
        if text:
            self.blocks.append({"type": "p", "text": text})

    def bullets(self, items: List[str]) -> None:
        for it in items:
            if it:
                self.blocks.append({"type": "li", "text": it})

    def table(self, caption: str, df: pd.DataFrame, max_rows: int = 15) -> None:
        if df is None or df.empty:
            return
        self.blocks.append({"type": "table", "caption": caption, "df": df.head(max_rows)})

    # ---------------- Markdown ---------------- #
    def to_markdown(self) -> str:
        out: List[str] = []
        for b in self.blocks:
            t = b["type"]
            if t == "h":
                out.append("#" * max(1, min(4, b["level"])) + " " + b["text"])
            elif t == "p":
                out.append(b["text"])
            elif t == "li":
                out.append(f"- {b['text']}")
            elif t == "table":
                out.append(f"**{b['caption']}**")
                out.append(_df_to_md(b["df"]))
            out.append("")
        _md = "\n".join(out).rstrip() + "\n"
        try:
            from .provenance import stamp_text
            return stamp_text(_md)
        except Exception:  # noqa: BLE001
            return _md

    # ---------------- DOCX ---------------- #
    def to_docx(self, path: Path, title: str) -> bool:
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

        for b in self.blocks:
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
                        txt = "—" if (isinstance(val, float) and val != val) else str(val)
                        cells[i].text = txt
        doc.save(str(path))
        try:
            from .provenance import stamp_file
            stamp_file(path)
        except Exception:  # noqa: BLE001
            pass
        return True


def _df_to_md(df: pd.DataFrame) -> str:
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join(["---"] * len(cols)) + " |"]
    for _, row in df.iterrows():
        vals = []
        for v in row.tolist():
            if isinstance(v, float):
                s = "—" if v != v else (f"{v:.4g}")
            else:
                s = str(v)
            vals.append(s.replace("|", "/").replace("\n", " "))
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 各模块内容
# --------------------------------------------------------------------------- #
def _np_section(d: _Doc, np_dir: Path, collected: Dict) -> Optional[dict]:
    man = _read_json(np_dir / "run_manifest.json")
    tables = np_dir / "tables"
    if man is None and not tables.exists():
        return None
    man = man or {}
    params = man.get("params", {})
    counts = man.get("counts", {})
    sources = man.get("data_sources", [])

    comp = _read_csv(tables / "compounds.csv")
    hub = _read_csv(tables / "hub_genes.csv")
    kegg = _read_csv(tables / "kegg.csv")
    go_bp = _read_csv(tables / "go_bp.csv")
    modules = _read_csv(tables / "modules.csv")
    if hub is not None and not hub.empty and "rank" in hub.columns and "node" in hub.columns:
        collected["np_top_hubs"] = hub.sort_values("rank")["node"].head(5).tolist()
    if kegg is not None and not kegg.empty:
        k = kegg.copy()
        if "significant" in k.columns:
            ksig = k[k["significant"].astype(str).str.lower() == "true"]
            if not ksig.empty:
                k = ksig
        if "p_adjust" in k.columns:
            k = k.sort_values("p_adjust")
        collected["np_top_kegg"] = k["description"].head(3).tolist()
        collected["np_top_kegg_table"] = k

    _d_man = man

    # -------- 方法 --------
    d.h("1 资料与方法", 2)
    herb_names = params.get("herbs") or _d_man.get("herbs")
    seen_src, src_parts = set(), []
    for s in sources:
        name = s.get("source", "")
        if name and name not in seen_src:
            seen_src.add(name)
            src_parts.append(f"{name}（检索日期 {str(s.get('retrieved_at', ''))[:10]}）")
    src_txt = "、".join(src_parts[:8]) if src_parts else "数据包内置数据"
    from .disease_names import full_display as _full_disp
    _has_dl = bool(
        comp is not None and "dl" in getattr(comp, "columns", []) and comp["dl"].notna().any()
    )
    if _has_dl:
        _screen_txt = (f"成分按口服生物利用度 OB ≥ {params.get('ob', 30):g}%、"
                       f"类药性 DL ≥ {params.get('dl', 0.18):g} 筛选。")
    else:
        _screen_txt = (f"成分按口服生物利用度 OB ≥ {params.get('ob', 30):g}% 筛选"
                       f"（数据源未提供类药性 DL 字段，未施加 DL 筛选，结果解读须说明该局限）。")
    _res = (man.get("disease_resolution") or {}) if isinstance(man, dict) else {}
    _dis_name = _res.get("name_cn") or _res.get("query") or params.get("disease") or ""
    _dis_disp = _full_disp(_dis_name) if _dis_name else ""
    _dis_extra = ""
    if _res.get("resolved_id"):
        _dis_extra = f"（Open Targets 条目 {_res['resolved_id']}"
        _rn = str(_res.get("resolved_name") or "").strip()
        if _rn and _rn.lower() not in _dis_disp.lower():
            _dis_extra += f"，{_rn}"
        _dis_extra += "）"
    _dis_sentence = (
        f"疾病相关靶点以「{_dis_disp}」为检索词，检索自 {src_txt or 'Open Targets Platform'}{_dis_extra}，"
        if _dis_disp else
        f"疾病相关靶点检索自 {src_txt or 'Open Targets Platform'}，"
    )
    d.p(
        "活性成分与靶点数据来源于中药成分数据库整理的数据包；" + _screen_txt
        + _dis_sentence
        + f"按综合关联评分保留前 {params.get('disease_max_targets', 1200)} 个靶点。"
        "所有基因名统一为 HGNC 官方符号。"
    )
    d.p(
        f"将共同靶点提交 STRING 数据库构建蛋白互作（PPI）网络（物种 Homo sapiens，"
        f"最低互作置信度 {_fmt(params.get('ppi_score', 400) / 1000 if params.get('ppi_score', 400) > 1 else params.get('ppi_score'))}），"
        f"采用 CytoHubba 12 项拓扑指标（含 MCC/MNC/EPC 等）并以 {str(params.get('hub_method', 'mcc')).upper()} "
        f"排序前 {params.get('hub_top_n', 10)} 位界定枢纽基因；MCODE 识别核心模块。"
    )
    d.p(
        "采用超几何检验对共同靶点进行 GO 与 KEGG（必要时含 Reactome）富集分析，"
        f"以对应注释库全部已注释基因为背景，Benjamini-Hochberg 法控制假发现率，q ≤ {params.get('fdr', 0.05)} 为显著；"
        f"选取最显著前 {params.get('top_pathways', 20)} 条通路构建成分-靶点-通路网络。"
        "分析由开源工具 灵素 Lingshu v" + str(man.get("version", VERSION)) + " 完成，参数与抓取时间记录于 run_manifest.json。"
    )

    # -------- 结果 --------
    d.h("2 结果", 2)
    n_comp = counts.get("n_compounds", 0 if comp is None else len(comp))
    d.p(
        (f"经 OB、DL 筛选共获得活性成分 {n_comp} 个，" if _has_dl else
         f"经 OB 筛选（未施加 DL 筛选）共获得活性成分 {n_comp} 个，")
        + f"预测并规范化后得到成分靶点 "
        f"{counts.get('n_target_genes', '—')} 个；与疾病靶点（{counts.get('n_disease_targets', '—')} 个）取交集，"
        f"得到共同靶点 {counts.get('n_shared', '—')} 个（图 1）。"
    )
    if comp is not None and not comp.empty:
        show = comp.head(10).copy()
        cols = [c for c in ["compound_id", "name", "cid", "ob", "dl", "n_targets"] if c in show.columns]
        if not cols:
            cols = list(show.columns[:6])
        d.table("表 1 主要活性成分（前 10）", show[cols])

    d.p(
        f"PPI 网络包含节点 {counts.get('n_ppi_nodes', '—')} 个、边 {counts.get('n_ppi_edges', '—')} 条；"
        f"按 {str(params.get('hub_method', 'mcc')).upper()} 排序的枢纽基因前 {params.get('hub_top_n', 10)} 位为："
        + ("、".join(collected.get("np_top_hubs", [])) or "—") + "（图 4）。"
    )
    if hub is not None and not hub.empty:
        cols = [c for c in ["rank", "node", "degree", "betweenness", "closeness", "mcc", "mnc", "epc", "method"] if c in hub.columns]
        d.table("表 2 枢纽基因拓扑指标（前 10）", hub.sort_values("rank")[cols].head(10) if "rank" in hub.columns else hub[cols].head(10))

    if modules is not None and not modules.empty:
        d.p(
            f"MCODE 共识别核心模块 {counts.get('n_modules', len(modules))} 个，"
            f"最优模块含 {modules.iloc[0].get('n_nodes', '—')} 个节点、{modules.iloc[0].get('n_edges', '—')} 条边"
            f"（score = {_fmt(modules.iloc[0].get('score', '—'))}），节点包括 {modules.iloc[0].get('nodes', '—')}（图 8）。"
        )

    d.p(
        f"GO 富集共得到显著条目 {counts.get('n_go_sig', '—')} 个"
        + (f"，显著 Reactome 通路 {counts['n_reactome_sig']} 个" if counts.get("n_reactome_sig", 0) else "")
        + f"；KEGG 富集得到显著通路 {counts.get('n_kegg_sig', '—')} 个。"
        + ("富集最显著的通路包括：" + "、".join(collected.get("np_top_kegg", [])[:5]) + "（图 6）。" if collected.get("np_top_kegg") else "")
    )
    if go_bp is not None and not go_bp.empty:
        g = go_bp.sort_values("p_adjust") if "p_adjust" in go_bp.columns else go_bp
        cols = [c for c in ["id", "description", "gene_count", "fold_enrichment", "p_adjust", "genes"] if c in g.columns]
        d.table("表 3 GO 生物学过程富集（前 10）", g[cols].head(10))
    if kegg is not None and not kegg.empty:
        k = collected.get("np_top_kegg_table", kegg)
        cols = [c for c in ["id", "description", "gene_count", "fold_enrichment", "p_adjust", "genes"] if c in k.columns]
        d.table("表 4 KEGG 通路富集（前 10）", k[cols].head(10))
    if "n_ctp_nodes" in counts:
        d.p(f"成分-靶点-通路网络包含节点 {counts.get('n_ctp_nodes')} 个、边 {counts.get('n_ctp_edges')} 条（图 7）。")

    # 复制图与表
    fdir = np_dir / "figures"
    if fdir.exists():
        for stem, cap in FIGURE_CAPTIONS.items():
            for ext in (".png", ".pdf"):
                src = fdir / f"{stem}{ext}"
                if src.exists():
                    collected["figures"].append({"src": src, "stem": stem, "caption": cap, "ext": ext})
    if tables.exists():
        for name in ["compounds.csv", "hub_genes.csv", "modules.csv", "go_bp.csv", "go_cc.csv", "go_mf.csv", "kegg.csv", "reactome.csv", "ctp_edges.csv"]:
            p = tables / name
            if p.exists():
                collected["tables"].append({"src": p, "prefix": "np_"})
    return man


def _rx_section(d: _Doc, rx_dir: Path, collected: Dict) -> Optional[dict]:
    man = _read_json(rx_dir / "run_manifest.json")
    tables = rx_dir / "tables"
    if man is None and not tables.exists():
        return None
    man = man or {}
    params = man.get("params", {})
    counts = man.get("counts", {})

    freq = _read_csv(tables / "herb_frequency.csv")
    rules = _read_csv(tables / "rules.csv")
    comm = _read_csv(tables / "communities.csv")
    fclu = _read_csv(tables / "formula_clusters.csv")
    attrs = _read_csv(tables / "herb_attributes.csv")
    dose = _read_csv(tables / "herb_dose.csv")
    if freq is not None and not freq.empty:
        collected["rx_top_herbs"] = freq["herb"].head(5).tolist()
    if rules is not None and not rules.empty and "rule" in rules.columns:
        collected["rx_top_rules"] = rules["rule"].head(3).tolist()

    d.h("3 处方数据挖掘", 2)
    d.p(
        f"共纳入处方 {counts.get('n_formulas', '—')} 首，涉及药物 {counts.get('n_herbs', '—')} 味，"
        f"药味-方剂记录 {counts.get('n_records', '—')} 条。采用频次分析、共现网络、"
        f"Apriori 关联规则（最小支持度 {params.get('min_support', 0.1)}、最小置信度 {params.get('min_confidence', 0.6)}、"
        f"最小提升度 {params.get('min_lift', 1.0)}）、层次聚类与 Louvain 社团划分（模块度 "
        f"{_fmt(counts.get('modularity', 0)) if isinstance(counts.get('modularity', 0), (int, float)) else '—'}）分析用药规律。"
    )
    if freq is not None and not freq.empty:
        d.p(
            "使用频次最高的药物依次为："
            + "、".join(f"{r['herb']}（{int(r['count'])} 次，{_fmt(r['freq'] * 100, 1)}%）" for _, r in freq.head(8).iterrows())
            + "（图 1）。"
        )
        cols = [c for c in ["rank", "herb", "count", "freq"] if c in freq.columns]
        d.table("表 5 高频药物使用频次（前 15）", freq[cols].head(15))
    if rules is not None and not rules.empty:
        d.p(f"关联规则挖掘共得到规则 {counts.get('n_rules', len(rules))} 条，提升度最高的规则包括："
            + "；".join(collected.get("rx_top_rules", [])[:3]) + "（图 3）。")
        cols = [c for c in ["rule", "support", "confidence", "lift", "count"] if c in rules.columns]
        d.table("表 6 关联规则（按置信度/提升度）", rules[cols].head(10))
    if comm is not None and not comm.empty and {"community", "herb"}.issubset(comm.columns):
        cpos = comm[comm["community"] > 0]
        if not cpos.empty:
            grp = cpos.groupby("community")["herb"].apply(list).sort_values(key=lambda s: s.str.len(), ascending=False)
            lines = [f"核心药组 {int(cid)}：{'、'.join(hs)}" for cid, hs in grp.head(3).items()]
            d.p(f"Louvain 社团共识别核心药组 {counts.get('n_communities', len(grp))} 个，其中主要药组为：" + "；".join(lines) + "。")
    if fclu is not None and not fclu.empty and "cluster" in fclu.columns:
        d.p(
            f"按 Jaccard 相似度进行层次聚类，共得到类方簇 {counts.get('n_formula_clusters', fclu['cluster'].nunique())} 个"
            "（图 6、图 7）。"
        )
        cols = [c for c in ["formula_id", "formula_name", "n_herbs", "cluster", "nearest_formula", "nearest_similarity"] if c in fclu.columns]
        d.table("表 7 方剂聚类与最相似方（前 15）", fclu[cols].head(15))
    if attrs is not None and not attrs.empty and counts.get("n_attr_herbs", 0) > 0:
        d.p(f"性味归经匹配到 {counts.get('n_attr_herbs')} 味药物，分布见图 5；具体性味归经见 tables/herb_attributes.csv。")
    if dose is not None and not dose.empty and counts.get("n_dose_herbs", 0) > 0:
        d.p(f"共 {counts.get('n_dose_herbs')} 味药物含可解析剂量，剂量统计见 tables/herb_dose.csv。")

    fdir = rx_dir / "figures"
    if fdir.exists():
        for stem, cap in FIGURE_CAPTIONS.items():
            if not stem.startswith(("01_herb", "02_cooc", "03_assoc", "04_cluster", "05_herb", "06_formula", "07_formula")):
                continue
            for ext in (".png", ".pdf"):
                src = fdir / f"{stem}{ext}"
                if src.exists():
                    collected["figures"].append({"src": src, "stem": stem, "caption": cap, "ext": ext})
    if tables.exists():
        for name in ["herb_frequency.csv", "rules.csv", "communities.csv", "formula_clusters.csv", "herb_attributes.csv", "herb_dose.csv", "herb_pmi.csv"]:
            p = tables / name
            if p.exists():
                collected["tables"].append({"src": p, "prefix": "rx_"})
    return man


def _dock_section(d: _Doc, dock_dir: Path, collected: Dict) -> Optional[pd.DataFrame]:
    csv_path = dock_dir / "analysis" / "docking_results.csv"
    if not csv_path.exists():
        cand = list(dock_dir.glob("**/analysis/docking_results.csv"))
        if not cand:
            return None
        csv_path = cand[0]
    df = _read_csv(csv_path)
    if df is None or df.empty:
        return None
    ok = df[df["status"].astype(str).str.lower() == "ok"] if "status" in df.columns else df
    ok = ok.sort_values("best_affinity_kcal_mol") if "best_affinity_kcal_mol" in ok.columns else ok
    collected["dock_best"] = ok

    d.h("4 分子对接验证", 2)
    _box_txt = "对接盒子中心为原共晶配体坐标，尺寸 18×18×18 Å"
    try:
        _setup = _read_csv(dock_dir / "docking_setup.csv")
        if _setup is not None and not _setup.empty and {"size_x", "size_y", "size_z"} <= set(_setup.columns):
            _sizes = _setup[["size_x", "size_y", "size_z"]].astype(float)
            _lo = "×".join(f"{int(round(v))}" for v in _sizes.min().tolist())
            _hi = "×".join(f"{int(round(v))}" for v in _sizes.max().tolist())
            _box_txt = (f"对接盒子以原共晶配体坐标为中心、按配体外扩自动确定（最小 18 Å），"
                        f"实际尺寸范围 {_lo}–{_hi} Å（逐对参数见 docking_setup.csv）")
    except Exception:  # noqa: BLE001
        pass
    d.p(
        "采用 AutoDock Vina 进行分子对接以初步验证核心成分与核心靶点的结合能力。"
        "受体自 RCSB PDB 下载（优先高分辨率结构，去除水分子与共晶配体，保留标准氨基酸残基），"
        f"配体由 PubChem 获取 3D 构象并加氢；{_box_txt}。"
        "以最低结合能评价结合亲和力：≤ −5.0 kcal/mol 提示有一定结合活性，≤ −7.0 kcal/mol 提示较强结合"
        "（均为经验阈值，需体外实验验证，不能仅凭对接分值下结论）。"
    )
    if ok is not None and not ok.empty:
        ok = ok.head(15)
        ok = ok.copy()
        d.p(
            f"共完成 {len(df)} 组对接，成功 {len(ok)} 组（见下表及对接热图）。"
            + (f"结合能最低的一组为 {ok.iloc[0]['gene']}–{ok.iloc[0]['compound']}"
               f"（{_fmt(ok.iloc[0]['best_affinity_kcal_mol'])} kcal/mol），"
               f"其接触残基包括 {ok.iloc[0].get('contact_residues', '—')}。" if len(ok) else "")
        )
        cols = [c for c in ["gene", "compound", "pdb_id", "best_affinity_kcal_mol", "hbond_residues", "hydrophobic_residues", "contact_residues"] if c in ok.columns]
        d.table("分子对接结果（按结合能排序）", ok[cols])
    rd_csv = csv_path.parent / "redock_validation.csv"
    if rd_csv.exists():
        _rd = _read_csv(rd_csv)
        if _rd is not None and not _rd.empty:
            _run = _rd[_rd["status"].astype(str).str.lower() != "not_run"] if "status" in _rd.columns else _rd.iloc[0:0]
            _pass = _run[_run["status"].astype(str).str.lower() == "pass"] if not _run.empty else _run
            if not _run.empty:
                d.p(
                    f"为验证对接流程可靠性，将原共晶配体放回同一盒子重新对接（re-docking）："
                    f"{len(_run)} 个受体中 {len(_pass)} 个的最优构象与共晶配体 RMSD ≤ 2.0 Å。"
                    + ("重对接通过的受体，其对接构象具有较高可信度。" if len(_pass) else
                       "重对接未通过（RMSD > 2.0 Å），提示盒子、质子化或受体准备可能存在问题，对接结果仅作探索性参考。")
                )
            else:
                d.p("局限：当前仅准备了共晶配体重对接输入，尚未实际运行阳性对照验证；对接结果应视为探索性提示。")
            collected["tables"].append({"src": rd_csv, "prefix": "redock_"})
    fig = csv_path.parent / "affinity_heatmap.png"
    if fig.exists():
        collected["figures"].append({"src": fig, "stem": "affinity_heatmap", "caption": FIGURE_CAPTIONS["affinity_heatmap"], "ext": ".png"})
    pdf = csv_path.parent / "affinity_heatmap.pdf"
    if pdf.exists():
        collected["figures"].append({"src": pdf, "stem": "affinity_heatmap", "caption": FIGURE_CAPTIONS["affinity_heatmap"], "ext": ".pdf"})
    collected["tables"].append({"src": csv_path, "prefix": "dock_"})
    return df


# --------------------------------------------------------------------------- #
# 主入口
# --------------------------------------------------------------------------- #
def _pick_cn_keywords(dis_cn: str, has_np: bool, has_rx: bool, has_dock: bool) -> tuple:
    en = (["network pharmacology"] if has_np else []) + ["traditional Chinese medicine"]
    cn = (["网络药理学"] if has_np else []) + ["中医药"]
    if has_rx:
        en.append("prescription data mining"); cn.append("处方数据挖掘")
    if has_dock:
        en.append("molecular docking"); cn.append("分子对接")
    if dis_cn:
        en.append("靶点预测"); cn.append(dis_cn)
    return en[:6], cn[:6]


def build_submission_skeleton(out: Path, *, title: str, author: Optional[str],
                              np_man: Optional[dict], rx_man: Optional[dict],
                              dock_df, n_figures: int, n_tables: int,
                              target_journal: Optional[str] = None, collected: Optional[dict] = None) -> Dict:
    """生成《投稿稿骨架.md/.docx》：题名页、Highlights、英文/中文结构式摘要、关键词、Declarations 模板。

    所有结果数字均取自本次实际运行输出；未计算的步骤不写数值；作者/单位/基金/伦理号等一律留
    「【作者补全】」占位，绝不编造。英文摘要措辞采用"computational prediction / may / suggest"，避免把
    预测写成疗效结论。
    """
    from .disease_names import full_display as _full_display
    np_c = (np_man or {}).get("counts", {})
    np_p = (np_man or {}).get("params", {})
    rx_c = (rx_man or {}).get("counts", {})
    rx_p = (rx_man or {}).get("params", {})
    dres = (np_man or {}).get("disease_resolution") or {}
    disease_cn = str(dres.get("name_cn") or np_p.get("disease") or (np_man or {}).get("disease") or "").strip()
    disease_en = str(dres.get("resolved_name") or np_p.get("disease") or "").strip()
    dis_disp = _full_display(disease_cn or disease_en) if (disease_cn or disease_en) else ""
    dis_en = dis_disp if re.search(r"[A-Za-z]{4,}", dis_disp) else (disease_en or "the target disease")
    herbs = list((np_man or {}).get("herbs") or [])
    herbs_cn = "、".join(str(x) for x in herbs) if herbs else "the studied herbs"
    src_names = [str(s.get("source", "")).strip() for s in ((np_man or {}).get("data_sources") or []) if s.get("source")]
    src_txt_en = ", ".join(dict.fromkeys(src_names)) if src_names else "public databases"
    has_np = bool(np_man)
    has_rx = bool(rx_man)
    col = collected or {}
    dock_ok = None
    if dock_df is not None and getattr(dock_df, "empty", True) is False:
        try:
            ok = dock_df[dock_df["status"].astype(str).str.lower() == "ok"].dropna(subset=["best_affinity_kcal_mol"])
            if not ok.empty:
                dock_ok = ok.sort_values("best_affinity_kcal_mol").iloc[0]
        except Exception:  # noqa: BLE001
            dock_ok = None
    has_dock = dock_ok is not None

    d = _Doc()
    d.h("投稿稿骨架（SCI / 中文核心投稿用 · 由真实结果自动汇总，占位项需作者补全）", 1)
    d.p(f"生成：灵素 Lingshu v{VERSION} · 目标期刊：{target_journal or '【作者填写目标期刊】'} · "
        f"图 {n_figures} 张 · 表 {n_tables} 个 · 所有数字来自本次运行输出（run_manifest.json），未计算的步骤不出现数值。")

    # 1 题名页
    d.h("1 Title page（题名页）", 2)
    d.p(f"Title (EN): 【作者补全英文题名，不超过 25 词；建议包含研究对象与疾病名】")
    d.p(f"Title (CN): {title}")
    d.p(f"Authors: {author or '【作者姓名与顺序】'}；Affiliations: 【单位、城市、邮编、国家】；"
        f"Corresponding author: 【姓名、邮箱、ORCID】")
    d.p(f"Running title: 【≤ 50 字符】 · Word count: 【投稿系统填写】 · Figures: {n_figures} · Tables: {n_tables}")

    # 2 Highlights
    d.h("2 Highlights（3–5 条，每条 ≤ 85 字符；按真实结果生成，可再润色）", 2)
    hl: List[str] = []
    if has_np and herbs:
        hl.append(f"{herbs_cn} yielded {np_c.get('n_compounds', 0)} active compounds and "
                  f"{np_c.get('n_shared', 0)} targets shared with {disease_cn or disease_en}.")
    if has_np and np_c.get("n_ppi_nodes"):
        hub_txt = "、".join((col.get("np_top_hubs") or [])[:3])
        hl.append(f"PPI network ({np_c.get('n_ppi_nodes')} nodes, {np_c.get('n_ppi_edges')} edges) highlighted "
                  f"{np_c.get('n_modules', 0)} MCODE module(s).")
    if has_np and np_c.get("n_kegg_sig"):
        hl.append(f"Enrichment analysis identified {np_c.get('n_go_sig', 0)} GO terms and {np_c.get('n_kegg_sig')} KEGG pathways.")
    if has_rx and rx_c.get("n_formulas"):
        hl.append(f"Data mining of {rx_c.get('n_formulas')} prescriptions revealed {rx_c.get('n_rules', 0)} association rules.")
    if has_dock:
        hl.append(f"Docking gave a lowest binding energy of {float(dock_ok['best_affinity_kcal_mol']):.2f} kcal/mol "
                  f"for {dock_ok.get('gene', '')}-{dock_ok.get('compound', '')}.")
    if not hl:
        hl.append("【无可用结果：请先运行 lingshu np/study 后再生成投稿骨架】")
    d.bullets(hl[:5])
    d.p("中文要点（供中文核心期刊使用）：" + "；".join(
        [x for x in [
            (f"共筛选得到 {np_c.get('n_compounds', 0)} 个活性成分，与疾病共有靶点 {np_c.get('n_shared', 0)} 个" if has_np else ""),
            (f"PPI 网络 {np_c.get('n_ppi_nodes', 0)} 个节点、{np_c.get('n_ppi_edges', 0)} 条边，识别 {np_c.get('n_modules', 0)} 个 MCODE 模块" if has_np and np_c.get("n_ppi_nodes") else ""),
            (f"富集得到显著 GO 条目 {np_c.get('n_go_sig', 0)} 个、KEGG 通路 {np_c.get('n_kegg_sig', 0)} 条" if has_np and np_c.get("n_kegg_sig") else ""),
            (f"处方数据挖掘纳入 {rx_c.get('n_formulas', 0)} 首方剂，获得关联规则 {rx_c.get('n_rules', 0)} 条" if has_rx and rx_c.get("n_formulas") else ""),
            (f"分子对接最优结合能 {float(dock_ok['best_affinity_kcal_mol']):.2f} kcal/mol（{dock_ok.get('gene', '')}–{dock_ok.get('compound', '')}）" if has_dock else ""),
        ] if x]) + "。")

    # 3 英文结构式摘要
    d.h("3 Structured Abstract (English)", 2)
    bg = "Background: 【To be completed by the authors: disease burden, clinical need and background of the herbal formula.】"
    obj = (f"Objective: To explore the potential mechanism of {herbs_cn} in the treatment of "
           f"{dis_en} using " + ("network pharmacology" if has_np else "")
           + (" and prescription data mining" if has_rx and has_np else ("prescription data mining" if has_rx else ""))
           + (" combined with molecular docking" if has_dock else "") + ".")
    if has_np:
        meth = (f"Methods: Active compounds and targets of {herbs_cn} were retrieved from {src_txt_en}; "
                f"compounds were screened by oral bioavailability (OB >= {np_p.get('ob', 30):g}%)"
                + (" and drug-likeness (DL >= {dl:g})".format(dl=np_p.get("dl", 0.18))
                   if (np_man or {}).get("dl_available", True) else " (no DL field was available in this data source, so no DL filter was applied)")
                + f". Disease-related targets of {dis_disp or dis_en} were retrieved from "
                  f"{(np_man or {}).get('disease_source', 'Open Targets Platform')} (top {np_p.get('disease_max_targets', 1200)} targets). "
                + f"A protein-protein interaction (PPI) network was constructed in STRING (confidence >= "
                  f"{float(np_p.get('ppi_score', 400))/1000:.2f}) and hub genes were ranked by {str(np_p.get('hub_method', 'mcc')).upper()} "
                  f"topology metrics (top {np_p.get('hub_top_n', 10)}); MCODE was used for module detection. "
                + "GO and KEGG enrichment analyses used the hypergeometric test with Benjamini-Hochberg correction "
                  f"(q <= {np_p.get('fdr', 0.05):g})."
                + (" Molecular docking (AutoDock Vina) was performed for the top hub genes and compounds." if has_dock else ""))
        res = (f"Results: A total of {np_c.get('n_compounds', 0)} active compounds, {np_c.get('n_target_genes', 0)} compound targets, "
               f"{np_c.get('n_disease_targets', 0)} disease targets and {np_c.get('n_shared', 0)} shared targets were obtained. "
               f"The PPI network contained {np_c.get('n_ppi_nodes', 0)} nodes and {np_c.get('n_ppi_edges', 0)} edges, "
               f"with {np_c.get('n_modules', 0)} MCODE modules. "
               + (f"Enrichment analysis yielded {np_c.get('n_go_sig', 0)} significant GO terms and {np_c.get('n_kegg_sig', 0)} KEGG pathways"
                  + ("; top pathways included " + ", ".join((col.get("np_top_kegg") or [])[:3]) if col.get("np_top_kegg") else "")
                  + ". " if np_c.get("n_kegg_sig") else "")
               + (f"Molecular docking showed the lowest binding energy of {float(dock_ok['best_affinity_kcal_mol']):.2f} kcal/mol "
                  f"between {dock_ok.get('gene', '')} and {dock_ok.get('compound', '')} "
                  f"(PDB ID {dock_ok.get('pdb_id', '—')})." if has_dock else ""))
    elif has_rx:
        meth = (f"Methods: Data mining was performed on {rx_c.get('n_formulas', 0)} prescriptions involving "
                f"{rx_c.get('n_herbs', 0)} herbs. Association rules were mined by Apriori "
                f"(support >= {rx_p.get('min_support', 0):.0%}, confidence >= {rx_p.get('min_confidence', 0):.0%}), "
                "with co-occurrence network analysis, hierarchical clustering and Louvain community detection.")
        res = (f"Results: {rx_c.get('n_formulas', 0)} prescriptions and {rx_c.get('n_herbs', 0)} herbs were included; "
               f"{rx_c.get('n_rules', 0)} association rules and {rx_c.get('n_edges', 0)} co-occurrence edges were obtained.")
    else:
        meth = "Methods: 【To be completed by the authors.】"
        res = "Results: 【To be completed by the authors.】"
    conc = ("Conclusion: Computational prediction suggests that the active compounds of "
            + (herbs_cn if herbs else "the studied herbs")
            + (f" may act on {dis_disp or dis_en}" if (has_np or has_rx) else "")
            + " through multiple targets and pathways; these findings are hypothesis-generating and require "
              "experimental validation. 【作者补全：结合研究背景的 1 句结论，不要写成临床疗效结论】")
    for para in (bg, obj, meth, res, conc):
        d.p(para)
    d.p("Keywords (suggested, to be confirmed): " + "; ".join(_pick_cn_keywords(disease_en, has_np, has_rx, has_dock)[0]) + ".")

    # 4 中文结构式摘要
    d.h("4 中文结构式摘要（中文核心期刊/学位论文用）", 2)
    d.p("目的：【作者补全 1–2 句研究背景与目的】")
    if has_np:
        d.p(f"方法：通过 {src_txt_en} 检索{herbs_cn}的活性成分与靶点，按 OB ≥ {np_p.get('ob', 30):g}%"
            + ("、DL ≥ {dl:g}".format(dl=np_p.get("dl", 0.18)) if (np_man or {}).get("dl_available", True) else "（该数据源无 DL 字段，未施加 DL 筛选）")
            + f" 筛选；从 {(np_man or {}).get('disease_source', 'Open Targets Platform')} 获取「{dis_disp or dis_en}」相关靶点（前 {np_p.get('disease_max_targets', 1200)} 个）；"
            f"STRING 构建 PPI 网络（置信度 {float(np_p.get('ppi_score', 400))/1000:.2f}），{str(np_p.get('hub_method', 'mcc')).upper()} 拓扑排序取前 {np_p.get('hub_top_n', 10)} 位为枢纽基因；"
            f"GO/KEGG 超几何检验 + BH 校正（q ≤ {np_p.get('fdr', 0.05):g}）。"
            + ("分子对接采用 AutoDock Vina。" if has_dock else ""))
        d.p(f"结果：获得活性成分 {np_c.get('n_compounds', 0)} 个、成分靶点 {np_c.get('n_target_genes', 0)} 个、疾病靶点 {np_c.get('n_disease_targets', 0)} 个、"
            f"共同靶点 {np_c.get('n_shared', 0)} 个；PPI 网络 {np_c.get('n_ppi_nodes', 0)} 个节点、{np_c.get('n_ppi_edges', 0)} 条边，MCODE 模块 {np_c.get('n_modules', 0)} 个；"
            f"显著 GO 条目 {np_c.get('n_go_sig', 0)} 个、KEGG 通路 {np_c.get('n_kegg_sig', 0)} 条。"
            + (f"分子对接最优结合能为 {float(dock_ok['best_affinity_kcal_mol']):.2f} kcal/mol（{dock_ok.get('gene', '')}–{dock_ok.get('compound', '')}）。" if has_dock else ""))
    elif has_rx:
        d.p(f"方法：纳入 {rx_c.get('n_formulas', 0)} 首方剂进行数据挖掘，Apriori 关联规则（支持度 ≥ {rx_p.get('min_support', 0):.0%}、置信度 ≥ {rx_p.get('min_confidence', 0):.0%}）、"
            f"共现网络、层次聚类与 Louvain 社团分析。")
        d.p(f"结果：涉及药物 {rx_c.get('n_herbs', 0)} 味，获得关联规则 {rx_c.get('n_rules', 0)} 条、共现边 {rx_c.get('n_edges', 0)} 条。")
    else:
        d.p("方法/结果：【作者补全】")
    d.p("结论：本研究结果均为基于公开数据的计算预测，需进一步实验验证；【作者补全结论，避免写成临床疗效结论】。")
    d.p("关键词（建议，作者确认）：" + "；".join(_pick_cn_keywords(disease_cn, has_np, has_rx, has_dock)[1]) + "。")

    # 5 Declarations
    d.h("5 Declarations（投稿系统必备声明，模板待作者确认）", 2)
    d.bullets([
        "Ethics approval and consent to participate: 【本研究为公开数据库/文献数据挖掘，如不涉及人体或动物实验，请按目标期刊模板写明“Not applicable”；若涉及人体数据，必须填写伦理批件号与知情同意】",
        "Data availability statement: 本研究数据来自 " + src_txt_en + "；分析结果、参数、数据来源与版本记录见 run_manifest.json，图表见 figures/ 与 tables/；请按目标期刊要求归档或写入数据可用性声明。",
        f"Code availability: 灵素 Lingshu v{VERSION}（开源，Lingshu Non-Commercial License 1.0，非商业使用；https://github.com/schvinkk/kk-lingshu）。",
        "Funding: 【作者补全基金名称与编号，无则写 None】",
        "Conflict of interest: 【作者声明，通常写 None】",
        "Author contributions: 【按 CRediT 填写，如 Conceptualization/Data curation/Formal analysis/Writing】",
        "Acknowledgements: 【致谢】",
        f"Use of AI: The authors used Lingshu (v{VERSION}) for deterministic data processing and drafting assistance; the authors verified all results and take full responsibility for the final manuscript. 【按目标期刊 AI 使用政策调整措辞】",
        "Reporting guideline: 网络药理学部分对照《网络药理学评价方法指南》SCM 0061—2021（见 np/合规自检.md）；若为临床研究请按目标期刊要求附 STROBE/CONSORT 等清单。",
    ])

    # 6 Cover letter 要点
    d.h("6 Cover letter 要点（投稿信，占位待作者补全）", 2)
    cl = []
    if has_np:
        cl.append(f"We report a network pharmacology analysis of {herbs_cn} for {dis_disp or dis_en}, "
                  f"identifying {np_c.get('n_shared', 0)} shared targets and {np_c.get('n_kegg_sig', 0)} significant KEGG pathways.")
    if has_rx:
        cl.append(f"Prescription data mining of {rx_c.get('n_formulas', 0)} prescriptions revealed {rx_c.get('n_rules', 0)} association rules.")
    if has_dock:
        cl.append(f"Molecular docking supports potential binding (lowest binding energy {float(dock_ok['best_affinity_kcal_mol']):.2f} kcal/mol, hypothesis-generating).")
    cl.append("【作者补全：研究创新点、与该刊读者群的契合度、伦理与数据可用性、推荐审稿人 3–5 位】")
    d.bullets(cl)

    md_path = out / "投稿稿骨架.md"
    md_path.write_text(d.to_markdown(), "utf-8")
    docx_path = out / "投稿稿骨架.docx"
    docx_ok = d.to_docx(docx_path, "投稿稿骨架")
    return {"md": str(md_path), "docx": str(docx_path) if docx_ok else None,
            "has_dock": has_dock, "n_highlights": len(hl[:5])}


def build_manuscript(
    np_dir: Optional[str | Path] = None,
    rx_dir: Optional[str | Path] = None,
    dock_dir: Optional[str | Path] = None,
    out_dir: str | Path = "./manuscript",
    title: Optional[str] = None,
    author: Optional[str] = None,
    outline: Optional[str | Path] = None,
    examples: Optional[Sequence[str | Path]] = None,
    refs: Optional[str | Path] = None,
    refs_text: Optional[str | Path] = None,
    refs_offline: bool = False,
    target_journal: Optional[str] = None,
) -> Dict:
    np_dir = Path(np_dir) if np_dir else None
    rx_dir = Path(rx_dir) if rx_dir else None
    dock_dir = Path(dock_dir) if dock_dir else None
    outline_path = Path(outline) if outline else None
    example_paths = [Path(x) for x in (examples or [])]
    if np_dir is None and rx_dir is None and dock_dir is None:
        raise ValueError("至少提供 --np / --rx / --dock 之一")
    if np_dir is not None and not np_dir.exists():
        raise FileNotFoundError(f"目录不存在：{np_dir}")
    if rx_dir is not None and not rx_dir.exists():
        raise FileNotFoundError(f"目录不存在：{rx_dir}")
    if dock_dir is not None and not dock_dir.exists():
        raise FileNotFoundError(f"目录不存在：{dock_dir}")
    if outline_path is not None and not outline_path.exists():
        raise FileNotFoundError(f"大纲文件不存在：{outline_path}")
    for _ex in example_paths:
        if not _ex.exists():
            raise FileNotFoundError(f"参考例文不存在：{_ex}")

    collected: Dict = {"figures": [], "tables": []}
    d = _Doc()
    d.h("论文素材包（草稿）", 1)
    d.p(
        f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}；由 灵素 Lingshu v{VERSION} 自动汇总。"
        "本文件为论文写作素材：方法学段落、结果数字与表格均取自实际运行输出，可直接改写；"
        "标注「写作提示」的部分需要作者结合文献自行完成。"
        "图号按素材包顺序自动编排（正文中按模块提到的小图号请以文末图表清单为准重排）。"
    )

    np_man = _np_section(d, np_dir, collected) if np_dir else None
    rx_man = _rx_section(d, rx_dir, collected) if rx_dir else None
    dock_df = _dock_section(d, dock_dir, collected) if dock_dir else None

    # -------- 讨论要点（基于真实结果给写作提示） --------
    d.h("5 讨论要点（写作提示）", 2)
    tips: List[str] = []
    if collected.get("np_top_hubs"):
        tips.append("核心靶点 " + "、".join(collected["np_top_hubs"]) + " 在疾病发生发展中的作用，建议结合文献逐一讨论其已知功能与本研究结果的吻合之处。")
    if collected.get("np_top_kegg"):
        tips.append("富集最显著的通路（" + "；".join(collected["np_top_kegg"]) + "）可作为机制解释的主线；注意说明富集结果反映的是统计学关联，尚需实验验证。")
    if collected.get("np_top_hubs") and dock_df is not None:
        tips.append("将分子对接结果与 PPI 网络枢纽基因对应：结合能越负、结合残基越多，说明成分-靶点结合越稳定；应说明对接仅为计算机模拟，不能替代实验。")
    if collected.get("rx_top_herbs") and np_man:
        tips.append("处方分析得到的高频药物/核心药对（" + "、".join(collected["rx_top_herbs"][:3]) + "）与网络药理学的活性成分可互相印证，体现「数据挖掘 → 机制预测 → 对接验证」的研究思路。")
    if collected.get("rx_top_rules"):
        tips.append("关联规则（如 " + "；".join(collected["rx_top_rules"]) + "）可用于讨论配伍规律与君臣佐使。")
    tips.append("局限性：网络药理学预测依赖数据库收录程度与阈值选择，存在假阳性；建议在讨论中说明敏感性分析结果（见 np sensitivity）与数据库版本。")
    d.bullets(tips)

    # -------- 图表清单 --------
    d.h("6 图表清单", 2)
    # 按模块分组编号：网络药理学图 1-9，处方图 1-7，对接图 9
    fig_no = 1
    fig_manifest = []
    for f in collected["figures"]:
        if f["ext"] != ".png":
            continue
        caption = f"图 {fig_no}　{f['caption']}"
        d.p(caption)
        fig_manifest.append({"file": f"figures/图{fig_no}_{f['caption']}.png", "caption": caption, "source": str(f["src"])})
        fig_no += 1
    tbl_no = 1
    tbl_manifest = []
    for t in collected["tables"]:
        name = f"{t['prefix']}{t['src'].name}"
        d.p(f"附表 {tbl_no}　{name}")
        tbl_manifest.append({"file": f"tables/{name}", "caption": f"附表 {tbl_no}　{name}", "source": str(t["src"])})
        tbl_no += 1

    # -------- 参考文献 --------
    d.h("7 参考文献（方法学引用，GB/T 7714）", 2)
    used_keys = []
    if np_man:
        used_keys += ["szklarczyk2023string", "ochoa2023opentargets", "ashburner2000go", "kanehisa2000kegg", "chen2013enrichr", "benjamini1995fdr", "chin2014cytohubba", "bader2003mcode", "shannon2003cytoscape", "xu2012ob", "ru2014tcmsp"]
    if rx_man:
        used_keys += ["blondel2008louvain", "agrawal1994apriori", "jaccard1912"]
    if dock_df is not None:
        used_keys += ["trott2010vina", "eberhardt2021vina12"]
    ref_by_key = {r["key"]: r for r in REFERENCES}
    for i, k in enumerate(dict.fromkeys(used_keys), start=1):
        d.p(f"[{i}] {ref_by_key[k]['gb']}")

    # -------- 参考文献核验（作者提供的参考文献；可选） --------
    refs_run = None
    refs_files: Dict[str, str] = {}
    if refs:
        from .refs.pipeline import run_refs
        from .refs.report import save_all as refs_save_all
        refs_run = run_refs(refs, text_path=refs_text, offline=refs_offline)
        refs_files = refs_save_all(refs_run, Path(out_dir) / "refs")
        s = refs_run["summary"]
        d.h("8 参考文献核验（作者提供的参考文献）", 2)
        d.p(f"共 {s['n_refs']} 条；已核实 {s['counts']['verified']}，疑似吻合（需人工复核）{s['counts']['probable']}，"
            f"DOI 与标题不符 {s['counts']['mismatch']}，DOI 查无此号 {s['counts']['doi_not_found']}，"
            f"未检索到 {s['counts']['not_found']}，缺标题 {s['counts']['missing_title']}，"
            f"网络失败 {s['counts']['network_error']}，未核验 {s['counts']['not_checked_offline']}。")
        if refs_run.get("citation_check"):
            c = refs_run["citation_check"]
            d.p(f"文内引用编号：正文引用 {c['n_citation_marks']} 处；引用了但文献表里没有：{c['cited_not_listed'] or '无'}；表中有但正文未引：{c['listed_not_cited'] or '无'}。")
        bad = [r for r in refs_run["results"] if r["status"] in ("mismatch", "doi_not_found", "not_found", "missing_title", "network_error")]
        if bad:
            d.p("需作者处理：" + "；".join(f"[{r['index']}] {r['status_cn']}" for r in bad[:20]))
        d.p("逐条判定见 refs/refs报告.docx 与 refs/refs结果.xlsx；本工具只核验、不补写、不生成文献；未检索到不等于不存在（中文文献请到 CNKI/万方/维普核对）；网络失败/离线标为未核验。")

    # -------- 写文件 --------
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "figures").mkdir(exist_ok=True)
    (out / "tables").mkdir(exist_ok=True)

    main_title = title or "中药网络药理学与处方数据挖掘研究"
    md = d.to_markdown()
    md_path = out / "论文素材包.md"
    md_path.write_text(md, "utf-8")
    try:
        from .provenance import stamp_file
        stamp_file(md_path)
    except Exception:  # noqa: BLE001
        pass

    docx_path = out / "论文素材包.docx"
    docx_ok = d.to_docx(docx_path, main_title)

    # references.bib
    _bib_text = "\n\n".join(ref_by_key[k]["bib"] for k in dict.fromkeys(used_keys)) + "\n"
    (out / "references.bib").write_text(_bib_text, "utf-8")
    # 参考文献多格式导出（GB/T 7714 / Vancouver / APA 7 / AMA 11）
    styles_md_path = out / "参考文献_多格式.md"
    try:
        styles_md_path.write_text(styles_to_markdown(_bib_text), "utf-8")
        from .provenance import stamp_file as _stamp
        _stamp(styles_md_path)
    except Exception:  # noqa: BLE001
        pass

    # 论文写作工作包（事实台账 / 用户大纲 / 例文结构 / 文献核验清单 / 写作规则）
    from .writing import write_writing_pack

    writing_info = write_writing_pack(
        out_dir=out,
        np_dir=np_dir,
        rx_dir=rx_dir,
        dock_dir=dock_dir,
        outline_path=outline_path,
        example_paths=example_paths,
        target_journal=target_journal,
        title=main_title,
        author=author,
        internal_refs=[{"key": k, "citation": ref_by_key[k]["gb"]} for k in dict.fromkeys(used_keys)],
    )

    # 把用户参考文献核验结果并入《文献核验清单.csv》（内置方法学引用 R01… 之后追加 U01…）
    if refs_run is not None:
        try:
            rcp = Path(writing_info["references_check_csv"])
            base = pd.read_csv(rcp, dtype=str).fillna("")
            add_rows = []
            for j, r in enumerate(refs_run["results"], start=1):
                bm = r.get("best_match") or {}
                notes = "；".join(x for x in [r.get("note", ""), "；".join(r.get("issues") or []),
                                               (f"Crossref 命中 DOI：{bm.get('doi')}" if bm.get("doi") else "")] if x)
                add_rows.append({"ref_id": f"U{j:02d}", "citation_key": r.get("doi") or bm.get("doi") or f"seq{r['index']}",
                                 "citation": r.get("raw", ""), "source": f"用户参考文献（{Path(refs).name}）",
                                 "verification_status": f"{r['status_cn']} [{r['status']}]", "notes": notes})
            pd.concat([base, pd.DataFrame(add_rows, columns=list(base.columns))], ignore_index=True).to_csv(
                rcp, index=False, encoding="utf-8-sig")
        except Exception:
            pass

    # 复制图（png+pdf）与表
    for i, (f, m) in enumerate(zip([x for x in collected["figures"] if x["ext"] == ".png"], fig_manifest), start=1):
        dst = out / f"figures/图{i}_{f['caption']}.png".replace("/", "／") if False else out / "figures" / f"图{i}_{f['caption']}.png"
        # 文件名中避免路径分隔符
        dst = out / "figures" / (f"图{i}_" + f["caption"].replace("/", "／") + ".png")
        shutil.copy2(f["src"], dst)
        m["file"] = str(dst.relative_to(out))
        pdf_src = f["src"].with_suffix(".pdf")
        if pdf_src.exists():
            shutil.copy2(pdf_src, dst.with_suffix(".pdf"))
    for i, t in enumerate(collected["tables"], start=1):
        dst = out / "tables" / f"{t['prefix']}{t['src'].name}"
        shutil.copy2(t["src"], dst)
        tbl_manifest[i - 1]["file"] = str(dst.relative_to(out))

    # -------- 投稿稿骨架（题名页/Highlights/中英文结构式摘要/关键词/Declarations） --------
    submit_info: Dict = {}
    try:
        submit_info = build_submission_skeleton(
            out, title=main_title, author=author, np_man=np_man, rx_man=rx_man,
            dock_df=dock_df, n_figures=len(fig_manifest), n_tables=len(tbl_manifest),
            target_journal=target_journal, collected=collected,
        )
    except Exception as exc:  # noqa: BLE001
        submit_info = {"error": str(exc)}

    manifest = {
        "tool": "lingshu",
        "version": VERSION,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "inputs": {
            "np": str(np_dir) if np_dir else None,
            "rx": str(rx_dir) if rx_dir else None,
            "dock": str(dock_dir) if dock_dir else None,
            "outline": str(outline_path) if outline_path else None,
            "examples": [str(x) for x in example_paths],
            "target_journal": target_journal,
            "refs": str(refs) if refs else None,
            "refs_text": str(refs_text) if refs_text else None,
            "refs_offline": bool(refs_offline),
        },
        "outputs": {
            "markdown": str(md_path),
            "docx": str(docx_path) if docx_ok else None,
            "bibtex": str(out / "references.bib"),
            "refs_styles_md": str(styles_md_path) if styles_md_path.exists() else None,
            "figures": fig_manifest,
            "tables": tbl_manifest,
            "writing_pack_md": str(writing_info["writing_pack_md"]),
            "writing_pack_docx": str(writing_info["writing_pack_docx"]) if writing_info.get("writing_pack_docx") else None,
            "facts_csv": str(writing_info["facts_csv"]),
            "materials_csv": str(writing_info["materials_csv"]),
            "references_check_csv": str(writing_info["references_check_csv"]),
            "claim_map_template_csv": str(writing_info["claim_map_template_csv"]),
            "refs_dir": str(Path(out_dir) / "refs") if refs_run is not None else None,
            "refs_report_html": refs_files.get("html") if refs_run is not None else None,
            "refs_report_docx": refs_files.get("docx") if refs_run is not None else None,
            "refs_excel": refs_files.get("xlsx") if refs_run is not None else None,
            "submission_skeleton_md": submit_info.get("md"),
            "submission_skeleton_docx": submit_info.get("docx"),
        },
        "refs_summary": (refs_run.get("summary") if refs_run is not None else None),
        "n_figures": len(fig_manifest),
        "n_tables": len(tbl_manifest),
        "n_facts": writing_info.get("n_facts", 0),
        "n_materials": writing_info.get("n_materials", 0),
        "refs_dir": str(Path(out_dir) / "refs") if refs_run is not None else None,
        "refs_summary": refs_run.get("summary") if refs_run is not None else None,
        "refs_files": refs_files or None,
        "submission_skeleton_md": submit_info.get("md"),
        "submission_skeleton_docx": submit_info.get("docx"),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), "utf-8")
    return {
        "out": out,
        "markdown": md_path,
        "docx": docx_path if docx_ok else None,
        "bibtex": out / "references.bib",
        "refs_styles_md": styles_md_path if styles_md_path.exists() else None,
        "manifest": out / "manifest.json",
        "n_figures": len(fig_manifest),
        "n_tables": len(tbl_manifest),
        "writing_pack_md": writing_info["writing_pack_md"],
        "writing_pack_docx": writing_info.get("writing_pack_docx"),
        "facts_csv": writing_info["facts_csv"],
        "materials_csv": writing_info["materials_csv"],
        "references_check_csv": writing_info["references_check_csv"],
        "claim_map_template_csv": writing_info["claim_map_template_csv"],
        "n_facts": writing_info.get("n_facts", 0),
        "n_materials": writing_info.get("n_materials", 0),
        "refs_dir": str(Path(out_dir) / "refs") if refs_run is not None else None,
        "refs_summary": refs_run.get("summary") if refs_run is not None else None,
        "refs_files": refs_files or None,
        "submission_skeleton_md": submit_info.get("md"),
        "submission_skeleton_docx": submit_info.get("docx"),
    }
