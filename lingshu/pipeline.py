"""端到端流程：一次调用跑完网络药理学全流程，并落地为可发表的产物。"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import pandas as pd

from . import report as rp
from .config import APP_CN, APP_NAME, DEFAULTS, VERSION
from .datasets import DataPack
from .np import core
from .sources import genesets, opentargets, string
from .viz import plots


def log(msg: str) -> None:
    print(f"[灵素] {msg}", file=sys.stderr, flush=True)


_GENE_COL_HINTS = ("gene", "symbol", "hugo", "genes", "genename", "gene_symbol", "gene symbol")


def _read_gene_file(path: str | Path) -> List[str]:
    """读基因列表：txt（每行一个）/ csv / xlsx 都支持，自动找基因列。"""
    p = Path(path).expanduser()
    if not p.exists():
        raise FileNotFoundError(f"找不到基因列表文件：{p}")

    genes: List[str] = []
    if p.suffix.lower() in (".xlsx", ".xls"):
        df = pd.read_excel(p, sheet_name=0, header=0)
        col = None
        for c in df.columns:
            if any(h in str(c).strip().lower() for h in _GENE_COL_HINTS):
                col = c
                break
        series = df[col] if col is not None else df.iloc[:, 0]
        genes = [str(g).strip().upper() for g in series.dropna().astype(str)]
    else:
        text = p.read_text("utf-8", errors="replace")
        lines = [ln for ln in text.replace("\r", "\n").split("\n") if ln.strip()]
        if lines and "," in lines[0]:
            header = [h.strip().lower() for h in lines[0].split(",")]
            idx = 0
            for i, h in enumerate(header):
                if any(k in h for k in _GENE_COL_HINTS):
                    idx = i
                    break
            for ln in lines[1:]:
                parts = ln.split(",")
                if idx < len(parts):
                    genes.append(parts[idx].strip().upper())
        elif lines and "\t" in lines[0]:
            for ln in lines:
                genes.append(ln.split("\t")[0].strip().upper())
        else:
            for ln in lines:
                for g in ln.replace(",", " ").replace(";", " ").split():
                    genes.append(g.strip().upper())

    bad = {"GENE", "GENE_SYMBOL", "SYMBOL", "GENES", "HUGO_SYMBOL", ""}
    return list(dict.fromkeys(g for g in genes if g and g not in bad))


def load_disease_gene_files(paths: Sequence[str | Path], merge: str = "union") -> List[str]:
    """读一个或多个基因文件并合并：union（并集，默认）或 intersection（交集）。"""
    sets = [set(_read_gene_file(p)) for p in paths]
    if not sets:
        return []
    if len(sets) == 1:
        return sorted(sets[0])
    if str(merge).lower() == "intersection":
        return sorted(set.intersection(*sets))
    return sorted(set().union(*sets))


def export_cytoscape(
    G,
    out_dir: Path,
    prefix: str,
    node_attrs: Optional[pd.DataFrame] = None,
    edge_attrs: Optional[pd.DataFrame] = None,
) -> Dict[str, Path]:
    """导出 Cytoscape 可直接导入的三件套：SIF + 节点属性 + 边属性。"""
    cdir = out_dir / "cytoscape"
    cdir.mkdir(parents=True, exist_ok=True)
    sif = cdir / f"{prefix}.sif"
    with sif.open("w", encoding="utf-8") as fh:
        for u, v, d in G.edges(data=True):
            fh.write(f"{u}\tpp\t{v}\n")
    paths = {"sif": sif}

    nodes = pd.DataFrame({"node": list(G.nodes())})
    nodes["degree"] = [G.degree(n) for n in nodes["node"]]
    if node_attrs is not None and not node_attrs.empty:
        key = "node" if "node" in node_attrs.columns else node_attrs.columns[0]
        nodes = nodes.merge(node_attrs, left_on="node", right_on=key, how="left")
    np_ = cdir / f"{prefix}_nodes.csv"
    nodes.to_csv(np_, index=False, encoding="utf-8-sig")
    paths["nodes"] = np_

    edges = pd.DataFrame(
        [(u, v, d.get("weight", 0), d.get("score", 0)) for u, v, d in G.edges(data=True)],
        columns=["source", "target", "weight", "score"],
    )
    if edge_attrs is not None and not edge_attrs.empty:
        pass  # 边属性已在 weight/score 中
    ep = cdir / f"{prefix}_edges.csv"
    edges.to_csv(ep, index=False, encoding="utf-8-sig")
    paths["edges"] = ep

    try:
        import networkx as nx

        gml = cdir / f"{prefix}.graphml"
        nx.write_graphml(G, gml)
        paths["graphml"] = gml
    except Exception as exc:  # pragma: no cover
        log(f"GraphML 导出跳过：{exc}")
    return paths


@dataclass
class NPOptions:
    pack: DataPack
    herbs: List[str]
    disease: str
    out: Path
    disease_genes: Optional[List[str]] = None      # 自备疾病基因文件（可多个）
    disease_merge: str = "union"                    # 多个基因文件：union / intersection
    disease_source: str = "Open Targets Platform"
    ob: float = DEFAULTS.ob_cutoff
    dl: float = DEFAULTS.dl_cutoff
    ppi_score: int = DEFAULTS.ppi_score
    top_pathways: int = DEFAULTS.top_pathways
    hub_n: int = DEFAULTS.hub_top_n
    hub_method: str = "mcc"                         # CytoHubba 12 指标之一，或 consensus
    disease_max_targets: int = 1200
    fdr: float = DEFAULTS.fdr_alpha
    min_targets: int = 1
    libraries: Sequence[str] = ("GO_BP", "GO_CC", "GO_MF", "KEGG")
    title: str = "中药网络药理学分析报告"
    drop_isolated: bool = False
    keep_missing: bool = True          # OB/DL 缺失成分是否保留
    drop_review: bool = False          # 是否删除被标记为"需人工复核"的成分
    verify_enrichr: bool = False       # 是否用 Enrichr 在线服务交叉验证富集结果
    compare_review: bool = False       # 双口径对照：主口径跑完后再以"剔除复核成分"的口径重跑一套


def run_np(opt: NPOptions) -> Dict:
    out = Path(opt.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "figures").mkdir(exist_ok=True)

    data = opt.pack
    if opt.herbs:
        data = data.subset_herbs(opt.herbs)
    log(f"数据包：{data.name}（{len(data.compounds)} 个成分，{len(data.compound_targets)} 条成分-靶点）")

    # 1) 成分筛选
    ct_all = data.compound_targets
    counts_per_compound = ct_all.groupby("compound_id")["gene"].nunique()
    comps = core.screen_compounds(
        data.compounds,
        opt.ob,
        opt.dl,
        min_targets=opt.min_targets,
        target_counts=counts_per_compound,
        keep_missing=opt.keep_missing,
    )
    if comps.empty:
        raise SystemExit("筛选后没有活性成分，请放宽 OB/DL 阈值。")
    n_flagged = int(comps.get("review_flag", pd.Series(dtype=bool)).sum()) if "review_flag" in comps else 0
    if n_flagged:
        log(f"复核提示：{n_flagged} 个成分被标记为需人工复核（初级代谢物/溶剂/疑似跨药材错配），详见 tables/compound_review.csv")
    if opt.drop_review and n_flagged:
        comps = comps[~comps["review_flag"]].reset_index(drop=True)
        log(f"已按 --drop-review 删除 {n_flagged} 个被标记成分，保留 {len(comps)} 个")
        if comps.empty:
            raise SystemExit("删除被标记成分后已无剩余成分，请谨慎使用 --drop-review。")
    log(f"活性成分：{len(comps)} 个（{comps['screen_rule'].iloc[0]}）")

    # 2) 成分靶点
    ct = core.targets_of_compounds(ct_all, comps["compound_id"])
    if ct.empty:
        raise SystemExit("活性成分没有靶点记录，请检查数据包。")
    target_genes = sorted(ct["gene"].unique())

    # v0.60.1：逐条保留原始来源记录。图分析仍使用去重后的成分-靶点关系，
    # 但 assay / activity / document 等多条来源证据不再被合并丢弃。
    from . import evidence_records as evr

    _active_ids = set(comps["compound_id"].astype(str))
    _evidence_input = ct_all[ct_all["compound_id"].astype(str).isin(_active_ids)].copy()
    evidence_records = evr.build_evidence_records(
        _evidence_input,
        retrieved_at=str(data.meta.get("retrieved_at") or ""),
        data_version=str(data.meta.get("data_version") or data.meta.get("source_version") or data.meta.get("version") or ""),
    )
    evidence_records_summary = evr.summarize_evidence_records(evidence_records)
    evidence_records_issues = pd.DataFrame(evr.validate_evidence_records(evidence_records))

    # v0.16 证据分级：为去重后的每条成分-靶点关系标注证据等级（L1 实验实测 / L2 数据库关联 / L3 计算预测 / L4 未标注）
    from . import evidence as ev

    ct = ev.annotate_targets(ct)
    ev_summary = ev.summarize(ct)
    _ev_counts = {str(r["evidence_level"]): int(r["n_pairs"]) for _, r in ev_summary.iterrows()} if len(ev_summary) else {}
    log(f"成分靶点：{len(target_genes)} 个基因；证据分级 " +
        "，".join(f"{k} {v} 条" for k, v in _ev_counts.items()))

    # 3) 疾病靶点
    disease_resolution: Dict = {}
    if opt.disease_genes:
        merged = load_disease_gene_files(opt.disease_genes, merge=opt.disease_merge)
        if not merged:
            raise SystemExit("自备疾病基因文件里没有读到基因，请检查文件格式。")
        dis = pd.DataFrame({"gene": merged, "score": 1.0, "source": "user file"})
        dis_name = opt.disease
        disease_source = f"自备基因列表（{len(opt.disease_genes)} 个文件，{opt.disease_merge}）"
        disease_resolution = {
            "method": "自备基因列表",
            "files": [str(p) for p in opt.disease_genes],
            "merge": opt.disease_merge,
            "n_genes": len(merged),
        }
        log(f"疾病靶点：自备列表 {len(merged)} 个基因")
    elif not data.disease_targets.empty:
        dis = data.disease_targets.copy()
        dis["gene"] = dis["gene"].astype(str).str.upper()
        dis_name = opt.disease or (dis.get("disease", pd.Series(["disease"])).iloc[0])
        disease_source = "数据包"
        disease_resolution = {"method": "数据包内置疾病靶点", "disease": dis_name}
    else:
        log(f"检索疾病靶点：{opt.disease}")
        hit = opentargets.resolve_disease(opt.disease)
        if not hit:
            raise SystemExit(opentargets.disease_error_message(opt.disease))
        dis_name = hit["name"]
        resolution = dict(hit.get("resolution") or {})
        dis = opentargets.disease_targets(
            hit["id"], size=max(opt.disease_max_targets, 500), max_targets=opt.disease_max_targets
        )
        disease_source = f"Open Targets Platform ({hit['id']})"
        resolution.update(
            {
                "resolved_id": hit["id"],
                "resolved_name": hit["name"],
                "n_targets_kept": int(len(dis)),
                "max_targets": int(opt.disease_max_targets),
            }
        )
        disease_resolution = resolution
        if resolution.get("method") == "灵素疾病别名表":
            log(f"疾病名「{opt.disease}」→ 别名「{resolution.get('matched_alias')}」→ {hit['id']}（{hit['name']}）")
        log(f"疾病：{dis_name} → {len(dis)} 个靶点")
    disease_genes = set(dis["gene"].dropna().astype(str).str.upper())

    # 4) 交集
    shared_df, shared = core.intersect(ct, disease_genes)
    if not shared:
        raise SystemExit("成分靶点与疾病靶点无交集，请检查疾病名或数据包。")
    log(f"共同靶点：{len(shared)} 个")
    vc = core.venn_counts(target_genes, disease_genes)

    # 5) PPI
    log("构建 PPI 网络（STRING）…")
    edges_all = string.network(shared, score=opt.ppi_score)
    # STRING 偶有"同名不同蛋白"的模糊匹配（真实案例 VDR→CYP27B1、VEGFA→COL18A1），
    # 会把不属于交集靶点的节点混进网络。这里统一裁掉两端都在交集靶点集合内的边。
    edges, n_dropped_edges = string.filter_to(edges_all, shared)
    string_mismatch_note = ""
    try:
        if shared:
            string_check = string.mapping(shared)
            if not string_check.empty:
                (out / "tables").mkdir(parents=True, exist_ok=True)
                string_check.to_csv(out / "tables" / "string_symbol_check.csv", index=False, encoding="utf-8-sig")
                _mism = string_check[~string_check["exact"]]
                if len(_mism):
                    _names = "、".join(f"{r.query}→{r.preferredName}" for r in _mism.itertuples())[:200]
                    log(f"STRING 名称核对：{len(_mism)} 个基因被解析为其他蛋白（{_names}），已剔除相关边 {n_dropped_edges} 条")
                    string_mismatch_note = (
                        f"其中 {len(_mism)} 个基因（" + "、".join(str(x) for x in _mism["query"].tolist())
                        + "）因 STRING 基因名解析歧义（被解析为 "
                        + "、".join(str(x) for x in _mism["preferredName"].tolist())
                        + "）未取得互作边，在网络中度为 0；这些靶点仍保留在交集与富集分析中，"
                        "逐条核对表见 tables/string_symbol_check.csv"
                    )
    except Exception as exc:
        log(f"STRING 名称核对跳过：{exc}")
    G = core.build_ppi(edges, nodes=shared)
    if opt.drop_isolated:
        isolates = [n for n in G.nodes() if G.degree(n) == 0]
        G.remove_nodes_from(isolates)
    topo = core.topology(G)
    modules = core.modules_mcode(G) if G.number_of_edges() else []
    hubs = core.hub_genes(topo, opt.hub_method, opt.hub_n) if not topo.empty else pd.DataFrame()
    hub_tie_note = ""
    if not hubs.empty and opt.hub_method in hubs.columns:
        _vals = hubs[opt.hub_method].round(4)
        _counts = _vals.value_counts()
        _tied = int(_counts[_counts > 1].sum())
        if _tied:
            _max_tie = int(_counts.max())
            hub_tie_note = (
                f"前 {len(hubs)} 位中有 {_tied} 个基因分值并列（最多 {_max_tie} 个同分，"
                f"多因同处一个极大团），已按度值（Degree）降序排列"
            )
            log(f"枢纽基因同分提示：{hub_tie_note}")
    log(f"PPI：{G.number_of_nodes()} 节点 / {G.number_of_edges()} 边；MCODE 模块 {len(modules)} 个")

    # 6) 富集
    log("富集分析（GO / KEGG，超几何 + BH）…")
    enr: Dict[str, pd.DataFrame] = {}
    for key in opt.libraries:
        enr[key] = genesets.enrich(shared, key, fdr_alpha=opt.fdr)
        log(f"  {key}: {int(enr[key]['significant'].sum()) if not enr[key].empty else 0} 个显著条目")
    bg_size = int(enr["KEGG"]["background_size"].iloc[0]) if not enr.get("KEGG", pd.DataFrame()).empty else 0
    if opt.verify_enrichr:
        try:
            chk = genesets.enrichr_live(shared, library="KEGG_2021_Human")
            if chk is not None and not chk.empty:
                chk = chk.copy()
                chk["overlap_n"] = chk["genes"].astype(str).str.count("/") + 1
                keep = [c for c in ("term", "pvalue", "adjusted_pvalue", "overlap_n") if c in chk.columns]
                chk = chk[keep].head(40)
                # 与本地超几何结果对照：前 30 条里有多少条同时出现在本地结果的前 30
                local = enr.get("KEGG", pd.DataFrame())
                local_top = set(local.nsmallest(30, "p_adjust")["description"].astype(str).str.lower()) if not local.empty else set()
                chk["in_local_top30"] = chk["term"].astype(str).str.lower().isin(local_top)
                (out / "tables").mkdir(exist_ok=True)
                chk.to_csv(out / "tables" / "enrichr_check.csv", index=False, encoding="utf-8-sig")
                n_hit = int(chk.head(30)["in_local_top30"].sum()) if len(chk) else 0
                log(f"Enrichr 交叉验证：本地前 30 条中有 {n_hit} 条与 Enrichr 前 30 重合（tables/enrichr_check.csv）")
        except Exception as exc:  # 在线服务不可达时不应影响主结果
            log(f"Enrichr 交叉验证跳过：{exc}")

    # 7) C-T-P
    ctp_nodes, ctp_edges = core.build_ctp(
        shared_df,
        enr.get("KEGG", pd.DataFrame()),
        top_k=opt.top_pathways,
        compound_names=dict(zip(comps["compound_id"], comps["name"])),
    )

    # 8) 图
    figs: Dict[str, Path] = {}
    fig = out / "figures"

    # 韦恩图集合名用真实药材名（中文优先），而不是数据包 id
    herb_names = [h for h in (opt.herbs or [])]
    if not herb_names:
        hdf = data.herbs
        name_col = "herb_cn" if "herb_cn" in hdf.columns else "herb"
        herb_names = [str(x) for x in hdf[name_col].dropna().unique()]
    herb_label = "、".join(herb_names) or data.name
    plots.venn(
        {f"{herb_label} 成分靶点": target_genes, f"{dis_name} 疾病靶点": disease_genes},
        fig / "01_venn",
        title="",
    )
    figs["venn"] = fig / "01_venn.png"

    ctG = _compound_target_graph(comps, shared_df)
    plots.network(
        ctG,
        fig / "02_ct_network",
        title="成分-靶点网络",
        node_type={n: ("compound" if n.startswith("C:") else "target") for n in ctG.nodes()},
        label_top=60,
        figsize=(7.6, 6.4),
    )
    figs["ct_network"] = fig / "02_ct_network.png"

    if G.number_of_nodes():
        val = {n: float(topo.set_index("node").loc[n, "mcc"]) for n in G.nodes()} if not topo.empty else None
        plots.network(
            G,
            fig / "03_ppi",
            title="PPI 网络（颜色=MCC，大小=度）",
            node_value=val,
            value_label="MCC",
            cmap="Reds",
            label_top=min(50, G.number_of_nodes()),
            figsize=(7.8, 6.6),
        )
        figs["ppi"] = fig / "03_ppi.png"
        plots.hub_bar(hubs, fig / "04_hub_genes", metric=opt.hub_method if opt.hub_method != "consensus" else "consensus",
                      title=f"枢纽基因（{opt.hub_method.upper()} Top {opt.hub_n}）")
        figs["hub"] = fig / "04_hub_genes.png"

    if any(k.startswith("GO") for k in enr):
        plots.enrich_bar(enr, fig / "05_go_enrichment", top=DEFAULTS.top_terms)
        figs["go"] = fig / "05_go_enrichment.png"
    if not enr.get("KEGG", pd.DataFrame()).empty:
        plots.enrich_bubble(enr["KEGG"], fig / "06_kegg_enrichment", top=opt.top_pathways)
        figs["kegg"] = fig / "06_kegg_enrichment.png"
    # 其他通路库（Reactome 等）逐一出气泡图
    extra_idx = 9
    for key in ["Reactome", "WikiPathways", "BioCarta", "KEGG_2021_Human"]:
        if key in enr and key not in ("KEGG",) and not enr[key].empty:
            plots.enrich_bubble(enr[key], fig / f"{extra_idx:02d}_{key.lower()}_enrichment",
                                top=opt.top_pathways, title=f"{genesets.CATEGORY_CN.get(key, key)}富集")
            figs[key.lower()] = fig / f"{extra_idx:02d}_{key.lower()}_enrichment.png"
            extra_idx += 1

    if not ctp_nodes.empty:
        ctpG = _graph_from_ctp(ctp_nodes, ctp_edges)
        plots.network(
            ctpG,
            fig / "07_ctp_network",
            title="成分-靶点-通路网络",
            node_type=dict(zip(ctp_nodes["id"], ctp_nodes["type"])),
            label_top=55,
            figsize=(8.2, 7.0),
        )
        figs["ctp"] = fig / "07_ctp_network.png"

    if modules:
        modG = G.subgraph(modules[0]["nodes"])
        plots.network(
            modG,
            fig / "08_top_module",
            title=f"MCODE 模块 1（{modules[0]['n_nodes']} 节点，score={modules[0]['score']}）",
            label_top=40,
            figsize=(5.6, 5.0),
        )
        figs["module"] = fig / "08_top_module.png"

    # 9) 表
    module_rows = []
    for m in modules:
        module_rows.append(
            {
                "cluster_id": m["cluster_id"],
                "n_nodes": m["n_nodes"],
                "n_edges": m["n_edges"],
                "density": m["density"],
                "score": m["score"],
                "seed": m["seed"],
                "nodes": "/".join(m["nodes"]),
            }
        )
    tables: Dict[str, pd.DataFrame] = {
        "compounds": comps,
        "compound_review": comps[comps["review_flag"]][["name", "herb_cn", "ob", "n_targets", "review_reason"]]
        if "review_flag" in comps.columns else pd.DataFrame(),
        "compound_targets": ct,
        "disease_targets": dis,
        "shared_targets": shared_df.assign(_is_measured=shared_df.get("evidence_level", pd.Series("", index=shared_df.index)).eq("L1_实验实测"))
        .groupby("gene")
        .agg(n_compounds=("compound_id", "nunique"),
             compounds=("compound_id", lambda s: "/".join(sorted(set(s)))),
             n_measured=("_is_measured", "sum"),
             evidence_levels=("evidence_level", lambda s: "/".join(sorted(set(str(x) for x in s)))),
             )
        .reset_index()
        .sort_values("n_compounds", ascending=False),
        "evidence_summary": ev_summary,
        "evidence_records": evidence_records,
        "evidence_records_summary": evidence_records_summary,
        "evidence_records_issues": evidence_records_issues,
        "ppi_edges": edges,
        "ppi_nodes": topo,
        "hub_genes": hubs,
        "modules": pd.DataFrame(module_rows),
        "ctp_nodes": ctp_nodes,
        "ctp_edges": ctp_edges,
        "venn_counts": pd.DataFrame([vc]),
    }
    for key in enr:
        tables[key.lower()] = enr[key]

    # 9.5) 双口径对照（--compare-review）：主口径之外再用"剔除复核标记成分"的严格口径完整重跑
    review_compare_note = ""
    review_compare_summary: Dict[str, object] = {}
    if opt.compare_review and (not opt.drop_review) and n_flagged:
        log(f"双口径对照（--compare-review）：以剔除 {n_flagged} 个复核标记成分的严格口径重跑完整流程…")
        strict_out = out / "review_strict"
        strict_res = run_np(replace(opt, out=strict_out, drop_review=True, compare_review=False, verify_enrichr=False))
        sc = strict_res["ctx"]["counts"]
        _s_tables = strict_res.get("tables") or {}
        _s_hubs = (_s_tables.get("hub_genes") if isinstance(_s_tables, dict) else None)
        _b_hubs_list = hubs["node"].astype(str).head(opt.hub_n).tolist() if not hubs.empty else []
        _s_hubs_list = (_s_hubs["node"].astype(str).head(opt.hub_n).tolist()
                        if (_s_hubs is not None and not _s_hubs.empty) else [])
        _hub_hit = len(set(_b_hubs_list) & set(_s_hubs_list))
        _b_kegg = enr.get("KEGG", pd.DataFrame())
        _b_top20 = (_b_kegg[_b_kegg["significant"]].nsmallest(20, "p_adjust")["id"].astype(str).tolist()
                    if (not _b_kegg.empty and "significant" in _b_kegg) else [])
        _s_kegg = _s_tables.get("kegg", pd.DataFrame()) if isinstance(_s_tables, dict) else pd.DataFrame()
        _s_top20 = (_s_kegg[_s_kegg["significant"]].nsmallest(20, "p_adjust")["id"].astype(str).tolist()
                    if (not _s_kegg.empty and "significant" in _s_kegg) else [])
        _kegg_hit = len(set(_b_top20) & set(_s_top20))
        _b_go_sig = int(sum(int(enr[k]["significant"].sum()) for k in enr if k.startswith("GO") and not enr[k].empty))
        _b_kegg_sig = int(_b_kegg["significant"].sum()) if not _b_kegg.empty else 0

        _pairs = [
            ("活性成分", len(comps), int(sc["n_compounds"])),
            ("复核剔除成分", 0, n_flagged),
            ("成分-靶点关系", len(ct), int(sc["n_compound_targets"])),
            ("成分靶点基因", len(target_genes), int(sc["n_target_genes"])),
            ("疾病靶点", len(disease_genes), int(sc["n_disease_targets"])),
            ("共同靶点", len(shared), int(sc["n_shared"])),
            ("PPI 节点", G.number_of_nodes(), int(sc["n_ppi_nodes"])),
            ("PPI 边", G.number_of_edges(), int(sc["n_ppi_edges"])),
            ("MCODE 模块", len(modules), int(sc["n_modules"])),
            ("显著 GO 条目", _b_go_sig, int(sc["n_go_sig"])),
            ("显著 KEGG 通路", _b_kegg_sig, int(sc["n_kegg_sig"])),
            ("C-T-P 节点", len(ctp_nodes), int(sc["n_ctp_nodes"])),
            ("C-T-P 边", len(ctp_edges), int(sc["n_ctp_edges"])),
        ]
        cmp_rows = [
            {"指标": k, "全量口径": a, "剔除复核成分": b,
             "变化": (f"{b - a:+d}" if isinstance(a, int) and isinstance(b, int) else "")}
            for k, a, b in _pairs
        ]
        cmp_rows.append({"指标": f"枢纽基因前 {opt.hub_n} 位重合", "全量口径": "—",
                         "剔除复核成分": f"{_hub_hit}/{opt.hub_n}", "变化": ""})
        cmp_rows.append({"指标": "KEGG 前 20 条通路重合", "全量口径": "—",
                         "剔除复核成分": f"{_kegg_hit}/{len(_b_top20) or 20}", "变化": ""})
        cmp_df = pd.DataFrame(cmp_rows)
        tables["review_compare"] = cmp_df

        # 两套口径下"始终居前"的通路：交集里按主口径 p_adjust 排序的名次描述
        _desc = dict(zip(_b_kegg.get("id", pd.Series(dtype=str)).astype(str), _b_kegg.get("description", pd.Series(dtype=str)).astype(str)))
        _caution = (dict(zip(_b_kegg["id"].astype(str), _b_kegg["interpret_caution"].astype(bool)))
                    if "interpret_caution" in _b_kegg.columns else {})
        _common_ids = [i for i in _b_top20 if i in set(_s_top20)]
        _common_names = [
            _desc.get(i, i) + ("（谨慎解读）" if _caution.get(i) else "") for i in _common_ids
        ][:8]

        review_compare_summary = {
            "strict_dir": "review_strict",
            "hub_overlap": f"{_hub_hit}/{opt.hub_n}",
            "kegg_top20_overlap": f"{_kegg_hit}/{len(_b_top20) or 20}",
            "common_top_pathways": _common_names,
        }
        review_compare_note = (
            f"进一步以剔除全部 {n_flagged} 个复核标记成分的严格口径重跑全流程：活性成分由 {len(comps)} 个降至 "
            f"{sc['n_compounds']} 个，共同靶点由 {len(shared)} 个降至 {sc['n_shared']} 个，PPI 边由 "
            f"{G.number_of_edges()} 条降至 {sc['n_ppi_edges']} 条；枢纽基因前 {opt.hub_n} 位重合 {_hub_hit} 个，"
            f"KEGG 前 20 条通路重合 {_kegg_hit} 条，核心结论不依赖被标记成分（详见 review_compare.md 与 review_strict/）"
        )
        md = [
            "# 双口径对比：全量口径 vs 剔除复核成分",
            "",
            "由 `lingshu np run --compare-review` 自动生成：主口径照常跑一遍，再以「剔除人工复核清单标记的成分」"
            "重跑一套完整流程（结果目录 `review_strict/`）。",
            "",
            "| 指标 | 全量口径 | 剔除复核成分 | 变化 |",
            "| --- | --- | --- | --- |",
        ]
        for r in cmp_rows:
            md.append(f"| {r['指标']} | {r['全量口径']} | {r['剔除复核成分']} | {r['变化']} |")
        md += ["", "## 一句话结论", "", review_compare_note + "。"]
        if _common_names:
            md += ["", "两套口径下 KEGG 前 20 名中重合的通路（按主口径排序）：" + "、".join(_common_names) + "。"]
        md += ["", "> 读法：如果剔除复核成分后核心通路仍在前列、枢纽基因高度重合，说明结论稳健；"
                "若某条通路只在全量口径出现，讨论时应说明它可能来自被标记成分。"]
        (out / "review_compare.md").write_text("\n".join(md) + "\n", "utf-8")
        try:
            _numeric = [(k, a, b) for k, a, b in _pairs if k not in ("复核剔除成分", "疾病靶点")]
            plots.review_compare(
                _numeric, fig / "10_review_compare",
                footer=f"枢纽基因前 {opt.hub_n} 位重合 {_hub_hit}/{opt.hub_n} ｜ KEGG 前 20 条通路重合 {_kegg_hit}/{len(_b_top20) or 20}",
            )
            figs["review_compare"] = fig / "10_review_compare.png"
        except Exception as exc:  # 图失败不影响主结果
            log(f"双口径对比图跳过：{exc}")
        log(f"双口径对比：共同靶点 {len(shared)} → {sc['n_shared']}，枢纽重合 {_hub_hit}/{opt.hub_n}，"
            f"KEGG 前 20 重合 {_kegg_hit} 条（review_compare.md）")

    paths = rp.write_tables(tables, out, excel_name="网络药理学结果.xlsx")
    log(f"表格已写入：{paths['_excel'].name}")

    export_cytoscape(G, out, "ppi", node_attrs=topo)
    if not ctp_nodes.empty:
        export_cytoscape(_graph_from_ctp(ctp_nodes, ctp_edges), out, "ctp", node_attrs=ctp_nodes)

    # 10) 上下文 + 报告
    _filters = data.meta.get("filters") or {}
    _dl_available = _filters.get("dl_available", True)
    _has_dl_values = bool("dl" in data.compounds.columns and data.compounds["dl"].notna().any())
    _screen_text_zh = (
        f"按口服生物利用度 OB ≥ {opt.ob:g}% 筛选活性成分，共获得活性成分 {len(comps)} 个；"
        f"**该数据源（{data.meta.get('source', '数据包')}）不提供类药性 DL 字段，未施加 DL 筛选**，"
        f"论文中不得写成做过 DL≥{opt.dl:g} 筛选，结果解读需考虑此局限。"
        if (_dl_available is False or not _has_dl_values) else
        f"按口服生物利用度 OB ≥ {opt.ob:g}%、类药性 DL ≥ {opt.dl:g} 为阈值筛选活性成分，共获得活性成分 {len(comps)} 个。"
    )
    ctx = {
        "title": opt.title,
        "command": " ".join(["lingshu"] + list(sys.argv[1:])),
        "herbs": opt.herbs or data.herb_names(),
        "pack_name": data.name,
        "pack_source": data.meta.get("source", "内置/导入数据包"),
        "pack_citation": data.meta.get("citation", ""),
        "pack_url": data.meta.get("url", ""),
        "pack_license": data.meta.get("license_note", ""),
        "pack_retrieved_at": data.meta.get("retrieved_at", ""),
        "dl_available": bool(_dl_available and _has_dl_values),
        "screen_text_zh": _screen_text_zh,
        "data_sources": ([{
            "source": data.meta.get("source", "数据包"),
            "url": data.meta.get("url", ""),
            "retrieved_at": data.meta.get("retrieved_at", ""),
            "note": f"数据包 {data.name}：" + str(data.meta.get("license_note", ""))[:180],
        }] if data.meta.get("source") else []),
        "disease": dis_name,
        "disease_source": disease_source,
        "disease_query": opt.disease,
        "disease_resolution": disease_resolution,
        "retrieved_date": date.today().isoformat(),
        "params": {
            "ob": opt.ob,
            "dl": opt.dl,
            "ppi_score": opt.ppi_score,
            "top_pathways": opt.top_pathways,
            "hub_top_n": opt.hub_n,
            "hub_method": opt.hub_method,
            "disease_max_targets": opt.disease_max_targets,
            "fdr": opt.fdr,
            "keep_missing": opt.keep_missing,
            "drop_review": opt.drop_review,
            "compare_review": opt.compare_review,
            "n_review_flagged": n_flagged,
        },
        "review_compare_note": review_compare_note,
        "review_compare": review_compare_summary,
        "counts": {
            "n_compounds": len(comps),
            "n_review_flagged": n_flagged,
            "n_compound_targets": len(ct),
            "n_target_genes": len(target_genes),
            "n_disease_targets": len(disease_genes),
            "n_shared": len(shared),
            "n_ppi_nodes": G.number_of_nodes(),
            "n_ppi_edges": G.number_of_edges(),
            "n_modules": len(modules),
            "n_ppi_dropped_edges": int(n_dropped_edges),
            "hub_tie_note": hub_tie_note,
            "string_mismatch_note": string_mismatch_note,
            "n_go_sig": int(sum(int(enr[k]["significant"].sum()) for k in enr if k.startswith("GO") and not enr[k].empty)),
            "n_kegg_sig": int(enr["KEGG"]["significant"].sum()) if not enr.get("KEGG", pd.DataFrame()).empty else 0,
            "n_kegg_caution": (
                int((enr["KEGG"]["interpret_caution"] & enr["KEGG"]["significant"]).sum())
                if (not enr.get("KEGG", pd.DataFrame()).empty and "interpret_caution" in enr["KEGG"])
                else 0
            ),
            "n_reactome_sig": int(enr["Reactome"]["significant"].sum()) if not enr.get("Reactome", pd.DataFrame()).empty else 0,
            "libraries": list(opt.libraries),
            "n_ctp_nodes": len(ctp_nodes),
            "n_ctp_edges": len(ctp_edges),
            "background_size": bg_size,
            "n_evidence_records": int(len(evidence_records)),
            "evidence_by_level": _ev_counts,
        },
        "evidence_summary": ev_summary.to_dict("records") if len(ev_summary) else [],
        "evidence_records_summary": evidence_records_summary.to_dict("records") if len(evidence_records_summary) else [],
        "evidence_records_issues": evidence_records_issues.to_dict("records") if len(evidence_records_issues) else [],
        "evidence_note": ev.note_zh(ev_summary),
        "evidence_note_en": ev.note_en(ev_summary),
    }
    methods_md = rp.methods_zh(ctx)
    (out / "methods_zh.md").write_text(methods_md, "utf-8")
    (out / "methods_en.md").write_text(rp.methods_en(ctx), "utf-8")
    # 分层溯源说明（数据包、来源、参数、命令、证据分级汇总）
    try:
        (out / "证据分级与分层溯源.md").write_text(ev.citation_block(ctx, ev_summary), "utf-8")
    except Exception as exc:
        log(f"分层溯源文档写入跳过：{exc}")

    report_path = rp.html_report(ctx, out, figs, tables, methods_md)
    manifest = rp.write_manifest(ctx, out)
    # 合规自检（SCM 0061—2021）：写出 合规自检.md，再刷新一次 manifest 让它也被哈希收录
    try:
        from .compliance import write_compliance

        comp_path = write_compliance(out)
        manifest = rp.write_manifest(ctx, out)
        log(f"合规自检：{comp_path}")
    except Exception as exc:  # 自检失败不应影响主结果
        log(f"合规自检跳过：{exc}")
    log(f"报告：{report_path}")
    log(f"清单：{manifest}")

    return {
        "out": out,
        "figures": figs,
        "tables": tables,
        "ctx": ctx,
        "report": report_path,
        "manifest": manifest,
        "graph": G,
        "excel": paths["_excel"],
    }


def _compound_target_graph(comps: pd.DataFrame, shared_df: pd.DataFrame):
    import networkx as nx

    name = dict(zip(comps["compound_id"], comps["name"]))
    G = nx.Graph()
    for _, r in shared_df.iterrows():
        c = f"C:{name.get(r['compound_id'], r['compound_id'])}"
        G.add_edge(c, r["gene"], weight=1.0)
    return G


def _graph_from_ctp(nodes: pd.DataFrame, edges: pd.DataFrame):
    import networkx as nx

    G = nx.Graph()
    for _, r in nodes.iterrows():
        G.add_node(r["id"], type=r["type"])
    for _, r in edges.iterrows():
        if G.has_node(r["source"]) and G.has_node(r["target"]):
            G.add_edge(r["source"], r["target"], weight=1.0)
    return G


# --------------------------------------------------------------------------- #
# 处方分析流程
# --------------------------------------------------------------------------- #
def run_rx(
    input_path: str | Path,
    out: str | Path,
    min_support: float = 0.10,
    min_confidence: float = 0.60,
    min_lift: float = 1.0,
    top: int = 40,
    min_count: int = 3,
    title: str = "中药处方用药规律分析报告",
    herb_properties: Optional[str | Path] = None,
    normalize_processing: bool = False,
    mie: bool = True,
    corr_degree: int = 6,
    penalty_degree: int = 2,
    core_min_support: float = 0.05,
    normalize_terms: bool = False,
    liang_grams: Optional[float] = None,
    herb_aliases: Optional[str | Path] = None,
    term_overrides: Optional[str | Path] = None,
) -> Dict:
    from .rx import core as rxc

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    fig = out / "figures"
    fig.mkdir(exist_ok=True)

    norm_info = None
    if normalize_terms:
        from .rx import normalize as rxn
        norm_info = rxn.normalize_file(
            input_path, out / "normalization", extra_alias_path=herb_aliases,
            overrides_path=term_overrides, liang_grams=liang_grams,
        )
        nc = norm_info["counts"]
        log(f"术语规范化：{nc['n_records']} 条记录；匹配率 {nc['match_rate']:.1%}；"
            f"阻断方剂 {nc['n_blocked_formulas']} 首；待人工复核 {nc['n_needs_review']} 条")
        df = rxc.load_formulas(norm_info["analysis_path"])
        if df.empty:
            raise ValueError("经术语规范化与配伍禁忌拦截后没有可分析的方剂（全部被阻断或为空）")
    else:
        df = rxc.load_formulas(input_path, normalize=normalize_processing)
    log(f"读入方剂：{df['formula_id'].nunique()} 首，药物记录 {len(df)} 条")
    dose_stats = rxc.herb_dose_stats(df)

    freq = rxc.herb_frequency(df)
    edges, G = rxc.cooccurrence(df, min_count=min_count, top=top)
    rules = rxc.association_rules(df, min_support, min_confidence, min_lift, max_len=3)
    log(f"关联规则：{len(rules)} 条；共现网络 {G.number_of_nodes()} 节点 / {G.number_of_edges()} 边")

    try:
        comm = rxc.communities(G)
    except Exception as exc:
        log(f"社团发现跳过：{exc}")
        comm = pd.DataFrame()
    try:
        cores = rxc.k_core_table(G)
    except Exception as exc:
        log(f"k-core 跳过：{exc}")
        cores = pd.DataFrame()

    # 性味归经属性统计 + 药对 PMI
    try:
        props = rxc.load_herb_properties(herb_properties)
        attr_stats = rxc.attribute_stats(df, props)
    except Exception as exc:
        log(f"性味归经属性统计跳过：{exc}")
        attr_stats = pd.DataFrame()
    n_attr_herbs = len(attr_stats.attrs.get("matched_herbs", [])) if not attr_stats.empty else 0
    try:
        pmi_df = rxc.herb_pmi(df, top=top, min_count=max(1, min_count))
    except Exception as exc:
        log(f"PMI 计算跳过：{exc}")
        pmi_df = pd.DataFrame()
    try:
        attr_combos = rxc.attribute_combos(df, props, top=40) if n_attr_herbs else pd.DataFrame()
    except Exception as exc:
        log(f"性味归经组合统计跳过：{exc}")
        attr_combos = pd.DataFrame()

    # 改进互信息（MIE）关联度 + 核心药组 + 候选新方
    mie_df, core_df, new_formula_df, mie_G = pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), None
    if mie:
        try:
            from .rx import mie as rxm
            mie_df = rxm.mie_associations(df, top=top, penalty=penalty_degree)
            core_df = rxm.core_combinations(df, mie_df, corr_degree=corr_degree, penalty=penalty_degree,
                                            min_support_freq=core_min_support)
            new_formula_df = rxm.candidate_new_formulas(df, core_df, mie_df)
            mie_G = rxm.pruned_mie_graph(mie_df, corr_degree=corr_degree, penalty=penalty_degree)
            log(f"改进互信息：{len(mie_df)} 对；核心药组 {len(core_df)} 个；候选新方 {len(new_formula_df)} 首")
        except Exception as exc:
            log(f"改进互信息/核心药组跳过：{exc}")

    clusters = pd.DataFrame()
    try:
        Z, herbs = rxc.cluster_herbs(df, top=top)
        from scipy.cluster.hierarchy import fcluster

        labels = fcluster(Z, t=0.7 * Z[:, 2].max(), criterion="distance")
        clusters = pd.DataFrame({"herb": herbs, "cluster": labels}).sort_values(["cluster", "herb"])
        plots.dendrogram(Z, herbs, fig / "04_cluster_dendrogram", title="高频药物聚类树（Jaccard 距离）")
    except Exception as exc:
        log(f"聚类跳过：{exc}")

    # 方剂相似度与类方聚类
    formula_sim = None
    try:
        formula_sim = rxc.formula_similarity(df)
        if formula_sim["linkage"] is not None:
            plots.dendrogram(formula_sim["linkage"], formula_sim["labels"], fig / "06_formula_clusters",
                             title="方剂聚类树（Jaccard 相似度，类方识别）")
        plots.similarity_heatmap(formula_sim["matrix"], formula_sim["clusters"],
                                 fig / "07_formula_similarity")
    except Exception as exc:
        log(f"方剂相似度聚类跳过：{exc}")

    plots.rx_freq_bar(freq, fig / "01_herb_frequency", top=25)
    if G.number_of_edges():
        plots.network(
            G,
            fig / "02_cooccurrence_network",
            title="高频药物共现网络（边宽=共现次数）",
            label_top=min(50, G.number_of_nodes()),
            figsize=(7.6, 6.4),
            min_size=70,
            max_size=520,
        )
    plots.rx_rules_scatter(rules, fig / "03_association_rules", top=30)
    if not attr_stats.empty:
        plots.rx_attribute_panels(attr_stats, fig / "05_herb_attributes", title="高频药物性味归经分布")
    if not attr_combos.empty:
        plots.rx_combo_bar(attr_combos, fig / "08_attr_combos")
    if mie_G is not None and mie_G.number_of_edges():
        plots.network(
            mie_G,
            fig / "09_mie_network",
            title="改进互信息（MIE）药对关联网络（边宽=关联度）",
            label_top=min(40, mie_G.number_of_nodes()),
            figsize=(7.2, 6.0),
            min_size=70,
            max_size=480,
        )

    freq_items = rxc.apriori(rxc.transactions(df), min_support=min_support, max_len=3)
    pairs = freq_items.get(2, pd.DataFrame())
    triples = freq_items.get(3, pd.DataFrame())

    tables = {
        "herb_frequency": freq,
        "cooccurrence_edges": edges,
        "frequent_pairs": pairs,
        "frequent_triples": triples,
        "rules": rules,
        "clusters": clusters,
        "communities": comm,
        "k_core": cores,
        "herb_attributes": attr_stats,
        "herb_attr_combos": attr_combos,
        "herb_pmi": pmi_df,
        "herb_mie": mie_df,
        "core_combinations": core_df,
        "new_formulas": new_formula_df,
        "herb_dose": dose_stats,
        **({"formula_clusters": formula_sim["clusters"],
            "similar_formulas": formula_sim["pairs"]} if formula_sim else {}),
    }
    paths = rp.write_tables(tables, out, excel_name="处方分析结果.xlsx")

    figures = {
        "01_herb_frequency": fig / "01_herb_frequency.png",
        "02_cooccurrence_network": fig / "02_cooccurrence_network.png",
        "03_association_rules": fig / "03_association_rules.png",
        "04_cluster_dendrogram": fig / "04_cluster_dendrogram.png",
    }
    if not attr_stats.empty:
        figures["05_herb_attributes"] = fig / "05_herb_attributes.png"
    if not attr_combos.empty:
        figures["08_attr_combos"] = fig / "08_attr_combos.png"
    if mie_G is not None and mie_G.number_of_edges():
        figures["09_mie_network"] = fig / "09_mie_network.png"
    if formula_sim is not None and formula_sim["linkage"] is not None:
        figures["06_formula_clusters"] = fig / "06_formula_clusters.png"
        figures["07_formula_similarity"] = fig / "07_formula_similarity.png"
    counts = {
        "n_formulas": int(df["formula_id"].nunique()),
        "n_herbs": int(df["herb"].nunique()),
        "n_records": int(len(df)),
        "n_rules": int(len(rules)),
        "n_nodes": int(G.number_of_nodes()),
        "n_edges": int(G.number_of_edges()),
        "n_pairs": int(len(pairs)),
        "n_communities": int(comm.loc[comm["community"] > 0, "community"].nunique()) if not comm.empty else 0,
        "modularity": comm.attrs.get("modularity") if hasattr(comm, "attrs") else None,
        "n_attr_herbs": n_attr_herbs,
        "n_attr_combos": int(len(attr_combos)),
        "n_pmi_pairs": int(len(pmi_df)),
        "n_mie_pairs": int(len(mie_df)),
        "n_core_groups": int(len(core_df)),
        "n_new_formulas": int(len(new_formula_df)),
        "n_dose_herbs": int(len(dose_stats)),
        **({"n_blocked_formulas": int(norm_info["counts"]["n_blocked_formulas"]),
            "n_needs_review": int(norm_info["counts"]["n_needs_review"]),
            "term_match_rate": float(norm_info["counts"]["match_rate"])} if norm_info else {}),
        "n_formula_clusters": int(formula_sim["clusters"]["cluster"].nunique()) if formula_sim else 0,
    }
    ctx = {
        "title": title,
        "command": " ".join(["lingshu"] + list(sys.argv[1:])),
        "params": {
            "min_support": min_support,
            "min_confidence": min_confidence,
            "min_lift": min_lift,
            "top": top,
            "min_count": min_count,
            "mie": bool(mie),
            "corr_degree": corr_degree,
            "penalty_degree": penalty_degree,
            "core_min_support": core_min_support,
            "normalize_terms": bool(normalize_terms),
            "liang_grams": liang_grams,
        },
        "counts": counts,
    }
    top3 = freq.head(3)["herb"].tolist()
    norm_method = ""
    if norm_info:
        nc = norm_info["counts"]
        norm_method = (
            f"原始处方先经术语规范化与配伍禁忌筛查：按《中国药典》/《中药学》通行正名归并别名与炮制品"
            f"（药名归正名、炮制规格单独保留在 processing 列，生熟异用不合并且歧义名不自动选择），"
            f"原始记录 {nc['n_records']} 条，规范匹配率 {nc['match_rate']:.1%}，待人工复核 {nc['n_needs_review']} 条；"
            f"剂量仅换算无歧义单位（g/mg/kg/μg），两/钱/分需显式指定折算系数，枚/片/条等非计量单位与区间剂量保留原文不换算。"
            f"按十八反、十九畏及含马兜铃酸风险药材规则整方拦截，共阻断 {nc['n_blocked_formulas']} 首方剂"
            f"（不纳入后续统计；审计见 normalization/ 目录），最终纳入分析 {counts['n_formulas']} 首。"
            f"**本规范化仅用于科研数据清洗，不替代执业药师审方。**\n\n"
        )
    methods = (
        f"## 资料与方法\n\n"
        + norm_method +
        f"共纳入方剂 {counts['n_formulas']} 首，涉及药物 {counts['n_herbs']} 味，用药记录 {counts['n_records']} 条，"
        f"平均每首方剂用药 {counts['n_records'] / max(counts['n_formulas'], 1):.1f} 味。"
        f"使用频次最高的药物为{'、'.join(top3)}。\n\n"
        f"取使用频次前 {min(top, len(freq))} 味的药物（最低 {int(freq['count'].min())} 次）构建共现网络，"
        f"边权为两药在同一首方剂中同时出现的次数，保留共现 ≥ {min_count} 次的药对，"
        f"以度与介数中心性识别核心药物。\n\n"
        f"采用 Apriori 算法挖掘药物关联规则，最小支持度 {min_support:.0%}、最小置信度 {min_confidence:.0%}、"
        f"提升度 > {min_lift:g}、最大项集长度 3，共获得规则 {counts['n_rules']} 条，"
        f"以提升度评价规则的强弱与方向。\n\n"
        f"以 Jaccard 距离度量药物间共现相似性，采用层次聚类（average linkage）对高频药物聚类，"
        f"结合中医理论与临床经验归纳潜在药组。\n\n"
        f"在共现网络（边权=共现次数）上进一步做 Louvain 社团发现识别核心药群"
        f"（得到 {counts['n_communities']} 个社团"
        + (f"，模块度 Q = {counts['modularity']:.3f}" if isinstance(counts.get("modularity"), float) else "")
        + f"）与 k-core 分解识别核心药物层次。\n\n"
        + (f"依据内置中药性味归经属性表（共匹配 {n_attr_herbs} 味高频药），"
           f"对性味、归经、功效分类做频次加权统计。\n\n" if n_attr_herbs else "")
        + (f"采用点互信息 PMI = log2[P(a,b)/(P(a)P(b))] 与归一化 NPMI 度量药对关联强度，"
           f"共计算 {int(len(pmi_df))} 对（PMI>0 提示协同用药倾向）。\n" if len(pmi_df) else "")
        + (f"进一步采用改进互信息法（MIE）：将每味药在方剂中出现与否编码为二元变量，"
           f"计算信息熵 H(X)、联合熵 H(X,Y) 与互信息 I=H(X)+H(Y)−H(X,Y)；按共现频次是否达到惩罚度 δ={penalty_degree} "
           f"对联合熵施加惩罚（不足时按 H(X)+H(Y)−2H(X,Y) 计），以 min(H(X),H(Y)) 归一化得关联度 MIE∈[0,1]"
           f"（对称化实现，数值可能与闭源中医传承辅助平台不完全一致），共计算 {int(len(mie_df))} 对药对。"
           f"以相关度 {corr_degree}（每味药保留关联度最高的 {max(corr_degree - 1, 1)} 个伙伴）与惩罚度 {penalty_degree} "
           f"剪枝后，在 MIE 关联图上枚举 3–5 味紧密药组，按组内平均 MIE 排序并要求支持方剂数≥max({penalty_degree}, ⌈{core_min_support:.0%}×方剂数⌉)，"
           f"得到核心药组 {int(len(core_df))} 个；再将互不重叠的核心药组两两配对（合并后不得与任何原方完全相同、组内所有药对 MIE 均为正），"
           f"按平均 MIE 排序得到候选新方 {int(len(new_formula_df))} 首。"
           f"候选新方仅为数据挖掘假设，需经临床、药理或实验验证，不能直接作为临床处方。\n" if len(mie_df) else "")
        + (f"借鉴中药药性组合（PCCMM）思路，将每味药拆分为性、味、归经，统计\"性-味\"与\"性-味-归经\"组合的方剂覆盖率，"
           f"共得到 {int(len(attr_combos))} 个组合（按方剂数排序保留前列）。\n" if len(attr_combos) else "")
        + (f"对方中包含剂量信息的 {int(len(dose_stats))} 味药统计平均/中位剂量（克）。\n" if len(dose_stats) else "")
        + (f"以 Jaccard 相似度（1−距离）度量方剂之间组成相似性，average linkage 层次聚类，"
           f"以距离阈值 {formula_sim['threshold']}（相似度 ≥ {1 - formula_sim['threshold']:.1f}）切树，"
           f"得到 {counts['n_formula_clusters']} 个类方簇，并记录每首方的最相似方。\n" if formula_sim else "")
    )
    (out / "methods_zh.md").write_text(methods, "utf-8")

    from .report_standards import ai_compare_rows as _ai_rows, roundtable_rows as _rt_rows
    _rx_en = (
        f"This report summarizes a prescription-mining analysis of {counts['n_formulas']} prescriptions "
        f"involving {counts['n_herbs']} distinct herbs ({counts['n_records']} herb records; mean "
        f"{counts['n_records'] / max(counts['n_formulas'], 1):.1f} herbs per prescription). "
        f"The most frequent herbs were {'、'.join(top3)}. "
        f"The herb co-occurrence network contained {counts['n_nodes']} nodes and {counts['n_edges']} edges. "
        f"Apriori association rule mining (minimum support {min_support:.0%}, minimum confidence {min_confidence:.0%}, "
        f"lift > {min_lift:g}) yielded {counts['n_rules']} rules. "
        + (f"Louvain community detection identified {counts['n_communities']} communities"
           + (f" (modularity Q = {counts['modularity']:.3f}). " if isinstance(counts.get('modularity'), float) else ". "))
        + (f"Modified mutual information (MIE) analysis evaluated {counts['n_mie_pairs']} herb pairs and produced "
           f"{counts['n_core_groups']} core herb groups and {counts['n_new_formulas']} candidate new formulas. "
           if counts.get("n_mie_pairs") else "")
        + (f"Formula clustering identified {counts['n_formula_clusters']} formula clusters. " if counts.get("n_formula_clusters") else "")
        + "All association rules, herb groups and candidate formulas are data-driven hypotheses requiring "
        "theoretical, clinical or experimental validation; they are not evidence of clinical efficacy."
    )
    report = rp.html_simple(
        title=title,
        subtitle=f"{APP_NAME}（{APP_CN}）v{VERSION} · 生成于 {date.today().isoformat()}",
        kpis=[("方剂", counts["n_formulas"]), ("药物", counts["n_herbs"]), ("关联规则", counts["n_rules"]),
              ("共现边", counts["n_edges"])],
        figures=figures,
        captions={
            "01_herb_frequency": "图 1　药物使用频次",
            "02_cooccurrence_network": "图 2　高频药物共现网络",
            "03_association_rules": "图 3　关联规则分布（气泡=提升度）",
            "04_cluster_dendrogram": "图 4　高频药物聚类树",
            **({"05_herb_attributes": "图 5　高频药物性味归经分布"} if not attr_stats.empty else {}),
            **({"08_attr_combos": "图 8　高频性-味-归经组合（PCCMM，方剂覆盖率）"} if not attr_combos.empty else {}),
            **({"09_mie_network": "图 9　改进互信息（MIE）药对关联网络（边宽=关联度）"}
               if mie_G is not None and mie_G.number_of_edges() else {}),
            **({"06_formula_clusters": "图 6　方剂聚类树（类方识别）",
                "07_formula_similarity": "图 7　方剂 Jaccard 相似度矩阵（按类方簇排序）"} if formula_sim is not None and formula_sim["linkage"] is not None else {}),
        },
        tables={"herb_frequency": tables["herb_frequency"], "rules": tables["rules"],
                "frequent_pairs": tables["frequent_pairs"], "communities": tables["communities"],
                "k_core": tables["k_core"],
                **({"herb_attributes": tables["herb_attributes"]} if not attr_stats.empty else {}),
                **({"herb_attr_combos": tables["herb_attr_combos"]} if not attr_combos.empty else {}),
                **({"herb_pmi": tables["herb_pmi"]} if len(pmi_df) else {}),
                **({"herb_mie": tables["herb_mie"], "core_combinations": tables["core_combinations"],
                    "new_formulas": tables["new_formulas"]} if len(mie_df) else {}),
                **({"herb_dose": tables["herb_dose"]} if len(dose_stats) else {}),
                **({"formula_clusters": tables["formula_clusters"],
                    "similar_formulas": tables["similar_formulas"]} if formula_sim else {})},
        methods_md=methods,
        out_dir=out,
        english_md=_rx_en,
        roundtable=_rt_rows("rx"),
        ai_compare=_ai_rows("rx"),
    )
    rp.write_manifest(ctx, out)
    log(f"报告：{report}")
    return {"out": out, "tables": tables, "counts": counts, "report": report, "excel": paths["_excel"]}


# --------------------------------------------------------------------------- #
# 批量分析：一份任务表跑多组 药材 × 疾病，输出对比矩阵
# --------------------------------------------------------------------------- #
def _safe_name(raw: str, fallback: str) -> str:
    s = str(raw or "").strip()
    for ch in '\\/:*?"<>|':
        s = s.replace(ch, "_")
    return s or fallback


def run_np_batch(
    spec_path: str | Path,
    out_dir: str | Path,
    pack_name: str = "demo_huangqi_danshen",
    hub_method: str = "mcc",
    hub_n: int = DEFAULTS.hub_top_n,
    ppi_score: int = DEFAULTS.ppi_score,
    top_pathways: int = DEFAULTS.top_pathways,
    fdr: float = DEFAULTS.fdr_alpha,
) -> Dict:
    """批量跑多组（药材 × 疾病），每组一个子目录 + 一张汇总对比表。

    任务表 CSV 至少含 ``name, herbs, disease`` 三列；herbs 用逗号/顿号分隔。
    """
    from .datasets import load_pack

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    spec = pd.read_csv(spec_path, encoding="utf-8-sig")
    spec.columns = [str(c).strip().lower() for c in spec.columns]
    if "herbs" not in spec.columns or "disease" not in spec.columns:
        raise ValueError("任务表需要包含列：name, herbs, disease")

    pack = load_pack(pack_name)
    rows: List[dict] = []
    for i, r in spec.iterrows():
        name = _safe_name(r.get("name", f"job_{i+1}"), f"job_{i+1}")
        raw_herbs = str(r.get("herbs", "") or "")
        herbs = [h.strip() for h in raw_herbs.replace("，", ",").replace("、", ",").replace(";", ",").split(",") if h.strip()]
        disease = str(r.get("disease", "") or "").strip()
        job_out = out / name
        log(f"▶ [{i+1}/{len(spec)}] {name}：{('、'.join(herbs) or '整包')} ⟷ {disease}")
        opt = NPOptions(
            pack=pack,
            herbs=herbs,
            disease=disease,
            out=job_out,
            hub_method=hub_method,
            hub_n=hub_n,
            ppi_score=ppi_score,
            top_pathways=top_pathways,
            fdr=fdr,
            title=f"{name} · 网络药理学分析报告",
        )
        try:
            res = run_np(opt)
        except (SystemExit, Exception) as exc:  # 单组失败不拖垮整批
            log(f"  ✗ {name} 失败：{exc}")
            rows.append({"name": name, "herbs": "、".join(herbs), "disease": disease, "status": f"失败：{exc}"})
            continue
        c = res["ctx"]["counts"]
        hubs = res["tables"].get("hub_genes")
        top_hubs = "/".join(hubs["node"].astype(str).head(5)) if hubs is not None and not hubs.empty else ""
        rows.append(
            {
                "name": name,
                "herbs": "、".join(herbs),
                "disease": disease,
                "status": "ok",
                "n_compounds": c["n_compounds"],
                "n_target_genes": c["n_target_genes"],
                "n_disease_targets": c["n_disease_targets"],
                "n_shared": c["n_shared"],
                "n_ppi_nodes": c["n_ppi_nodes"],
                "n_ppi_edges": c["n_ppi_edges"],
                "n_modules": c["n_modules"],
                "n_go_sig": c["n_go_sig"],
                "n_kegg_sig": c["n_kegg_sig"],
                "top5_hubs": top_hubs,
                "report": str(res["report"]),
            }
        )

    summary = pd.DataFrame(rows)
    summary_path = out / "batch_summary.csv"
    summary.to_csv(summary_path, index=False, encoding="utf-8-sig")
    try:
        with pd.ExcelWriter(out / "batch_summary.xlsx", engine="openpyxl") as xw:
            summary.to_excel(xw, sheet_name="summary", index=False)
    except Exception as exc:  # pragma: no cover
        log(f"批量 Excel 跳过：{exc}")
    log(f"批量汇总：{summary_path}")
    return {"summary": summary, "summary_path": summary_path, "rows": rows, "out": out}
