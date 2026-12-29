"""中药处方分析（数据挖掘）：频次、药对/角药、关联规则、共现网络、聚类。

方法学对应中医药数据挖掘论文的通行五件套：
1. 药物频次统计（用药频率 = 出现次数 / 方剂数）
2. 高频药物 → 共现网络（复杂网络分析，度/介数中心性找核心药）
3. 关联规则（Apriori：支持度 / 置信度 / 提升度）
4. 聚类分析（Jaccard 距离 + 层次聚类，发现药组）
5. 性味归经统计（若数据包含属性列）
"""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd


# --------------------------------------------------------------------------- #
# 读取
# --------------------------------------------------------------------------- #
def load_formulas(path: str | Path) -> pd.DataFrame:
    """读取方剂数据，统一成长表 (formula_id, formula_name, herb)。

    支持两种格式：
    * 长表：formula_id, formula_name, herb
    * 宽表：每行一个方剂，每列一味药（列名即药名）
    """
    p = Path(path).expanduser()
    if p.suffix.lower() in (".xlsx", ".xls"):
        df = pd.read_excel(p)
    else:
        df = pd.read_csv(p, sep=None, engine="python")

    cols = {c.lower().strip(): c for c in df.columns}
    if "herb" in cols and ("formula_id" in cols or "formula_name" in cols):
        out = pd.DataFrame(
            {
                "formula_id": df[cols.get("formula_id", cols.get("formula_name"))].astype(str),
                "formula_name": df[cols.get("formula_name", cols.get("formula_id"))].astype(str),
                "herb": df[cols["herb"]].astype(str).str.strip(),
            }
        )
    else:
        # 宽表：逐行展开
        rows = []
        for i, row in df.iterrows():
            name = str(row.iloc[0]) if len(row) else f"F{i+1}"
            for v in row.iloc[1:]:
                if pd.isna(v) or str(v).strip() == "":
                    continue
                rows.append({"formula_id": f"F{i+1}", "formula_name": name, "herb": str(v).strip()})
        out = pd.DataFrame(rows)

    out = out[(out["herb"] != "") & (out["herb"].str.lower() != "nan")]
    out = out.drop_duplicates(subset=["formula_id", "herb"]).reset_index(drop=True)
    if out.empty:
        raise ValueError(f"没有解析出任何方剂-药物记录：{p}")
    return out


def transactions(df: pd.DataFrame) -> List[set]:
    return [set(g["herb"]) for _, g in df.groupby("formula_id")]


# --------------------------------------------------------------------------- #
# 频次
# --------------------------------------------------------------------------- #
def herb_frequency(df: pd.DataFrame, top: Optional[int] = None) -> pd.DataFrame:
    n_formula = df["formula_id"].nunique()
    vc = df["herb"].value_counts()
    out = pd.DataFrame({"herb": vc.index, "count": vc.values})
    out["freq"] = out["count"] / max(n_formula, 1)
    out = out.sort_values(["count", "herb"], ascending=[False, True]).reset_index(drop=True)
    out.insert(0, "rank", range(1, len(out) + 1))
    return out.head(top) if top else out


# --------------------------------------------------------------------------- #
# Apriori
# --------------------------------------------------------------------------- #
def _support_map(trans: List[set], itemsets: Iterable[frozenset]) -> Dict[frozenset, int]:
    return {s: sum(1 for t in trans if s <= t) for s in itemsets}


def apriori(
    trans: List[set],
    min_support: float = 0.1,
    max_len: int = 3,
) -> Dict[int, pd.DataFrame]:
    """频繁项集挖掘（逐层候选生成 + 子集剪枝）。返回 {长度: 频繁项集表}。"""
    n = len(trans)
    min_count = max(1, int(np.ceil(min_support * n)))
    items = sorted({i for t in trans for i in t})
    freq: Dict[int, pd.DataFrame] = {}

    counts = {frozenset([i]): sum(1 for t in trans if i in t) for i in items}
    current = {k: v for k, v in counts.items() if v >= min_count}
    freq[1] = _to_frame(current, n)
    k = 2
    while current and k <= max_len:
        prev = list(current.keys())
        candidates = set()
        for a, b in itertools.combinations(prev, 2):
            union = a | b
            if len(union) != k:
                continue
            if all(frozenset(sub) in current for sub in itertools.combinations(union, k - 1)):
                candidates.add(union)
        if not candidates:
            break
        cnt = _support_map(trans, candidates)
        current = {s: c for s, c in cnt.items() if c >= min_count}
        if current:
            freq[k] = _to_frame(current, n)
        k += 1
    return freq


