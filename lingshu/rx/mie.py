"""改进互信息（MIE）关联度、核心药组与候选新方。

方法学依据与边界（务必在论文中如实写明）
------------------------------------------------
1. 改进互信息法（中医传承辅助平台常用）：把每味药视为二元随机变量 X∈{0,1}
   （在某首方剂中出现=1，不出现=0），在 N 首方剂上估计：
       H(X)   = −Σ p(x) log2 p(x)
       H(X,Y) = −Σ p(x,y) log2 p(x,y)
       I(X;Y) = H(X) + H(Y) − H(X,Y)
   并按共现频次 Po(i,j) 是否达到"惩罚度" δ 对联合熵施加惩罚：
       Po(i,j) ≥ δ ： I_pen = H(X) + H(Y) − H(X,Y)
       Po(i,j) < δ ： I_pen = max(0, H(X) + H(Y) − 2·H(X,Y))
   文献中归一化分母有取 H(Xj)（非对称）的写法；本实现取
       MIE(X,Y) = I_pen / min(H(X), H(Y)) ∈ [0, 1]
   以保持对称、可解释、可跨数据集比较。**因此数值与闭源平台可能不完全相同**，
   但公式、参数与计算过程完全透明，可复现、可审计。

2. 核心药组：在 MIE 关联图上，每味药只保留关联度最高的 (相关度 − 1) 个伙伴
   （"相关度" corr_degree），剔除共现 < 惩罚度的边；再枚举 3–5 味两两相连的
   紧密药组（团/clique），按平均 MIE 排序并要求在原始方剂中的支持数 ≥ 惩罚度。
   这是对"复杂系统熵聚类核心组合"的可解释近似，不声称与闭源平台逐条一致。

3. 候选新方：把核心药组两两配对（互不重叠、合并后未与任何原有方剂完全相同、
   且合并方内所有药对 MIE 均为正），按组内平均 MIE 排序、每个核心药组最多用一次、
   按药物集合去重。**候选新方只是数据挖掘假设，
   必须经临床、药理或实验验证，不能直接当作临床处方。**
"""
from __future__ import annotations

import math
from collections import Counter
from itertools import combinations
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd

from .core import transactions


# --------------------------------------------------------------------------- #
# 信息熵与互信息
# --------------------------------------------------------------------------- #
def binary_entropy(p: float) -> float:
    """二元随机变量熵 H(X)（以 2 为底，单位 bit）。"""
    if p <= 0.0 or p >= 1.0:
        return 0.0
    return -(p * math.log2(p) + (1.0 - p) * math.log2(1.0 - p))


def joint_entropy(p11: float, p10: float, p01: float, p00: float) -> float:
    """联合熵 H(X,Y)（以 2 为底）。"""
    h = 0.0
    for p in (p11, p10, p01, p00):
        if p > 0.0:
            h -= p * math.log2(p)
    return h


def pair_mutual_information(n: int, c_a: int, c_b: int, c_ab: int, penalty: int = 2) -> Dict[str, float]:
    """单对药物的熵、互信息（MI）、归一化互信息（NMI）与惩罚归一化关联度（MIE）。"""
    if n <= 0:
        return {"h_a": 0.0, "h_b": 0.0, "h_joint": 0.0, "mi": 0.0, "nmi": 0.0, "mie": 0.0}
    p_a, p_b, p_ab = c_a / n, c_b / n, c_ab / n
    p10 = max(0.0, p_a - p_ab)
    p01 = max(0.0, p_b - p_ab)
    p00 = max(0.0, 1.0 - p_a - p_b + p_ab)
    h_a, h_b = binary_entropy(p_a), binary_entropy(p_b)
    h_ab = joint_entropy(p_ab, p10, p01, p00)
    mi = max(0.0, h_a + h_b - h_ab)
    denom = min(h_a, h_b)
    nmi = mi / denom if denom > 1e-12 else 0.0
    i_pen = mi if c_ab >= penalty else max(0.0, h_a + h_b - 2.0 * h_ab)
    mie = i_pen / denom if denom > 1e-12 else 0.0
    return {
        "h_a": round(h_a, 4),
        "h_b": round(h_b, 4),
        "h_joint": round(h_ab, 4),
        "mi": round(mi, 4),
        "nmi": round(nmi, 4),
        "mie": round(mie, 4),
    }


