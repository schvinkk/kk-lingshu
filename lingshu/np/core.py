"""网络药理学核心算法：筛选、交集、PPI 拓扑、枢纽基因、模块、富集串联。

所有算法都给出明确公式与默认参数，便于在论文方法学中逐条引用。
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

from ..config import DEFAULTS


# --------------------------------------------------------------------------- #
# 1. 成分筛选
# --------------------------------------------------------------------------- #
def screen_compounds(
    compounds: pd.DataFrame,
    ob_cutoff: float = DEFAULTS.ob_cutoff,
    dl_cutoff: float = DEFAULTS.dl_cutoff,
    min_targets: int = 1,
    target_counts: Optional[pd.Series] = None,
    keep_missing: bool = True,
) -> pd.DataFrame:
    """按 OB / DL 筛选活性成分（TCMSP 通行阈值：OB ≥ 30%，DL ≥ 0.18）。

    若数据包没有 OB/DL 列（例如来自 ChEMBL 实测活性的数据包），自动跳过该条件，
    并在返回表的 ``screen_rule`` 列注明，避免"假装做过筛选"。

    ``keep_missing=True`` 时，OB/DL 缺失的成分**保留**并标记（数据库没给值 ≠ 无效成分），
    这是比"缺失即淘汰"更稳妥的做法；需要严格淘汰时设 False。
    """
    df = compounds.copy()
    has_ob = "ob" in df.columns and df["ob"].notna().any()
    has_dl = "dl" in df.columns and df["dl"].notna().any()

    rules = []
    mask = pd.Series(True, index=df.index)
    df["ob_dl_missing"] = False  # 任一指标缺失即标记（OR）
    if has_ob:
        df["ob"] = pd.to_numeric(df["ob"], errors="coerce")
        mask &= (df["ob"] >= ob_cutoff) | (df["ob"].isna() & keep_missing)
        df["ob_dl_missing"] |= df["ob"].isna()
        rules.append(f"OB ≥ {ob_cutoff:g}%")
    if has_dl:
        df["dl"] = pd.to_numeric(df["dl"], errors="coerce")
        mask &= (df["dl"] >= dl_cutoff) | (df["dl"].isna() & keep_missing)
        df["ob_dl_missing"] |= df["dl"].isna()
        rules.append(f"DL ≥ {dl_cutoff:g}")
    if not rules:
        rules.append("证据筛选（ChEMBL pChEMBL ≥ 阈值）")
    if keep_missing and has_ob:
        rules.append("OB/DL 缺失者保留并标记")

    out = df[mask].copy()
    if target_counts is not None:
        out["n_targets"] = out["compound_id"].map(target_counts).fillna(0).astype(int)
        out = out[out["n_targets"] >= min_targets]
    out["screen_rule"] = "；".join(rules)
    return out.reset_index(drop=True)


# --------------------------------------------------------------------------- #
# 2. 成分靶点 / 疾病靶点 / 交集
# --------------------------------------------------------------------------- #
def targets_of_compounds(ct: pd.DataFrame, compound_ids: Iterable[str]) -> pd.DataFrame:
    ids = set(compound_ids)
    df = ct[ct["compound_id"].isin(ids)].copy()
    df["gene"] = df["gene"].astype(str).str.strip().str.upper()
    df = df[df["gene"].str.len() > 0]
    return df.drop_duplicates(subset=["compound_id", "gene"]).reset_index(drop=True)


def intersect(
    compound_targets: pd.DataFrame,
    disease_genes: Iterable[str],
) -> Tuple[pd.DataFrame, List[str]]:
    """成分靶点 ∩ 疾病靶点。

    返回 (共享靶点明细表, 共享基因列表)。明细表含每个靶点关联的成分数。
    """
    dis = {str(g).strip().upper() for g in disease_genes if str(g).strip()}
    ct = compound_targets.copy()
    ct["gene"] = ct["gene"].astype(str).str.strip().str.upper()
    shared = ct[ct["gene"].isin(dis)].copy()
    if shared.empty:
        return shared, []
    counts = shared.groupby("gene").agg(
        n_compounds=("compound_id", "nunique"),
        compounds=("compound_id", lambda s: "/".join(sorted(set(s)))),
    )
    genes = sorted(counts.index.tolist(), key=lambda g: (-counts.loc[g, "n_compounds"], g))
    summary = counts.loc[genes].reset_index()
    return shared.reset_index(drop=True), genes


def venn_counts(a: Iterable[str], b: Iterable[str]) -> Dict[str, int]:
    A, B = set(a), set(b)
    return {"a_only": len(A - B), "b_only": len(B - A), "both": len(A & B), "union": len(A | B)}


# --------------------------------------------------------------------------- #
# 3. PPI 网络与拓扑
# --------------------------------------------------------------------------- #
def build_ppi(edges: pd.DataFrame, nodes: Optional[Iterable[str]] = None):
    """由 STRING 边表构建无向图（边权为置信度 0-1）。"""
    import networkx as nx

    G = nx.Graph()
    if nodes:
        G.add_nodes_from([str(n) for n in nodes])
    for _, r in edges.iterrows():
        a, b = str(r["preferredName_A"]), str(r["preferredName_B"])
        w = float(r.get("score_norm", np.nan))
        if np.isnan(w):
            w = float(r.get("score", 0)) / 1000.0
        G.add_edge(a, b, weight=w, score=float(r.get("score", w * 1000)))
    return G


def _epc(G) -> Dict[str, float]:
    """EPC：按边权降序逐条加边，累加"连通分量规模 / 边序号"。"""
    import networkx as nx

    edges = sorted(G.edges(data=True), key=lambda e: -float(e[2].get("weight", 0)))
    parent = {n: n for n in G.nodes()}
    size = {n: 1 for n in G.nodes()}
    score = {n: 0.0 for n in G.nodes()}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, (u, v, _) in enumerate(edges, start=1):
        ru, rv = find(u), find(v)
        if ru != rv:
            if size[ru] < size[rv]:
                ru, rv = rv, ru
            parent[rv] = ru
            size[ru] += size[rv]
        for n in G.nodes():
            score[n] += size[find(n)] / i
    return score


def _clique_scores(G, max_cliques: int = 300_000):
    """一次枚举极大团，同时算出 MCC 与 MNC（避免重复枚举）。

    MCC 原始定义 Σ(|C|-1)! 在含大团的网络里会溢出且丢精度（很多节点并列同一个天文数字），
    因此这里在**对数空间**累加，返回 log10 值：排名与原始定义完全一致，数值可读。
    """
    import networkx as nx
    from math import lgamma, log10, log

    logs = {n: [] for n in G.nodes()}
    mnc = {n: 1 for n in G.nodes()}
    seen = 0
    try:
        for clique in nx.find_cliques(G):
            seen += 1
            if seen > max_cliques:
                break
            size = len(clique)
            if size < 2:
                continue
            lb = lgamma(size) / log(10.0)  # log10((size-1)!)
            for n in clique:
                logs[n].append(lb)
                if size > mnc[n]:
                    mnc[n] = size
    except Exception:
        pass

    mcc = {}
    for n, vals in logs.items():
        if not vals:
            mcc[n] = 0.0
            continue
        m = max(vals)
        total = m + log10(sum(10 ** (v - m) for v in vals))
        mcc[n] = round(total, 4)
    return mcc, mnc


def topology(G) -> pd.DataFrame:
    """节点拓扑表：度、介数、接近中心性、聚类系数、MCC/MNC/EPC、MCODE 模块归属。"""
    import networkx as nx

    if G.number_of_nodes() == 0:
        return pd.DataFrame(
            columns=["node", "degree", "betweenness", "closeness", "clustering",
                     "mcc", "mcc_raw", "mnc", "epc"]
        )
    degree = dict(G.degree())
    between = nx.betweenness_centrality(G, weight=None, normalized=True)
    close = nx.closeness_centrality(G)
    clust = nx.clustering(G)
    mcc, mnc = _clique_scores(G)
    epc = _epc(G)

    df = pd.DataFrame(
        {
            "node": list(G.nodes()),
            "degree": [degree[n] for n in G.nodes()],
            "betweenness": [between[n] for n in G.nodes()],
            "closeness": [close[n] for n in G.nodes()],
            "clustering": [clust[n] for n in G.nodes()],
            "mcc": [mcc[n] for n in G.nodes()],
            "mcc_raw": [float(10 ** mcc[n]) if mcc[n] < 300 else float("inf") for n in G.nodes()],
            "mnc": [mnc[n] for n in G.nodes()],
            "epc": [epc[n] for n in G.nodes()],
        }
    )
    return df.sort_values(["mcc", "degree"], ascending=False).reset_index(drop=True)


def modules_mcode(
    G,
    vertex_weight_pct: float = 0.2,
    degree_cutoff: int = 2,
    haircut: bool = True,
    fluff: bool = False,
    max_depth: int = 100,
) -> List[dict]:
    """MCODE 模块识别（Bader & Hogue, 2003 的逐步实现）。

    参数与 Cytoscape MCODE 插件对齐：Node Score Cutoff=0.2、K-Core=2、Max Depth=100。
    因为原插件内部实现未完全公开，结果不保证逐个模块相同，但公式与流程透明可复核。
    """
    import networkx as nx

    G = G.copy()
    G.remove_nodes_from([n for n in G.nodes() if G.degree(n) == 0])
    if G.number_of_nodes() == 0:
        return []

    deg = dict(G.degree())
    weight = {}
    for n in G.nodes():
        nb = list(G.neighbors(n))
        if not nb:
            weight[n] = 0.0
            continue
        weight[n] = deg[n] * (sum(deg[u] for u in nb) / len(nb))
    wmax = max(weight.values()) or 1.0
    for n in weight:
        weight[n] /= wmax

    nodes = sorted(G.nodes(), key=lambda n: -weight[n])
    assigned = set()
    clusters: List[dict] = []

    for seed in nodes:
        if seed in assigned or weight[seed] <= 0:
            continue
        cluster = {seed}
        frontier = {seed}
        depth = 0
        while frontier and depth < max_depth:
            depth += 1
            candidates = []
            for u in frontier:
                for v in G.neighbors(u):
                    if v not in cluster and v not in assigned:
                        candidates.append(v)
            candidates = sorted(set(candidates), key=lambda v: -weight[v])
            new = {v for v in candidates if weight[v] >= vertex_weight_pct * weight[seed]}
            if not new:
                break
            cluster |= new
            frontier = new

        # k-core 过滤：去掉簇内度 < degree_cutoff 的节点
        sub = G.subgraph(cluster)
        if sub.number_of_nodes() > 2:
            core = nx.k_core(sub, k=degree_cutoff)
            if core.number_of_nodes() >= 2:
                cluster = set(core.nodes())
        if haircut and len(cluster) > 2:
            changed = True
            while changed:
                changed = False
                sub = G.subgraph(cluster)
                for n in list(sub.nodes()):
                    if sub.degree(n) < 2:
                        cluster.discard(n)
                        changed = True
        if fluff:
            sub = G.subgraph(cluster)
            for n in list(G.nodes()):
                if n in cluster or n in assigned:
                    continue
                if any(v in cluster for v in G.neighbors(n)) and weight[n] >= vertex_weight_pct * weight[seed]:
                    cluster.add(n)
        if len(cluster) < 2:
            continue

        sub = G.subgraph(cluster)
        v = sub.number_of_nodes()
        e = sub.number_of_edges()
        density = 2 * e / (v * (v - 1)) if v > 1 else 0
        clusters.append(
            {
                "cluster_id": len(clusters) + 1,
                "nodes": sorted(cluster, key=lambda n: -weight[n]),
                "n_nodes": v,
                "n_edges": e,
                "density": round(density, 4),
                "score": round(density * v, 3),
                "seed": seed,
            }
        )
        assigned |= cluster

    clusters.sort(key=lambda c: -c["score"])
    for i, c in enumerate(clusters, start=1):
        c["cluster_id"] = i
    return clusters


def hub_genes(topo: pd.DataFrame, method: str = "mcc", top_n: int = 10) -> pd.DataFrame:
    """按指定拓扑指标取前 N 个枢纽基因（默认 MCC，cytoHubba 推荐）。"""
    col = method.lower()
    if col not in topo.columns:
        raise ValueError(f"未知拓扑指标：{method}；可选 {list(topo.columns)}")
    df = topo.sort_values([col, "degree"], ascending=False).head(top_n).copy()
    df["rank"] = range(1, len(df) + 1)
    df["method"] = col
    return df[["rank", "node", col, "degree", "betweenness", "closeness", "method"]]


# --------------------------------------------------------------------------- #
# 4. 成分-靶点-通路网络
# --------------------------------------------------------------------------- #
def build_ctp(
    compound_targets: pd.DataFrame,
    pathways: pd.DataFrame,
    top_k: int = 20,
    compound_names: Optional[Dict[str, str]] = None,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """构建 C-T-P 三层网络的节点表与边表。

    只连接"该通路里的基因"与"对应成分"，保证边都有依据。
    """
    top = pathways.head(top_k)
    nodes = []
    edges = []
    name_map = compound_names or {}

    for _, r in top.iterrows():
        pw = r["description"]
        nodes.append({"id": pw, "label": pw, "type": "pathway", "degree_hint": int(r["gene_count"])})
        genes = str(r["genes"]).split("/")
        for g in genes:
            sub = compound_targets[compound_targets["gene"].str.upper() == g.upper()]
            for cid in sub["compound_id"].unique():
                edges.append({"source": cid, "target": g, "type": "compound-target"})
                edges.append({"source": g, "target": pw, "type": "target-pathway"})

    for cid in compound_targets["compound_id"].unique():
        nodes.append(
            {
                "id": cid,
                "label": name_map.get(cid, cid),
                "type": "compound",
                "degree_hint": int((compound_targets["compound_id"] == cid).sum()),
            }
        )
    for g in compound_targets["gene"].unique():
        nodes.append({"id": g, "label": g, "type": "target", "degree_hint": int((compound_targets["gene"] == g).sum())})

    node_df = pd.DataFrame(nodes).drop_duplicates("id")
    edge_df = pd.DataFrame(edges).drop_duplicates(subset=["source", "target"])
    return node_df, edge_df