def _to_frame(counts: Dict[frozenset, int], n: int) -> pd.DataFrame:
    cols = ["items", "size", "count", "support"]
    rows: List[dict] = []
    for s, c in counts.items():
        items = sorted(s)
        rows.append(
            {
                "items": "+".join(items),
                "size": len(items),
                "count": c,
                "support": c / n,
            }
        )
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(rows).sort_values(["count", "items"], ascending=[False, True]).reset_index(drop=True)
    return df


def association_rules(
    trans: List[set],
    min_support: float = 0.1,
    min_confidence: float = 0.5,
    min_lift: float = 1.0,
    max_len: int = 3,
) -> pd.DataFrame:
    """由频繁项集生成规则（单后件），并计算支持度/置信度/提升度。

    为方便调用，trans 既可以是"事务列表"，也可以直接传长表 DataFrame。
    """
    if isinstance(trans, pd.DataFrame):
        trans = transactions(trans)
    n = len(trans)
    if n == 0:
        return pd.DataFrame(columns=["antecedent", "consequent", "support", "confidence", "lift", "count"])
    freq = apriori(trans, min_support=min_support, max_len=max_len)
    if not freq:
        return pd.DataFrame(columns=["antecedent", "consequent", "support", "confidence", "lift", "count"])
    supp = {}
    for k, df in freq.items():
        for _, r in df.iterrows():
            supp[frozenset(r["items"].split("+"))] = r["count"]

    rows = []
    for k in range(2, max_len + 1):
        if k not in freq:
            continue
        for _, r in freq[k].iterrows():
            items = frozenset(r["items"].split("+"))
            for cons in items:
                ante = items - {cons}
                c_cnt = supp.get(ante, 0)
                if c_cnt == 0:
                    continue
                conf = r["count"] / c_cnt
                lift = conf / (supp[frozenset([cons])] / n) if supp.get(frozenset([cons])) else np.nan
                if conf >= min_confidence and (np.isnan(lift) or lift >= min_lift):
                    rows.append(
                        {
                            "antecedent": "+".join(sorted(ante)),
                            "consequent": cons,
                            "support": r["support"],
                            "confidence": conf,
                            "lift": lift,
                            "count": int(r["count"]),
                            "rule": f"{'+'.join(sorted(ante))} → {cons}",
                        }
                    )
    if not rows:
        return pd.DataFrame(columns=["antecedent", "consequent", "support", "confidence", "lift", "count", "rule"])
    return (
        pd.DataFrame(rows)
        .drop_duplicates(subset=["antecedent", "consequent"])
        .sort_values(["lift", "confidence"], ascending=False)
        .reset_index(drop=True)
    )


# --------------------------------------------------------------------------- #
# 共现网络
# --------------------------------------------------------------------------- #
def cooccurrence(
    df: pd.DataFrame,
    min_count: int = 2,
    top: int = 60,
) -> Tuple[pd.DataFrame, "object"]:
    """高频药物共现网络：返回 (边表, networkx.Graph)。"""
    import networkx as nx

    trans = transactions(df)
    freq = herb_frequency(df)
    keep = set(freq.head(top)["herb"])
    pair_counts: Dict[Tuple[str, str], int] = {}
    for t in trans:
        items = sorted(t & keep)
        for a, b in itertools.combinations(items, 2):
            pair_counts[(a, b)] = pair_counts.get((a, b), 0) + 1

    G = nx.Graph()
    for h, c in freq.set_index("herb")["count"].items():
        if h in keep:
            G.add_node(h, count=int(c))
    for (a, b), c in pair_counts.items():
        if c >= min_count:
            G.add_edge(a, b, weight=c, count=c)

    if G.number_of_edges():
        edges = pd.DataFrame(
            [
                {"source": u, "target": v, "count": d["count"], "weight": d["count"]}
                for u, v, d in G.edges(data=True)
            ]
        ).sort_values("count", ascending=False).reset_index(drop=True)
    else:
        edges = pd.DataFrame(columns=["source", "target", "count", "weight"])
    return edges, G


