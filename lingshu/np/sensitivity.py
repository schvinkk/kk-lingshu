"""参数敏感性分析：换阈值/换 PPI 置信度，结论稳不稳？

《网络药理学评价方法指南》（SCM 0061—2021）B3.4.2 明确要求：
"有参数选择的分析算法必要时应提供敏感性分析结果"。

做法：以基线参数为中心，分别扰动成分筛选阈值（OB/DL）与 PPI 置信度，
其余流程不变，比较每一档的：成分数、共同靶点数、PPI 规模、显著 KEGG 数、
枢纽基因 TopN 与基线的重合度（Jaccard）、Top5 通路与基线的重合度。
输出 `sensitivity.csv`、`figures/09_sensitivity.png`、`sensitivity.md` 与 HTML。
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd


def _log(msg: str) -> None:
    print(f"[灵素] {msg}", file=sys.stderr, flush=True)


def _resolve_disease(pack, disease: str, disease_genes: Optional[Sequence[str]], merge: str) -> Tuple[set, str]:
    from ..sources import opentargets
    from ..pipeline import load_disease_gene_files

    if disease_genes:
        genes = set(load_disease_gene_files(disease_genes, merge=merge))
        return genes, f"自备列表（{len(disease_genes)} 文件）"
    if not pack.disease_targets.empty:
        dis = pack.disease_targets.copy()
        return set(dis["gene"].astype(str).str.upper()), "数据包"
    hit = opentargets.resolve_disease(disease)
    if not hit:
        raise SystemExit(opentargets.disease_error_message(disease))
    dis = opentargets.disease_targets(hit["id"], size=1500, max_targets=1200)
    return set(dis["gene"].astype(str).str.upper()), f"Open Targets ({hit['id']})"


def _jaccard(a: Sequence[str], b: Sequence[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 1.0
    return len(sa & sb) / max(len(sa | sb), 1)


def build_scenarios(ob: float, dl: float, ppi_score: int) -> List[Tuple[str, float, float, int, bool]]:
    """敏感性分析的标准场景表：(标签, ob, dl, ppi_score, 是否剔除复核标记成分)。

    "剔除复核成分"是 v0.19.8 起的标准场景：把人工复核清单（初级代谢物/溶剂/跨药材错配）
    命中的成分整批去掉后重跑，用来回答"结论是不是靠那些可疑成分撑起来的"。
    """
    return [
        (f"基线 OB≥{ob:g}% DL≥{dl:g} · STRING {ppi_score}", ob, dl, ppi_score, False),
        ("剔除复核成分（成分可信度口径）", ob, dl, ppi_score, True),
        (f"放宽 OB≥{max(ob - 10, 5):g}%", max(ob - 10, 5), dl, ppi_score, False),
        (f"放宽 DL≥{max(dl - 0.04, 0.05):g}", ob, round(max(dl - 0.04, 0.05), 2), ppi_score, False),
        (f"收紧 OB≥{ob + 10:g}%", ob + 10, dl, ppi_score, False),
        (f"收紧 DL≥{dl + 0.04:g}", ob, round(dl + 0.04, 2), ppi_score, False),
        (f"PPI 中置信 {ppi_score + 300}", ob, dl, ppi_score + 300, False),
        (f"PPI 高置信 {min(ppi_score + 500, 900)}", ob, dl, min(ppi_score + 500, 900), False),
    ]


def run_sensitivity(
    pack_name: str,
    herbs: Optional[Sequence[str]],
    disease: str,
    out: str | Path,
    disease_genes: Optional[Sequence[str]] = None,
    disease_merge: str = "union",
    ob: float = 30.0,
    dl: float = 0.18,
    ppi_score: int = 400,
    hub_method: str = "mcc",
    hub_n: int = 10,
    fdr: float = 0.05,
) -> Dict:
    from ..datasets import load_pack
    from ..sources import genesets, string
    from ..viz import plots, theme
    from .. import report as rp
    from ..np import core

    out = Path(out)
    (out / "tables").mkdir(parents=True, exist_ok=True)
    (out / "figures").mkdir(parents=True, exist_ok=True)

    pack = load_pack(pack_name)
    data = pack.subset_herbs(list(herbs)) if herbs else pack
    ct_all = data.compound_targets
    counts_per_compound = ct_all.groupby("compound_id")["gene"].nunique()
    dis_genes, dis_src = _resolve_disease(pack, disease, disease_genes, disease_merge)
    _log(f"敏感性分析：数据包 {data.name}，疾病靶点 {len(dis_genes)} 个（{dis_src}）")

    # 数据包构建时可能已经按 OB 过滤（如 `lingshu data auto` 默认 OB≥30），
    # 这种情况下"放宽 OB"其实不会带来新成分，必须在表里写明，否则属于误导。
    _pack_ob = None
    try:
        _pack_ob = float((data.meta.get("filters") or {}).get("ob") or 0) or None
    except Exception:
        _pack_ob = None
    # 数据包是否提供 DL（SymMap 等来源不提供）：没有 DL 时"放宽/收紧 DL"其实不会筛掉任何成分
    _has_dl = bool("dl" in data.compounds.columns and data.compounds["dl"].notna().any())

    scenarios = build_scenarios(ob, dl, ppi_score)

    rows: List[dict] = []
    base_hubs: List[str] = []
    base_kegg: List[str] = []
    for i, (label, s_ob, s_dl, s_ppi, s_drop_review) in enumerate(scenarios):
        comps = core.screen_compounds(
            data.compounds, s_ob, s_dl, min_targets=1,
            target_counts=counts_per_compound, keep_missing=True,
        )
        n_review_dropped = 0
        if s_drop_review and not comps.empty and "review_flag" in comps.columns:
            n_review_dropped = int(comps["review_flag"].sum())
            comps = comps[~comps["review_flag"]].reset_index(drop=True)
        if comps.empty:
            rows.append({"scenario": label, "ob": s_ob, "dl": s_dl, "ppi_score": s_ppi, "note": "",
                         "n_review_dropped": n_review_dropped,
                         "n_compounds": 0, "n_target_genes": 0, "n_shared": 0,
                         "n_ppi_nodes": 0, "n_ppi_edges": 0, "n_kegg_sig": 0,
                         "hub_top": "", "hub_jaccard": 0.0, "kegg_jaccard": 0.0})
            continue
        ct = core.targets_of_compounds(ct_all, comps["compound_id"])
        tgenes = sorted(ct["gene"].unique())
        shared_df, shared = core.intersect(ct, dis_genes)
        edges = string.network(shared, score=s_ppi) if shared else pd.DataFrame()
        # 与主流程保持一致：剔除 STRING 名称歧义带来的外来节点
        edges, _ = string.filter_to(edges, shared) if not edges.empty else (edges, 0)
        G = core.build_ppi(edges, nodes=shared)
        topo = core.topology(G)
        hubs = core.hub_genes(topo, hub_method, hub_n) if not topo.empty else pd.DataFrame()
        kegg = genesets.enrich(shared, "KEGG", fdr_alpha=fdr) if shared else pd.DataFrame()
        sig = kegg[kegg["significant"]] if (not kegg.empty and "significant" in kegg) else pd.DataFrame()
        hub_list = hubs["node"].astype(str).tolist() if not hubs.empty else []
        kegg_list = sig.head(5)["description"].astype(str).tolist() if not sig.empty else []

        if i == 0:
            base_hubs, base_kegg = hub_list, kegg_list
        hub_j = 1.0 if i == 0 else _jaccard(base_hubs, hub_list)
        kegg_j = 1.0 if i == 0 else _jaccard(base_kegg, kegg_list)

        _note = ""
        if _pack_ob and s_ob < _pack_ob:
            _note = f"数据包构建时已按 OB≥{_pack_ob:g}% 过滤，本场景实际与基线相同"
        if (not _has_dl) and s_dl != dl:
            _note = (f"本数据包不含 DL 字段（来源未提供），DL 阈值 {s_dl:g} 实际未参与过滤，"
                     f"本场景结果与基线相同")
        if s_drop_review:
            _note = (f"剔除 {n_review_dropped} 个被人工复核清单标记的成分（初级代谢物/溶剂/跨药材错配等）后重跑；"
                     f"这是成分口径变更而非阈值扰动，Top 名单重合度下降属预期，重点看核心通路是否仍居前列"
                     f"（--compare-review 或 review_compare.md 给出逐条对照）"
                     if n_review_dropped else "本数据包没有被标记的成分，本场景与基线相同")
        rows.append({
            "scenario": label, "ob": s_ob, "dl": s_dl, "ppi_score": s_ppi, "note": _note,
            "n_review_dropped": n_review_dropped,
            "n_compounds": int(len(comps)), "n_target_genes": len(tgenes), "n_shared": len(shared),
            "n_ppi_nodes": int(G.number_of_nodes()), "n_ppi_edges": int(G.number_of_edges()),
            "n_kegg_sig": int(len(sig)),
            "hub_top": "/".join(hub_list[:5]),
            "hub_jaccard": round(hub_j, 3), "kegg_jaccard": round(kegg_j, 3),
        })
        _log(f"  [{i + 1}/{len(scenarios)}] {label}: 共同靶点 {len(shared)}，枢纽重合 {hub_j:.2f}，通路重合 {kegg_j:.2f}")

    df = pd.DataFrame(rows)
    df.to_csv(out / "tables" / "sensitivity.csv", index=False, encoding="utf-8-sig")

    # 图：左-规模随参数变化；右-与基线的重合度
    fig_path = out / "figures" / "09_sensitivity.png"
    try:
        _plot_sensitivity(df, fig_path)
    except Exception as exc:  # pragma: no cover
        _log(f"敏感性图跳过：{exc}")
        fig_path = None

    # 文字结论
    stable_lines = []
    for _, r in df.iloc[1:].iterrows():
        stable_lines.append(
            f"- {r['scenario']}：共同靶点 {r['n_shared']}（基线 {df.iloc[0]['n_shared']}），"
            f"枢纽基因重合 {r['hub_jaccard']:.0%}，Top5 通路重合 {r['kegg_jaccard']:.0%}"
            + (f"；注：{r['note']}" if str(r.get('note') or '') else "")
        )
    md = [
        "# 参数敏感性分析",
        "",
        f"生成日期：{date.today().isoformat()}；数据包：{data.name}；疾病靶点来源：{dis_src}（{len(dis_genes)} 个）。",
        "",
        f"基线：OB ≥ {ob:g}%、DL ≥ {dl:g}、STRING 置信度 {ppi_score}、枢纽基因方法 `{hub_method}`、BH q ≤ {fdr}。",
        "",
        "| 场景 | 成分 | 复核剔除 | 成分靶点 | 共同靶点 | PPI 节点 | PPI 边 | 显著 KEGG | 枢纽 Top5 | 枢纽重合 | 通路重合 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for _, r in df.iterrows():
        md.append(
            f"| {r['scenario']} | {r['n_compounds']} | {int(r.get('n_review_dropped') or 0)} | {r['n_target_genes']} | {r['n_shared']} | "
            f"{r['n_ppi_nodes']} | {r['n_ppi_edges']} | {r['n_kegg_sig']} | {r['hub_top']} | "
            f"{r['hub_jaccard']:.0%} | {r['kegg_jaccard']:.0%} |"
        )
    md += ["", "## 怎么读这张表", "", *stable_lines, "",
           "重合度 = 与基线 Top 名单的 Jaccard 指数（交集 / 并集）。一般经验："
           "枢纽重合 ≥ 0.6、通路重合 ≥ 0.6 说明结论对该参数不敏感；某档骤降则在方法学里说明阈值选择依据，"
           "并在讨论里限定结论适用范围。", "",
           "> 这是阈值扰动分析，不是统计显著性检验；它回答的是「换一档常见阈值，主要结论是否还成立」。"]
    (out / "sensitivity.md").write_text("\n".join(md), "utf-8")

    report = None
    try:
        figs = {"sensitivity": fig_path} if fig_path else {}
        report = rp.html_simple(
            title="网络药理学参数敏感性分析",
            subtitle=f"{data.name} · 基线 OB≥{ob:g}% DL≥{dl:g} · STRING {ppi_score}",
            kpis=[("场景数", len(df)), ("基线共同靶点", int(df.iloc[0]["n_shared"])),
                  ("基线显著 KEGG", int(df.iloc[0]["n_kegg_sig"]))],
            figures=figs,
            captions={"sensitivity": "图 1　参数扰动下网络规模与结论重合度"},
            tables={"敏感性结果": df},
            methods_md="\n".join(md),
            out_dir=out,
        )
    except Exception as exc:  # pragma: no cover
        _log(f"敏感性 HTML 报告跳过：{exc}")

    return {"out": out, "table": df, "report": report, "table_path": out / "tables" / "sensitivity.csv"}


def _plot_sensitivity(df: pd.DataFrame, out: Path) -> None:
    import matplotlib.pyplot as plt

    theme = __import__("lingshu.viz.theme", fromlist=["theme"])
    theme.setup_style()
    labels = [str(s).replace(" ", "\n", 1) for s in df["scenario"]]
    x = range(len(df))
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.4), gridspec_kw={"width_ratios": [1.15, 1]})

    ax = axes[0]
    ax.bar([i - 0.2 for i in x], df["n_shared"], width=0.4, color=theme.PALETTE["navy"], label="共同靶点")
    ax.bar([i + 0.2 for i in x], df["n_kegg_sig"], width=0.4, color=theme.PALETTE["blue"], label="显著 KEGG")
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels, rotation=35, ha="right", fontsize=6.8)
    ax.set_ylabel("数量")
    ax.set_title("网络规模随参数变化", fontsize=10)
    ax.legend(fontsize=7, frameon=False)
    ax.grid(axis="y", ls=":", lw=0.5, alpha=0.5)
    ax.set_axisbelow(True)

    ax = axes[1]
    d2 = df.iloc[1:]
    x2 = range(len(d2))
    ax.plot(list(x2), d2["hub_jaccard"], marker="o", color=theme.PALETTE["red"], label="枢纽基因重合度")
    ax.plot(list(x2), d2["kegg_jaccard"], marker="s", color=theme.PALETTE["green"], label="Top5 通路重合度")
    ax.axhline(0.6, color="#999999", ls="--", lw=0.8)
    ax.text(len(d2) - 0.5, 0.62, "0.6 参考线", ha="right", fontsize=6.5, color="#777777")
    ax.set_xticks(list(x2))
    ax.set_xticklabels([str(s).replace(" ", "\n", 1) for s in d2["scenario"]], rotation=35, ha="right", fontsize=6.8)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("与基线的 Jaccard 重合度")
    ax.set_title("结论相对基线的稳定性", fontsize=10)
    ax.legend(fontsize=7, frameon=False, loc="lower right")
    ax.grid(axis="y", ls=":", lw=0.5, alpha=0.5)
    ax.set_axisbelow(True)

    fig.tight_layout()
    theme.save(fig, out)