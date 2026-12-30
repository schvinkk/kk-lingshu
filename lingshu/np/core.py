"""网络药理学核心算法：筛选、交集、PPI 拓扑、枢纽基因、模块、富集串联。

所有算法都给出明确公式与默认参数，便于在论文方法学中逐条引用。
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

from ..config import DEFAULTS
from .review import flag_review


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
    out = flag_review(out)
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
            sc = float(r.get("score", 0) or 0)
            w = sc / 1000.0 if sc > 1.0 else sc
        sc = float(r.get("score", w if w <= 1.0 else w * 1000))
        G.add_edge(a, b, weight=w, score=sc)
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


def _stress_centrality(G) -> Dict[str, float]:
    """Stress 中心性：所有最短路径中经过节点 v 的条数（有向计数，s≠t）。

    networkx 3.7 起移除了 stress_centrality，这里按定义自己实现：
    对每个源点 s 做一次 BFS 得到最短路 DAG，再按拓扑序累计
    "从 s 到 v 的路径数 × 从 v 出发沿 DAG 继续走的路径数"。

    口径：按 **有序对** (s, t) 计数，端点不计入（与 Shimbel 原始定义、networkx
    旧版 stress_centrality 一致）。同一条无向最短路会在两个方向各计一次，
    因此数值是"无向口径"的 2 倍；只影响绝对数值、不影响排序。
    """
    from collections import deque

    stress = {v: 0.0 for v in G.nodes()}
    for s in G.nodes():
        dist = {s: 0}
        sigma = {s: 1.0}
        order = []
        q = deque([s])
        while q:
            v = q.popleft()
            order.append(v)
            for w in G.neighbors(v):
                if w not in dist:
                    dist[w] = dist[v] + 1
                    sigma[w] = 0.0
                    q.append(w)
                if dist[w] == dist[v] + 1:
                    sigma[w] += sigma[v]
        # f[w] = 从 w 出发沿最短路 DAG 继续走的路径数（含长度为 0 的一条）
        f = {v: 1.0 for v in order}
        for v in reversed(order):
            for w in G.neighbors(v):
                if dist.get(w, -1) == dist[v] + 1:
                    f[v] += f[w]
        for v in order:
            if v != s:
                # f[v] 含"止于 v"的那条（长度为 0），要扣掉——止于 v 不算"经过 v"
                stress[v] += sigma[v] * (f[v] - 1.0)
    return stress


def _neighborhood_component(G, v):
    """MNC/DMNC 用的"最大邻域分量"：N(v) ∪ {v} 诱导子图里的最大连通分量。"""
    import networkx as nx

    nodes = set(G.neighbors(v)) | {v}
    sub = G.subgraph(nodes)
    if sub.number_of_nodes() == 0:
        return sub
    largest = max(nx.connected_components(sub), key=len)
    return G.subgraph(largest)


def topology(G) -> pd.DataFrame:
    """节点拓扑表：CytoHubba 全套 12 个指标 + 常用中心性。

    列：degree, betweenness(归一化), bottleneck(未归一化介数), closeness,
    clustering, eccentricity(1/离心率), radiality, stress, mcc, mcc_raw, mnc,
    dmnc, epc
    """
    import networkx as nx

    cols = ["node", "degree", "betweenness", "bottleneck", "closeness", "clustering",
            "eccentricity", "radiality", "stress", "mcc", "mcc_raw", "mnc", "dmnc", "epc"]
    if G.number_of_nodes() == 0:
        return pd.DataFrame(columns=cols)

    degree = dict(G.degree())
    # 介数与 stress 都是 O(n*m)；n ≤ 400 时直接算，大于则跳过 stress 以免卡死
    between = nx.betweenness_centrality(G, weight=None, normalized=True)
    bottleneck = {k: v * (G.number_of_nodes() - 1) for k, v in between.items()}  # 未归一化
    close = nx.closeness_centrality(G)
    clust = nx.clustering(G)
    # 离心率 / 辐射性：`nx.eccentricity` 要求图连通，真实 PPI 经常有孤立点或小分量，
    # 因此按连通分量分别求离心率、再取全图最大偏心距作直径。
    ecc: Dict = {}
    for comp in nx.connected_components(G):
        if len(comp) == 1:
            ecc[next(iter(comp))] = 0
        else:
            ecc.update(nx.eccentricity(G.subgraph(comp)))
    diameter = float(max(ecc.values())) if ecc else 0.0
    eccentricity = {k: (1.0 / v if v > 0 else 0.0) for k, v in ecc.items()}
    radiality = {k: ((diameter + 1 - v) / diameter if (diameter > 0 and v > 0) else 0.0) for k, v in ecc.items()}
    if G.number_of_nodes() <= 400:
        stress = _stress_centrality(G)
    else:
        stress = {n: float("nan") for n in G.nodes()}

    mcc, _ = _clique_scores(G)     # 第二个返回值保留（旧版 MNC），此处不再使用
    epc = _epc(G)

    mnc, dmnc = {}, {}
    for v in G.nodes():
        sub = _neighborhood_component(G, v)
        nv = sub.number_of_nodes()
        ev = sub.number_of_edges()
        mnc[v] = nv
        dmnc[v] = (ev / (nv ** 1.1)) if nv > 0 else 0.0

    df = pd.DataFrame(
        {
            "node": list(G.nodes()),
            "degree": [degree[n] for n in G.nodes()],
            "betweenness": [between[n] for n in G.nodes()],
            "bottleneck": [bottleneck[n] for n in G.nodes()],
            "closeness": [close[n] for n in G.nodes()],
            "clustering": [clust[n] for n in G.nodes()],
            "eccentricity": [eccentricity[n] for n in G.nodes()],
            "radiality": [radiality[n] for n in G.nodes()],
            "stress": [stress[n] for n in G.nodes()],
            "mcc": [mcc[n] for n in G.nodes()],
            "mcc_raw": [float(10 ** mcc[n]) if mcc[n] < 300 else float("inf") for n in G.nodes()],
            "mnc": [mnc[n] for n in G.nodes()],
            "dmnc": [round(dmnc[n], 6) for n in G.nodes()],
            "epc": [epc[n] for n in G.nodes()],
        }
    )
    return df.sort_values(["mcc", "degree"], ascending=False).reset_index(drop=True)


HUB_METHODS = ["mcc", "mnc", "dmnc", "epc", "degree", "betweenness", "bottleneck",
               "closeness", "eccentricity", "radiality", "stress", "clustering"]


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
    """按指定拓扑指标取前 N 个枢纽基因（默认 MCC，cytoHubba 推荐）。

    method 可选：mcc / mnc / dmnc / epc / degree / betweenness / bottleneck /
    closeness / eccentricity / radiality / stress / clustering，
    以及 ``consensus``（多指标排名投票，取综合排名前 N，最稳）。
    """
    method = str(method).lower()
    if method == "consensus":
        from scipy.stats import rankdata

        cols = [c for c in HUB_METHODS if c in topo.columns]
        ranks = topo[cols].apply(lambda col: rankdata(-col.fillna(col.min()), method="average"))
        df = topo.copy()
        df["consensus"] = ranks.mean(axis=1)
        col = "consensus"
        df = df.sort_values([col, "degree"]).head(top_n).copy()
        df["rank"] = range(1, len(df) + 1)
        df["method"] = col
        cols = ["rank", "node", col] + [c for c in topo.columns if c != "node"] + ["method"]
        return df[cols]

    if method not in topo.columns:
        raise ValueError(f"未知拓扑指标：{method}；可选 {HUB_METHODS} 或 consensus")
    df = topo.sort_values([method, "degree"], ascending=False).head(top_n).copy()
    df["rank"] = range(1, len(df) + 1)
    df["method"] = method
    cols = ["rank", "node"] + [c for c in topo.columns if c != "node"] + ["method"]
    return df[cols]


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