# --------------------------------------------------------------------------- #
# 聚类
# --------------------------------------------------------------------------- #
def cluster_herbs(
    df: pd.DataFrame,
    top: int = 40,
    method: str = "average",
    metric: str = "jaccard",
) -> Tuple[np.ndarray, List[str]]:
    """基于 Jaccard 距离的层次聚类（药物组合规律）。"""
    from scipy.cluster.hierarchy import linkage

    trans = transactions(df)
    freq = herb_frequency(df)
    herbs = freq.head(top)["herb"].tolist()
    herbs = [h for h in herbs if h]
    if len(herbs) < 3:
        raise ValueError("药物数量不足，无法聚类（至少 3 味高频药）")
    sets = {h: {i for i, t in enumerate(trans) if h in t} for h in herbs}
    n = len(herbs)
    dist = np.zeros((n, n))
    for i in range(n):
        for j in range(i + 1, n):
            a, b = sets[herbs[i]], sets[herbs[j]]
            inter, union = len(a & b), len(a | b)
            d = 1 - (inter / union if union else 0)
            dist[i, j] = dist[j, i] = d
    condensed = dist[np.triu_indices(n, k=1)]
    Z = linkage(condensed, method=method, metric="euclidean")
    return Z, herbs


# --------------------------------------------------------------------------- #
# 属性统计（性味归经）
# --------------------------------------------------------------------------- #
def attribute_stats(df: pd.DataFrame, herbs: pd.DataFrame) -> pd.DataFrame:
    """按高频药物的性味/归经/功效分类做分布统计。"""
    if herbs is None or herbs.empty:
        return pd.DataFrame()
    key = "herb_cn" if "herb_cn" in herbs.columns else "herb"
    attrs = herbs.drop_duplicates(key).set_index(key)
    freq = herb_frequency(df)
    rows = []
    for _, r in freq.iterrows():
        h = r["herb"]
        if h not in attrs.index:
            continue
        for col, label in (("class_cn", "功效分类"), ("meridian", "归经"), ("properties", "性味")):
            if col in attrs.columns and isinstance(attrs.loc[h, col], str):
                for v in str(attrs.loc[h, col]).replace("，", ",").replace("、", ",").split(","):
                    v = v.strip()
                    if v and v.lower() != "nan":
                        rows.append({"dimension": label, "value": v, "count": int(r["count"]), "herbs": h})
    if not rows:
        return pd.DataFrame()
    out = (
        pd.DataFrame(rows)
        .groupby(["dimension", "value"])
        .agg(count=("count", "sum"), n_herbs=("herbs", "nunique"))
        .reset_index()
        .sort_values(["dimension", "count"], ascending=[True, False])
    )
    return out


# --------------------------------------------------------------------------- #
# 复杂网络：社团发现（Louvain）与 k-core
# --------------------------------------------------------------------------- #
def communities(G, seed: int = 42, min_size: int = 3) -> pd.DataFrame:
    """共现网络社团发现（Louvain 模块度优化，权重=共现次数）。

    返回 herb / community / degree；``df.attrs["modularity"]`` 存模块度 Q。
    等价于中医数据挖掘里"核心药组/药群"的算法化表达（与熵聚类的思路同类，但完全公开可复现）。
    规模 < ``min_size`` 的社团并入 community=0（"未成团"），避免一堆 1–2 味药的碎片。
    """
    import networkx as nx

    if G.number_of_nodes() == 0 or G.number_of_edges() == 0:
        return pd.DataFrame(columns=["community", "herb", "degree"])

    parts = None
    try:  # networkx >= 3.0 有 Louvain
        parts = nx.community.louvain_communities(G, weight="weight", seed=seed)
    except Exception:
        parts = None
    if not parts:
        parts = nx.community.greedy_modularity_communities(G, weight="weight")
    parts = sorted([set(p) for p in parts], key=len, reverse=True)
    rows = []
    cid = 0
    for part in parts:
        if len(part) >= min_size:
            cid += 1
            for h in sorted(part):
                rows.append({"community": cid, "herb": h, "degree": int(G.degree(h))})
        else:
            for h in sorted(part):
                rows.append({"community": 0, "herb": h, "degree": int(G.degree(h))})
    df = pd.DataFrame(rows).sort_values(["community", "degree"], ascending=[True, False]).reset_index(drop=True)
    try:
        df.attrs["modularity"] = float(nx.community.modularity(G, parts, weight="weight"))
    except Exception:
        df.attrs["modularity"] = None
    return df