def mie_associations(df: pd.DataFrame, top: Optional[int] = None, penalty: int = 2,
                     min_count: int = 1) -> pd.DataFrame:
    """全部药对的互信息表（按 MIE 降序）。

    列：herb_a, herb_b, cooccur, support, h_a, h_b, h_joint, mi, nmi, mie, meets_penalty。
    ``top`` 限制为使用频次前 top 味的药物；``penalty`` 即"惩罚度"δ；``min_count`` 为最小共现次数。
    """
    trans = transactions(df)
    n = len(trans)
    cols = ["herb_a", "herb_b", "cooccur", "support", "h_a", "h_b", "h_joint", "mi", "nmi", "mie", "meets_penalty"]
    if n == 0:
        return pd.DataFrame(columns=cols)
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
        vals = pair_mutual_information(n, c1[a], c1[b], c, penalty=penalty)
        rows.append({
            "herb_a": a, "herb_b": b, "cooccur": int(c), "support": round(c / n, 4),
            "h_a": vals["h_a"], "h_b": vals["h_b"], "h_joint": vals["h_joint"],
            "mi": vals["mi"], "nmi": vals["nmi"], "mie": vals["mie"],
            "meets_penalty": bool(c >= penalty),
        })
    out = pd.DataFrame(rows, columns=cols)
    if not out.empty:
        out = out.sort_values(["mie", "mi", "cooccur"], ascending=[False, False, False]).reset_index(drop=True)
    return out


def _assoc_map(assoc: pd.DataFrame) -> Dict[Tuple[str, str], float]:
    mp: Dict[Tuple[str, str], float] = {}
    if assoc is None or assoc.empty:
        return mp
    for a, b, v in zip(assoc["herb_a"].astype(str), assoc["herb_b"].astype(str), assoc["mie"].astype(float)):
        mp[(a, b)] = v
        mp[(b, a)] = v
    return mp


def pruned_mie_graph(assoc: pd.DataFrame, corr_degree: int = 6, penalty: int = 2):
    """按"相关度/惩罚度"剪枝后的 MIE 关联图（networkx.Graph，边权=mie）。"""
    import networkx as nx

    G = nx.Graph()
    if assoc is None or assoc.empty:
        return G
    a = assoc[(assoc["cooccur"] >= penalty) & (assoc["mie"] > 0)].copy()
    if a.empty:
        return G
    k = max(1, int(corr_degree) - 1)  # 每味药最多保留 k 个最强伙伴
    a = a.sort_values(["mie", "cooccur"], ascending=[False, False])
    chosen = set()
    for h, sub in a.groupby("herb_a", sort=False):
        chosen.update(sub.head(k).index.tolist())
    for h, sub in a.groupby("herb_b", sort=False):
        chosen.update(sub.head(k).index.tolist())
    for idx in sorted(chosen):
        r = a.loc[idx]
        G.add_edge(str(r["herb_a"]), str(r["herb_b"]), weight=float(r["mie"]), cooccur=int(r["cooccur"]))
    return G


def core_combinations(df: pd.DataFrame, assoc: pd.DataFrame, corr_degree: int = 6, penalty: int = 2,
                      min_size: int = 3, max_size: int = 5, top_groups: int = 30,
                      max_cliques: int = 200000, min_support_freq: float = 0.05) -> pd.DataFrame:
    """基于 MIE 剪枝图的紧密核心药组（团枚举，大小 min_size–max_size）。

    输出列：group_id, n_herbs, herbs, support_formulas, support_freq, mean_mie, min_mie, sum_mie。
    """
    import networkx as nx

    cols = ["group_id", "n_herbs", "herbs", "support_formulas", "support_freq", "mean_mie", "min_mie", "sum_mie"]
    G = pruned_mie_graph(assoc, corr_degree=corr_degree, penalty=penalty)
    if G.number_of_nodes() < min_size or G.number_of_edges() == 0:
        return pd.DataFrame(columns=cols)
    mie_mp = _assoc_map(assoc)
    trans = [set(t) for t in transactions(df)]
    n = max(len(trans), 1)

    cliques: List[Tuple[str, ...]] = []
    seen = 0
    # enumerate_all_cliques 按规模递增产出；超过 max_size 后不再收集
    for cl in nx.enumerate_all_cliques(G):
        if len(cl) > max_size:
            break
        seen += 1
        if seen > max_cliques:
            break
        if len(cl) >= min_size:
            cliques.append(tuple(sorted(cl)))
    min_support = max(1, int(penalty), int(math.ceil(min_support_freq * n)))
    rows = []
    for cl in cliques:
        grp = set(cl)
        support = sum(1 for t in trans if grp <= t)
        if support < min_support:
            continue
        vals = [mie_mp.get((a, b), 0.0) for a, b in combinations(cl, 2)]
        if not vals:
            continue
        mean_mie = sum(vals) / len(vals)
        if mean_mie <= 0:
            continue
        rows.append({
            "n_herbs": len(cl), "herbs": "、".join(cl),
            "support_formulas": int(support), "support_freq": round(support / n, 4),
            "mean_mie": round(mean_mie, 4), "min_mie": round(min(vals), 4),
            "sum_mie": round(sum(vals), 4), "_sort": tuple(cl),
        })
    out = pd.DataFrame(rows)
    if out.empty:
        return pd.DataFrame(columns=cols)
    out = out.sort_values(["mean_mie", "support_formulas", "n_herbs"], ascending=[False, False, False])
    out = out.drop_duplicates(subset=["herbs"]).head(top_groups).reset_index(drop=True)
    out.insert(0, "group_id", [f"G{i + 1}" for i in range(len(out))])
    return out[cols]


