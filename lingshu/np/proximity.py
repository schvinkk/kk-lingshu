"""网络邻近度分析（network proximity）：药材靶点与疾病靶点在 PPI 网络上是否异常接近。

方法学依据（公开、可复现）：
- Guney E, Menche J, Vidal M, Barabási A-L. Network-based in silico drug efficacy
  screening. *Nature Communications* 2016;7:10331. 提出用"最近距离 z 分数 / 网络分离度"
  在人类互作组上评估药物靶点集合与疾病靶点集合的网络邻近性。
- 国内 TCMNPAS 平台（2024）同样把 network-based proximity 作为核心分析之一。

本实现（与原文一致）：
1) 在 STRING PPI 网络上（无向、无权，只用置信度 ≥ 阈值的边）计算所有节点间最短路径；
2) d(A,B) = [ Σ_{a∈A} min_{b∈B} dist(a,b) + Σ_{b∈B} min_{a∈A} dist(b,a) ] / (|A|+|B|)；
3) d(A,A) = A 内不同节点间最短路径均值（同理 d(B,B)）；
4) 分离度 separation = d(A,B) − (d(A,A) + d(B,B)) / 2（越负说明两集合越"缠绕"）；
5) 随机置换检验：从网络节点中随机抽取与 A 等大的集合，重复 N 次，得到零分布与
   z 分数、经验 p 值（p 小 = 观测距离比随机更近，即显著邻近）。
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from ..config import APP_CN, APP_NAME, VERSION
from ..sources import genesets  # noqa: F401  (保持与其他 np 模块一致的导入路径)
from ..sources import string as string_src

_BAD = {"", "NA", "NAN", "NONE", "NULL", "-", "N/A"}


def _clean_genes(genes: Iterable) -> List[str]:
    out = set()
    for g in genes:
        if g is None:
            continue
        s = str(g).strip().upper()
        if s and s not in _BAD:
            out.add(s)
    return sorted(out)


def _normalize_edges(edges: pd.DataFrame) -> pd.DataFrame:
    """接受 preferredName_A/B 或 source/target 两种列名，返回统一列。"""
    if edges is None or edges.empty:
        return pd.DataFrame(columns=["preferredName_A", "preferredName_B"])
    df = edges.copy()
    rename = {}
    for c in df.columns:
        lc = str(c).strip().lower()
        if lc in ("preferredname_a", "source", "gene_a", "a"):
            rename[c] = "preferredName_A"
        elif lc in ("preferredname_b", "target", "gene_b", "b"):
            rename[c] = "preferredName_B"
    df = df.rename(columns=rename)
    if "preferredName_A" not in df.columns or "preferredName_B" not in df.columns:
        raise ValueError("PPI 边表需要包含 preferredName_A / preferredName_B（或 source / target）列")
    df["preferredName_A"] = df["preferredName_A"].astype(str).str.strip().str.upper()
    df["preferredName_B"] = df["preferredName_B"].astype(str).str.strip().str.upper()
    df = df[(df["preferredName_A"] != "") & (df["preferredName_B"] != "")]
    df = df[df["preferredName_A"] != df["preferredName_B"]]
    return df.drop_duplicates(subset=["preferredName_A", "preferredName_B"]).reset_index(drop=True)


def _distance_matrix(nodes: Sequence[str], edges: pd.DataFrame) -> np.ndarray:
    """无向无权图全节点对最短路径矩阵（不可达为 inf；对角线为 0）。"""
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import shortest_path

    n = len(nodes)
    if n == 0:
        return np.zeros((0, 0), dtype=float)
    idx = {g: i for i, g in enumerate(nodes)}
    rows: List[int] = []
    cols: List[int] = []
    if edges is not None and not edges.empty:
        for a, b in edges[["preferredName_A", "preferredName_B"]].itertuples(index=False):
            ia, ib = idx.get(a), idx.get(b)
            if ia is None or ib is None or ia == ib:
                continue
            rows.extend((ia, ib))
            cols.extend((ib, ia))
    mat = csr_matrix((np.ones(len(rows), dtype=float), (rows, cols)), shape=(n, n))
    if len(rows) == 0:
        d = np.full((n, n), np.inf)
        np.fill_diagonal(d, 0.0)
        return d
    return shortest_path(mat, method="auto", directed=False, unweighted=True)


def _finite_mean(x: np.ndarray) -> float:
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    return float(x.mean()) if x.size else float("nan")


def _mean_min(D: np.ndarray, A: Sequence[int], B: Sequence[int]) -> Tuple[float, float]:
    """A 中每个节点到 B 的最近距离均值；返回 (均值, 可达比例)。"""
    if len(A) == 0 or len(B) == 0:
        return float("nan"), 0.0
    mins = D[np.ix_(A, B)].min(axis=1)
    fin = np.isfinite(mins)
    if not fin.any():
        return float("nan"), 0.0
    return float(mins[fin].mean()), float(fin.mean())


def _within(D: np.ndarray, A: Sequence[int]) -> float:
    """集合内不同节点间最短路径均值（不可达对剔除；不足 2 个节点返回 nan）。"""
    k = len(A)
    if k < 2:
        return float("nan")
    sub = D[np.ix_(A, A)]
    vals = sub[np.triu_indices(k, k=1)]
    return _finite_mean(vals)


def _z_p(obs: float, null: np.ndarray) -> Tuple[float, float, float, int]:
    """返回 (z, p_小侧, p_大侧, 有效置换数)。

    p_小侧 = P(随机 ≤ 观测)：观测异常**小**时显著（邻近）；
    p_大侧 = P(随机 ≥ 观测)：观测异常**大**时显著（分离）。
    """
    arr = np.asarray(null, dtype=float)
    arr = arr[np.isfinite(arr)]
    if not np.isfinite(obs) or arr.size == 0:
        return float("nan"), float("nan"), float("nan"), int(arr.size)
    sd = float(arr.std(ddof=1)) if arr.size > 1 else 0.0
    z = float((obs - arr.mean()) / sd) if sd > 1e-12 else 0.0
    p_small = float((1 + np.sum(arr <= obs)) / (arr.size + 1))
    p_large = float((1 + np.sum(arr >= obs)) / (arr.size + 1))
    return z, p_small, p_large, int(arr.size)


def compute_proximity(
    herb_targets: Iterable[str],
    disease_targets: Iterable[str],
    edges: pd.DataFrame,
    permutations: int = 1000,
    seed: int = 42,
    universe_size: int = 20000,
) -> Dict:
    """纯计算核心（不联网、不写盘）：返回观测指标、零分布与 z/p。

    ``universe_size`` 仅用于重合靶点的超几何检验（默认 20000 ≈ 人类蛋白编码基因数），
    与置换检验的随机抽样池（网络节点）无关。
    """
    S = _clean_genes(herb_targets)
    T = _clean_genes(disease_targets)
    if not S or not T:
        raise ValueError("药材靶点或疾病靶点为空，无法计算网络邻近度")
    edf = _normalize_edges(edges)
    # 网络节点 = S ∪ T ∪ 边表两端（允许用户提供完整 PPI 作为“桥梁节点”背景网络）
    all_nodes = sorted(set(S) | set(T) | set(edf["preferredName_A"]) | set(edf["preferredName_B"]))
    idx = {g: i for i, g in enumerate(all_nodes)}
    D = _distance_matrix(all_nodes, edf)
    n = len(all_nodes)
    s_idx = [idx[g] for g in S]
    t_idx = [idx[g] for g in T]
    overlap = len(set(S) & set(T))
    isolated = int(np.sum(np.isfinite(D).sum(axis=1) <= 1))  # 只与自己连通

    s2t, cov_s = _mean_min(D, s_idx, t_idx)
    t2s, cov_t = _mean_min(D, t_idx, s_idx)
    d_ab = float(np.nanmean([s2t, t2s])) if (np.isfinite(s2t) or np.isfinite(t2s)) else float("nan")
    d_aa = _within(D, s_idx)
    d_bb = _within(D, t_idx)
    separation = (
        float(d_ab - (d_aa + d_bb) / 2.0)
        if np.isfinite(d_ab) and np.isfinite(d_aa) and np.isfinite(d_bb)
        else float("nan")
    )

    null_ab = np.full(max(int(permutations), 0), np.nan)
    null_sep = np.full(max(int(permutations), 0), np.nan)
    null_aa = np.full(max(int(permutations), 0), np.nan)

    k = len(s_idx)
    if permutations > 0 and n > 0:
        rng = np.random.default_rng(seed)
        min_to_t = D[:, t_idx].min(axis=1)      # (N,) 任意节点到 T 的最近距离
        D_t = D[t_idx, :]                        # (|T|, N)
        # 仅当 T 节点有可达的任意节点时才有意义：逐次抽样计算
        for i in range(int(permutations)):
            R = rng.choice(n, size=k, replace=False)
            fwd = _finite_mean(min_to_t[R])
            back = _finite_mean(D_t[:, R].min(axis=1))
            if np.isfinite(fwd) and np.isfinite(back):
                null_ab[i] = (fwd + back) / 2.0
            aa = _within(D, R)
            null_aa[i] = aa
            if np.isfinite(null_ab[i]) and np.isfinite(aa) and np.isfinite(d_bb):
                null_sep[i] = null_ab[i] - (aa + d_bb) / 2.0

    z_ab, p_ab, p_ab_far, n_valid_ab = _z_p(d_ab, null_ab)
    z_sep, p_sep, p_sep_far, n_valid_sep = _z_p(separation, null_sep)

    # 重合靶点超几何检验（S 中至少 overlap 个落在 T 内的概率）
    overlap_p = float("nan")
    overlap_fold = float("nan")
    if universe_size and universe_size > 0 and len(T) <= universe_size:
        try:
            from scipy.stats import hypergeom

            overlap_p = float(hypergeom.sf(overlap - 1, universe_size, len(T), len(S))) if overlap > 0 else 1.0
            overlap_fold = (overlap / len(S)) / (len(T) / universe_size) if len(S) and len(T) else float("nan")
        except Exception:
            pass

    # 疾病靶点占网络节点比例过高时（如 Open Targets 默认 1200 个靶点 + 诱导子图），
    # 随机抽样容易大量落入疾病靶点集合，导致置换零分布失真（z 虚高 = 假性分离）。
    disease_cov = len(t_idx) / n if n else 0.0
    design_limited = disease_cov > 0.5

    def _verdict(z: float, p_close: float, p_far: float, what: str) -> str:
        if not np.isfinite(z) or not np.isfinite(p_close):
            return f"{what}：不可用（网络不连通或置换次数为 0）"
        if design_limited:
            return (f"{what}：方法学受限（疾病靶点占网络节点 {disease_cov * 100:.1f}%，"
                    "随机置换零分布被疾病集合主导，不能据此判定邻近或分离；"
                    "请参考重合靶点超几何检验，或缩小疾病靶点集合后重跑）")
        if z <= -1.645 and p_close <= 0.05:
            return f"{what}：显著邻近（z = {z:.2f}, p = {p_close:.4f}）"
        if z >= 1.645 and p_far <= 0.05:
            return f"{what}：显著分离（z = {z:.2f}, p = {p_far:.4f}）"
        return f"{what}：无统计学显著性（z = {z:.2f}, p = {min(1.0, 2 * min(p_close, p_far)):.4f}，双侧）"

    summary: Dict = {
        "n_herb_targets": len(S),
        "n_disease_targets": len(T),
        "n_overlap": overlap,
        "overlap_hypergeom_p": float(overlap_p) if np.isfinite(overlap_p) else None,
        "overlap_fold_enrichment": round(overlap_fold, 3) if np.isfinite(overlap_fold) else None,
        "universe_size": int(universe_size),
        "disease_coverage": round(disease_cov, 4),
        "design_limited": bool(design_limited),
        "n_network_nodes": n,
        "n_network_edges": int(len(edf)),
        "n_isolated_nodes": isolated,
        "d_ab": round(d_ab, 4) if np.isfinite(d_ab) else None,
        "d_herb_to_disease": round(s2t, 4) if np.isfinite(s2t) else None,
        "d_disease_to_herb": round(t2s, 4) if np.isfinite(t2s) else None,
        "coverage_herb": round(cov_s, 4),
        "coverage_disease": round(cov_t, 4),
        "d_within_herb": round(d_aa, 4) if np.isfinite(d_aa) else None,
        "d_within_disease": round(d_bb, 4) if np.isfinite(d_bb) else None,
        "separation": round(separation, 4) if np.isfinite(separation) else None,
        "null_mean_d_ab": round(float(np.nanmean(null_ab)), 4) if n_valid_ab else None,
        "null_sd_d_ab": round(float(np.nanstd(null_ab, ddof=1)), 4) if n_valid_ab > 1 else None,
        "z_d_ab": round(z_ab, 3) if np.isfinite(z_ab) else None,
        "p_d_ab": round(p_ab, 5) if np.isfinite(p_ab) else None,
        "p_d_ab_far": round(p_ab_far, 5) if np.isfinite(p_ab_far) else None,
        "null_mean_separation": round(float(np.nanmean(null_sep)), 4) if n_valid_sep else None,
        "null_sd_separation": round(float(np.nanstd(null_sep, ddof=1)), 4) if n_valid_sep > 1 else None,
        "z_separation": round(z_sep, 3) if np.isfinite(z_sep) else None,
        "p_separation": round(p_sep, 5) if np.isfinite(p_sep) else None,
        "p_separation_far": round(p_sep_far, 5) if np.isfinite(p_sep_far) else None,
        "permutations": int(permutations),
        "n_valid_permutations": int(n_valid_ab),
        "seed": int(seed),
        "interpretation": _verdict(z_ab, p_ab, p_ab_far, "最近距离检验") + "；" + _verdict(z_sep, p_sep, p_sep_far, "分离度检验"),
    }
    return {
        "summary": summary,
        "null": pd.DataFrame({"d_ab": null_ab, "d_aa": null_aa, "separation": null_sep}),
        "herb_targets": S,
        "disease_targets": T,
        "edges": edf,
    }


def _fmt_p(p) -> str:
    """p 值显示：极小值用科学计数法，避免出现 0.0。"""
    if p is None or not np.isfinite(p):
        return "NA"
    p = float(p)
    return f"{p:.2e}" if p < 1e-4 else f"{p:.4f}"


def _make_figures(res: Dict, out_dir: Path) -> Dict[str, Path]:
    """零分布直方图（观测值标红线）。绘图失败不影响主结果。"""
    from ..viz import plots

    figs: Dict[str, Path] = {}
    null = res["null"]
    s = res["summary"]
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    try:
        if s.get("d_ab") is not None and null["d_ab"].notna().any():
            p = fig_dir / "proximity_null_d_ab"
            plots.proximity_null_plot(
                null["d_ab"].dropna().to_numpy(), float(s["d_ab"]), p,
                xlabel="平均最近距离 d(A,B)", title="随机置换零分布（最近距离，越小越邻近）",
            )
            figs["null_d_ab"] = p.with_suffix(".png")
        if s.get("separation") is not None and null["separation"].notna().any():
            p = fig_dir / "proximity_null_separation"
            plots.proximity_null_plot(
                null["separation"].dropna().to_numpy(), float(s["separation"]), p,
                xlabel="分离度 s = d(A,B) − [d(A,A)+d(B,B)]/2", title="随机置换零分布（分离度，越负越邻近）",
            )
            figs["null_separation"] = p.with_suffix(".png")
    except Exception:  # 绘图失败不阻断
        pass
    return figs


def run_proximity(
    out: str | Path,
    run_dir: Optional[str | Path] = None,
    herb_targets_file: Optional[str | Path] = None,
    disease_gene_files: Optional[Sequence[str | Path]] = None,
    ppi_edges: Optional[str | Path] = None,
    ppi_score: int = 400,
    permutations: int = 1000,
    seed: int = 42,
    disease_merge: str = "union",
    universe_size: int = 20000,
) -> Dict:
    """读取靶点与 PPI、计算网络邻近度并写出表/图/报告/清单。"""
    from ..pipeline import load_disease_gene_files

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)

    # 1) 读取靶点集合
    if run_dir:
        rd = Path(run_dir)
        ct_p = rd / "tables" / "compound_targets.csv"
        dis_p = rd / "tables" / "disease_targets.csv"
        if not ct_p.exists():
            raise FileNotFoundError(f"找不到 {ct_p}（需要先运行 lingshu np run）")
        S = _clean_genes(pd.read_csv(ct_p)["gene"].dropna().tolist())
        if dis_p.exists():
            T = _clean_genes(pd.read_csv(dis_p)["gene"].dropna().tolist())
        elif disease_gene_files:
            T = _clean_genes(load_disease_gene_files(disease_gene_files, merge=disease_merge))
        else:
            raise FileNotFoundError(
                f"找不到 {dis_p}；请用 --disease-genes 提供疾病靶点，或在 np run 时使用 --disease-genes"
            )
        source = f"run 目录：{rd}"
    else:
        if not herb_targets_file or not disease_gene_files:
            raise ValueError("请提供 --run <np输出目录>，或同时提供 --herb-targets 与 --disease-genes")
        S = _clean_genes(load_disease_gene_files([herb_targets_file], merge="union"))
        T = _clean_genes(load_disease_gene_files(disease_gene_files, merge=disease_merge))
        source = "用户基因文件"
    if not S:
        raise ValueError("药材靶点集合为空")
    if not T:
        raise ValueError("疾病靶点集合为空")

    # 2) PPI 边表：优先本地文件，否则 STRING（一次性 POST）
    if ppi_edges:
        edf = _normalize_edges(pd.read_csv(ppi_edges))
        ppi_source = f"本地边表：{ppi_edges}"
    else:
        edf = string_src.network(sorted(set(S) | set(T)), score=ppi_score)
        edf["preferredName_A"] = edf["preferredName_A"].astype(str).str.upper()
        edf["preferredName_B"] = edf["preferredName_B"].astype(str).str.upper()
        ppi_source = f"STRING v{string_src.version()}（required_score={ppi_score}，单次 POST）"
    edf.to_csv(out / "proximity_ppi_edges.csv", index=False, encoding="utf-8-sig")

    # 3) 计算
    res = compute_proximity(S, T, edf, permutations=permutations, seed=seed, universe_size=universe_size)
    summary = res["summary"]

    # 4) 写盘
    df = pd.DataFrame([summary])
    df.to_csv(out / "proximity.csv", index=False, encoding="utf-8-sig")
    res["null"].to_csv(out / "proximity_null.csv", index=False, encoding="utf-8-sig")
    res["null"].attrs.clear()
    figs = _make_figures(res, out)
    summary["figures"] = {k: str(v) for k, v in figs.items()}

    lines = [
        "# 网络邻近度分析报告",
        "",
        f"生成：{APP_NAME}（{APP_CN}）v{VERSION} · {date.today().isoformat()}",
        "",
        "## 一、方法",
        "",
        "在 STRING 蛋白-蛋白互作网络上（无向、无权，仅保留置信度 ≥ 阈值的高置信边）计算全节点对最短路径。",
        "记药材（活性成分）靶点集合为 A、疾病靶点集合为 B：",
        "",
        "- 平均最近距离：d(A,B) = [Σ_{a∈A} min_{b∈B} dist(a,b) + Σ_{b∈B} min_{a∈A} dist(b,a)] / (|A|+|B|)",
        "- 集合内部间距：d(A,A) 为 A 内不同节点间最短路径均值；d(B,B) 同理",
        "- 分离度：s = d(A,B) − [d(A,A) + d(B,B)] / 2",
        f"- 显著性：从网络节点中随机抽取与 A 等大的集合 {summary['permutations']} 次（随机种子 {seed}），"
        "计算经验 p 值与 z 分数；z ≤ −1.645 且 p ≤ 0.05 判为显著邻近，z ≥ 1.645 且 p ≤ 0.05 判为显著分离",
        "",
        "方法依据：Guney E, Menche J, Vidal M, Barabási A-L. Network-based in silico drug efficacy screening. "
        "Nat Commun. 2016;7:10331.",
        "",
        "## 二、结果",
        "",
        "| 指标 | 数值 |",
        "| --- | --- |",
        f"| 药材靶点数 | {summary['n_herb_targets']} |",
        f"| 疾病靶点数 | {summary['n_disease_targets']} |",
        f"| 两集合重合靶点数 | {summary['n_overlap']}（超几何 p = {_fmt_p(summary['overlap_hypergeom_p'])}，"
        f"富集倍数 {summary['overlap_fold_enrichment']}，背景基因数 {summary['universe_size']}） |",
        f"| 疾病靶点占网络节点比例 | {summary['disease_coverage']} |",
        f"| 网络节点 / 边 | {summary['n_network_nodes']} / {summary['n_network_edges']}（孤立节点 {summary['n_isolated_nodes']}） |",
        f"| 平均最近距离 d(A,B) | {summary['d_ab']} |",
        f"| 药材→疾病 / 疾病→药材 | {summary['d_herb_to_disease']} / {summary['d_disease_to_herb']} |",
        f"| 可达覆盖率（A / B） | {summary['coverage_herb']} / {summary['coverage_disease']} |",
        f"| d(A,A) / d(B,B) | {summary['d_within_herb']} / {summary['d_within_disease']} |",
        f"| 分离度 s | {summary['separation']} |",
        f"| 零分布 d(A,B) | {summary['null_mean_d_ab']} ± {summary['null_sd_d_ab']}（有效置换 {summary['n_valid_permutations']}） |",
        f"| d(A,B) 检验 | z = {summary['z_d_ab']}，p(邻近) = {summary['p_d_ab']}，p(分离) = {summary['p_d_ab_far']} |",
        f"| 零分布分离度 | {summary['null_mean_separation']} ± {summary['null_sd_separation']} |",
        f"| 分离度检验 | z = {summary['z_separation']}，p(邻近) = {summary['p_separation']}，p(分离) = {summary['p_separation_far']} |",
        "",
        f"**结论：{summary['interpretation']}。**",
        "",
        "## 三、数据来源与参数",
        "",
        f"- 靶点来源：{source}",
        f"- PPI 来源：{ppi_source}",
        f"- 置换次数：{summary['permutations']}，随机种子：{seed}",
        "",
        "## 四、解读注意",
        "",
    ]
    if summary.get("design_limited"):
        lines += [
            "> **重要提示**：本次疾病靶点集合占网络节点的比例过高（"
            f"{summary['disease_coverage'] * 100:.1f}%）。随机抽取的等大集合很容易大量落入疾病靶点集合，"
            "置换零分布会被疾病集合主导，z 分数可能虚高（假性分离）。此时请**不要**引用距离/分离度 z 值，"
            "优先使用重合靶点超几何检验（p = "
            f"{_fmt_p(summary['overlap_hypergeom_p'])}），或在 `np run` 中减少疾病靶点数"
            "（如 `--disease-targets 300`）或使用更高相关性阈值的 GeneCards 列表后重跑。",
            "",
        ]
    lines += [
        "- 网络邻近度只说明“两个靶点集合在 PPI 拓扑上是否靠近”，属于计算预测，不能替代实验验证；",
        "- 结果依赖 PPI 置信度阈值、靶点集合覆盖度（数据包是否收录该药材、疾病靶点是否完整）以及 STRING 版本，"
        "论文中须写明阈值与检索日期；",
        "- 若可达覆盖率低（< 0.5）或有效置换次数不足，z/p 应谨慎解读；",
        "- 建议结合 `lingshu np sensitivity` 做阈值敏感性分析，并在讨论中与富集结果互相印证。",
        "",
    ]
    (out / "network_proximity.md").write_text("\n".join(lines), "utf-8")

    manifest = {
        "tool": f"{APP_NAME} v{VERSION}",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "inputs": {"run_dir": str(run_dir) if run_dir else None,
                   "herb_targets_file": str(herb_targets_file) if herb_targets_file else None,
                   "disease_gene_files": [str(x) for x in (disease_gene_files or [])],
                   "ppi_edges": str(ppi_edges) if ppi_edges else None},
        "params": {"ppi_score": ppi_score, "permutations": permutations, "seed": seed,
                   "disease_merge": disease_merge, "universe_size": universe_size},
        "source": source,
        "ppi_source": ppi_source,
        "summary": {k: v for k, v in summary.items() if k != "figures"},
        "files": {
            "table": str(out / "proximity.csv"),
            "null": str(out / "proximity_null.csv"),
            "edges": str(out / "proximity_ppi_edges.csv"),
            "report": str(out / "network_proximity.md"),
            "figures": {k: str(v) for k, v in figs.items()},
        },
    }
    (out / "proximity_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), "utf-8"
    )
    return {
        "out": out,
        "summary": summary,
        "table": df,
        "table_path": out / "proximity.csv",
        "report": out / "network_proximity.md",
        "manifest": out / "proximity_manifest.json",
        "figures": figs,
        "edges": res["edges"],
        "null": res["null"],
    }