def k_core_table(G) -> pd.DataFrame:
    """k-core 分解：每个药物的 core 数（核心药组 = 高 core 层）。"""
    import networkx as nx

    if G.number_of_nodes() == 0:
        return pd.DataFrame(columns=["herb", "k_core", "degree"])
    core = nx.core_number(G)
    df = pd.DataFrame({
        "herb": list(core.keys()),
        "k_core": list(core.values()),
        "degree": [int(G.degree(n)) for n in core],
    }).sort_values(["k_core", "degree"], ascending=False).reset_index(drop=True)
    return df


def default_properties_path():
    """内置中药性味归经属性表路径（lingshu/data/herb_properties_cn.csv）。"""
    from pathlib import Path

    return Path(__file__).resolve().parent.parent / "data" / "herb_properties_cn.csv"


def load_herb_properties(path: str | Path | None = None) -> pd.DataFrame:
    """读取性味归经属性表；path 为空时用内置表，并合并 demo 数据包里已有的 herbs.csv。"""
    p = Path(path) if path else default_properties_path()
    if not p.exists():
        return pd.DataFrame(columns=["herb", "properties", "meridian", "class_cn"])
    df = pd.read_csv(p, dtype=str)
    if "herb" not in df.columns and "herb_cn" in df.columns:
        df = df.rename(columns={"herb_cn": "herb"})
    if "herb" not in df.columns:
        return pd.DataFrame(columns=["herb", "properties", "meridian", "class_cn"])
    df["herb"] = df["herb"].astype(str).str.strip()
    return df.drop_duplicates("herb").reset_index(drop=True)


def herb_pmi(df: pd.DataFrame, top: Optional[int] = None, min_count: int = 1) -> pd.DataFrame:
    """药对点互信息（PMI）与归一化 PMI（NPMI）。

    PMI(a,b) = log2[ P(a,b) / (P(a)·P(b)) ]，N = 方剂总数；
    NPMI = PMI / (−log2 P(a,b))，取值 [−1, 1]，便于跨数据集比较。
    正值表示两药同现频率高于独立假设（协同用药倾向），负值表示相互回避。
    """
    import math
    from collections import Counter
    from itertools import combinations

    trans = transactions(df)
    n = len(trans)
    if n == 0:
        return pd.DataFrame(columns=["herb_a", "herb_b", "cooccur", "support", "pmi", "npmi"])
    c1: Counter = Counter()
    c2: Counter = Counter()
    for t in trans:
        items = sorted(t)
        for h in items:
            c1[h] += 1
        for a, b in combinations(items, 2):
            c2[(a, b)] += 1
    keep = {h for h, _ in c1.most_common(top)} if top else set(c1)
    rows = []
    for (a, b), c in c2.items():
        if a not in keep or b not in keep or c < min_count:
            continue
        p_ab = c / n
        pmi = math.log2(p_ab / ((c1[a] / n) * (c1[b] / n)))
        npmi = pmi / (-math.log2(p_ab)) if 0 < p_ab < 1 else 0.0
        rows.append({"herb_a": a, "herb_b": b, "cooccur": int(c),
                     "support": round(p_ab, 4), "pmi": round(pmi, 3), "npmi": round(npmi, 3)})
    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values(["pmi", "cooccur"], ascending=[False, False]).reset_index(drop=True)
    return out