def candidate_new_formulas(df: pd.DataFrame, cores: pd.DataFrame, assoc: pd.DataFrame,
                           min_size: int = 4, max_size: int = 8, top_n: int = 10) -> pd.DataFrame:
    """核心药组两两配对生成候选新方（数据挖掘假设，须经实验/临床验证）。

    规则：两组互不重叠；合并后与任何原有方剂不完全相同；组内平均 MIE 越高越靠前；
    每个核心药组最多使用一次（贪心匹配）。
    """
    cols = ["new_formula_id", "n_herbs", "herbs", "source_groups", "source_herbs",
            "mean_mie", "min_mie", "max_jaccard_existing", "nearest_formula"]
    if cores is None or cores.empty or len(cores) < 2:
        return pd.DataFrame(columns=cols)
    mie_mp = _assoc_map(assoc)
    trans: List[Tuple[str, set]] = []
    labels = {}
    for fid, sub in df.groupby("formula_id", sort=False):
        name = str(sub["formula_name"].iloc[0]) if "formula_name" in sub.columns else str(fid)
        labels[str(fid)] = name
        trans.append((str(fid), set(sub["herb"].astype(str))))

    groups = [(str(r["group_id"]), set(str(r["herbs"]).split("、")), str(r["herbs"])) for _, r in cores.iterrows()]
    cands = []
    for (g1, s1, t1), (g2, s2, t2) in combinations(groups, 2):
        if s1 & s2:
            continue
        u = s1 | s2
        if len(u) < min_size or len(u) > max_size:
            continue
        best_j, best_fid = 0.0, ""
        exact = False
        for fid, t in trans:
            inter = len(u & t)
            if inter == 0:
                continue
            j = inter / len(u | t)
            if u == t:
                exact = True
                break
            if j > best_j:
                best_j, best_fid = j, fid
        if exact:
            continue
        vals = [mie_mp.get((a, b), 0.0) for a, b in combinations(sorted(u), 2)]
        if not vals or min(vals) <= 0:
            continue  # 合并方内存在零关联药对，不构成有依据的候选新方
        cands.append({
            "n_herbs": len(u), "herbs": "、".join(sorted(u)),
            "source_groups": f"{g1} + {g2}", "source_herbs": f"{t1} | {t2}",
            "mean_mie": round(sum(vals) / len(vals), 4), "min_mie": round(min(vals), 4),
            "max_jaccard_existing": round(best_j, 3),
            "nearest_formula": labels.get(best_fid, ""), "_g": (g1, g2),
        })
    if not cands:
        return pd.DataFrame(columns=cols)
    cands = sorted(cands, key=lambda r: (-r["mean_mie"], r["max_jaccard_existing"], r["n_herbs"]))
    used = set()
    picked = []
    seen_sets = set()
    for r in cands:
        if len(picked) >= top_n:
            break
        if r["_g"][0] in used or r["_g"][1] in used:
            continue
        key = frozenset(r["herbs"].split("、"))
        if key in seen_sets:
            continue
        used.update(r["_g"])
        seen_sets.add(key)
        picked.append(r)
    out = pd.DataFrame(picked)
    if out.empty:
        return pd.DataFrame(columns=cols)
    out.insert(0, "new_formula_id", [f"新方{i + 1}" for i in range(len(out))])
    out = out.drop(columns=["_g"])
    return out[cols]