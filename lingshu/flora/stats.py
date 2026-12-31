"""flora 统计内核：所有研究类型共用的确定性统计实现。

约束：

- 每个函数都返回**可写入报告的结构化结果**（含检验方法、样本量、效应量、校正后 q 值）；
- 不依赖 sklearn / statsmodels（保持干净环境可复现），模型类只做必要实现；
- 所有随机过程（置换检验、bootstrap）固定种子，报告里记录种子与次数。
"""

from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy import stats as st

SEED = 20260101


# ---------------------------------------------------------------- 基础工具
def bh(pvals: Sequence[float]) -> List[float]:
    """Benjamini–Hochberg FDR，返回 q 值（顺序与输入一致）。"""
    p = np.asarray(pvals, dtype=float)
    n = len(p)
    if n == 0:
        return []
    order = np.argsort(p)
    q = np.empty(n, dtype=float)
    prev = 1.0
    for rank in range(n, 0, -1):
        idx = order[rank - 1]
        val = min(prev, p[idx] * n / rank)
        q[idx] = val
        prev = val
    return q.tolist()


def describe(x: Sequence[float]) -> Dict[str, float]:
    a = np.asarray([v for v in x if v is not None and not (isinstance(v, float) and math.isnan(v))], dtype=float)
    n = len(a)
    if n == 0:
        return {"n": 0, "mean": float("nan"), "sd": float("nan"), "median": float("nan"),
                "min": float("nan"), "max": float("nan"), "cv": float("nan")}
    mean = float(a.mean())
    sd = float(a.std(ddof=1)) if n > 1 else 0.0
    return {"n": n, "mean": mean, "sd": sd, "median": float(np.median(a)),
            "min": float(a.min()), "max": float(a.max()),
            "cv": float(sd / mean) if mean else float("nan")}


def norm_test(x: Sequence[float]) -> Dict[str, object]:
    a = np.asarray(x, dtype=float)
    a = a[~np.isnan(a)]
    if len(a) < 3:
        return {"method": "shapiro_wilk", "p_value": None, "normal": None,
                "note": "样本量 < 3，无法检验正态性"}
    if len(set(np.round(a, 12))) == 1:
        return {"method": "shapiro_wilk", "p_value": None, "normal": False,
                "note": "全部取值相同，无法检验"}
    w, p = st.shapiro(a)
    return {"method": "shapiro_wilk", "p_value": float(p), "normal": bool(p > 0.05)}


def _cohen_d(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return float("nan")
    sp2 = ((na - 1) * a.var(ddof=1) + (nb - 1) * b.var(ddof=1)) / (na + nb - 2)
    if sp2 <= 0:
        return float("nan")
    return float((a.mean() - b.mean()) / math.sqrt(sp2))


def _d_ci(a: np.ndarray, b: np.ndarray, alpha: float = 0.05) -> Tuple[float, float]:
    d = _cohen_d(a, b)
    na, nb = len(a), len(b)
    if math.isnan(d) or na + nb < 4:
        return (float("nan"), float("nan"))
    se = math.sqrt((na + nb) / (na * nb) + d * d / (2 * (na + nb)))
    z = st.norm.ppf(1 - alpha / 2)
    return (float(d - z * se), float(d + z * se))


# ---------------------------------------------------------------- 处理效应
def group_effect(df: pd.DataFrame, group_col: str, value_cols: Sequence[str],
                 alpha: float = 0.05) -> Dict[str, object]:
    """分组比较：2 组用 Welch t / Mann-Whitney，3+ 组用 ANOVA / Kruskal，全部做 BH。"""
    out: Dict[str, object] = {"group_col": group_col, "alpha": alpha, "tests": [], "descriptives": [],
                              "notes": []}
    groups = [str(g) for g in df[group_col].dropna().astype(str).unique()]
    if len(groups) < 2:
        out["notes"].append("分组不足 2 组，只输出描述统计")
        for v in value_cols:
            d = describe(pd.to_numeric(df[v], errors="coerce").dropna())
            out["descriptives"].append({"variable": v, "group": groups[0] if groups else "all", **d})
        return out

    raw_p: List[float] = []
    for v in value_cols:
        series = pd.to_numeric(df[v], errors="coerce")
        samples = [series[df[group_col].astype(str) == g].dropna().to_numpy(dtype=float) for g in groups]
        for g, s in zip(groups, samples):
            out["descriptives"].append({"variable": v, "group": g, **describe(s)})
        if pd.Series(series.dropna()).nunique() <= 1:
            out["notes"].append(f"{v}：全部取值相同，跳过组间检验")
            continue
        usable = [(g, s) for g, s in zip(groups, samples) if len(s) >= 1]
        if len(usable) < 2:
            out["notes"].append(f"{v}：有效分组不足，跳过检验")
            continue
        small = [g for g, s in usable if len(s) < 3]
        if small:
            out["notes"].append(f"{v}：组 {'、'.join(small)} 重复数 < 3，标为 underpowered")

        if len(usable) == 2:
            a, b = usable[0][1], usable[1][1]
            lev_w, lev_p = (st.levene(a, b) if len(a) > 1 and len(b) > 1 else (np.nan, np.nan))
            na = norm_test(a); nb = norm_test(b)
            if (na.get("normal") is False) or (nb.get("normal") is False) or small:
                u, p = st.mannwhitneyu(a, b, alternative="two-sided")
                method, stat = "mann_whitney_u", float(u)
                effect = {"type": "rank_biserial_r",
                          "value": float(1 - 2 * u / (len(a) * len(b))) if len(a) and len(b) else float("nan")}
            else:
            # Welch t
                t, p = st.ttest_ind(a, b, equal_var=False)
                method, stat = "welch_t", float(t)
                lo, hi = _d_ci(a, b)
                effect = {"type": "cohens_d", "value": _cohen_d(a, b), "ci95": [lo, hi]}
            raw_p.append(float(p))
            out["tests"].append({
                "variable": v, "method": method, "statistic": stat, "p_value": float(p),
                "levene": {"statistic": float(lev_w) if lev_w == lev_w else None,
                           "p_value": float(lev_p) if lev_p == lev_p else None},
                "normality": {"a": na, "b": nb},
                "effect_size": effect,
                "groups": [usable[0][0], usable[1][0]],
                "n": [int(len(a)), int(len(b))],
                "underpowered": bool(small),
            })
        else:
            arrays = [s for _, s in usable]
            normals = [norm_test(s).get("normal") for s in arrays]
            if all(n is True for n in normals) and not small:
                f, p = st.f_oneway(*arrays)
                k = len(arrays); n_tot = sum(len(s) for s in arrays)
                ss_b = sum(len(s) * (s.mean() - np.concatenate(arrays).mean()) ** 2 for s in arrays)
                ss_t = sum(((s - np.concatenate(arrays).mean()) ** 2).sum() for s in arrays)
                eta2 = float(ss_b / ss_t) if ss_t else float("nan")
                method, stat = "one_way_anova", float(f)
                effect = {"type": "eta_squared", "value": eta2}
            else:
                h, p = st.kruskal(*arrays)
                method, stat = "kruskal_wallis", float(h)
                n_tot = sum(len(s) for s in arrays)
                effect = {"type": "epsilon_squared", "value": float(h / (n_tot - 1)) if n_tot > 1 else float("nan")}
            raw_p.append(float(p))
            out["tests"].append({"variable": v, "method": method, "statistic": stat,
                                 "p_value": float(p), "effect_size": effect,
                                 "groups": [g for g, _ in usable],
                                 "n": [int(len(s)) for _, s in usable],
                                 "underpowered": bool(small)})

    if raw_p:
        qs = bh(raw_p)
        for t, q in zip(out["tests"], qs):
            t["q_value"] = float(q)
    return out


# ---------------------------------------------------------------- 相关
def correlation_table(df: pd.DataFrame, cols: Sequence[str], min_pairs: int = 5) -> List[dict]:
    """两两相关：默认 Spearman（稳健），同时给 Pearson 与 BH 校正。"""
    rows: List[dict] = []
    keep: List[str] = []
    for c in cols:
        if c not in df.columns:
            continue
        v = pd.to_numeric(df[c], errors="coerce").dropna()
        if len(v) >= min_pairs and v.nunique() > 1:
            keep.append(c)
    cols = keep
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            a = pd.to_numeric(df[cols[i]], errors="coerce")
            b = pd.to_numeric(df[cols[j]], errors="coerce")
            mask = a.notna() & b.notna()
            n = int(mask.sum())
            if n < min_pairs:
                continue
            rho, p = st.spearmanr(a[mask], b[mask])
            r, pp = st.pearsonr(a[mask], b[mask])
            rows.append({"x": cols[i], "y": cols[j], "n": n,
                         "spearman_rho": float(rho), "spearman_p": float(p),
                         "pearson_r": float(r), "pearson_p": float(pp)})
    if rows:
        for r, q in zip(rows, bh([r["spearman_p"] for r in rows])):
            r["q_value"] = float(q)
    return rows


# ---------------------------------------------------------------- 列联
def contingency(df: pd.DataFrame, a: str, b: str) -> Dict[str, object]:
    tab = pd.crosstab(df[a].astype(str), df[b].astype(str))
    if tab.shape[0] < 2 or tab.shape[1] < 2:
        return {"table": tab.to_dict(), "test_method": None, "note": "行列不足 2 类，跳过检验"}
    arr = tab.to_numpy()
    chi2, p, dof, exp = st.chi2_contingency(arr)
    use_fisher = bool((exp < 5).any())
    if use_fisher and tab.shape == (2, 2):
        _, pf = st.fisher_exact(arr)
        method, stat, pval = "fisher_exact", float("nan"), float(pf)
    else:
        method, stat, pval = "chi_square", float(chi2), float(p)
    n = arr.sum()
    v = math.sqrt(chi2 / (n * (min(arr.shape) - 1))) if n and min(arr.shape) > 1 else float("nan")
    return {"table": tab.to_dict(), "test_method": method, "statistic": stat,
            "p_value": pval, "dof": int(dof), "cramers_v": float(v), "n": int(n),
            "min_expected": float(exp.min()), "use_fisher_suggested": use_fisher}


# ---------------------------------------------------------------- 群落
def alpha_diversity(counts: pd.DataFrame) -> List[dict]:
    """α 多样性：observed / Shannon / Simpson / Chao1（基于丰度表，行=样本）。"""
    out = []
    for sid, row in counts.iterrows():
        x = pd.to_numeric(row, errors="coerce").fillna(0).to_numpy(dtype=float)
        x = x[x > 0]
        n = x.sum()
        if n <= 0:
            out.append({"sample_id": str(sid), "observed": 0, "shannon": 0.0,
                        "simpson": 0.0, "chao1": 0.0})
            continue
        p = x / n
        shannon = float(-(p * np.log(p)).sum())
        simpson = float(1 - (p ** 2).sum())
        f1 = int((x == 1).sum()); f2 = int((x == 2).sum())
        chao1 = float(len(x) + (f1 ** 2) / (2 * f2) if f2 > 0 else len(x) + f1 * (f1 - 1) / 2)
        out.append({"sample_id": str(sid), "observed": int(len(x)), "shannon": shannon,
                    "simpson": simpson, "chao1": chao1})
    return out


def bray_curtis(counts: pd.DataFrame) -> pd.DataFrame:
    x = counts.apply(pd.to_numeric, errors="coerce").fillna(0).to_numpy(dtype=float)
    n = x.shape[0]
    d = np.zeros((n, n))
    for i in range(n):
        for j in range(i + 1, n):
            denom = x[i].sum() + x[j].sum()
            num = np.abs(x[i] - x[j]).sum()
            d[i, j] = d[j, i] = num / denom if denom else 1.0
    return pd.DataFrame(d, index=counts.index, columns=counts.index)


def permanova(dist: pd.DataFrame, labels: Sequence[str], permutations: int = 999,
              seed: int = SEED) -> Dict[str, object]:
    """PERMANOVA（Bray-Curtis 距离上的多元方差分析），置换检验。"""
    d = dist.to_numpy(dtype=float)
    n = d.shape[0]
    lab = np.asarray([str(x) for x in labels])
    uniq = np.unique(lab)
    k = len(uniq)
    if k < 2 or n <= k:
        return {"method": "permanova", "note": "组数或样本量不足"}

    def pseudo_f(labels_vec: np.ndarray) -> Tuple[float, float, float]:
        ss_total = (d ** 2).sum() / n
        ss_within = 0.0
        for g in np.unique(labels_vec):
            idx = np.where(labels_vec == g)[0]
            ng = len(idx)
            if ng > 1:
                sub = d[np.ix_(idx, idx)]
                ss_within += (sub ** 2).sum() / ng
        ss_between = ss_total - ss_within
        f = (ss_between / (k - 1)) / (ss_within / (n - k)) if ss_within > 0 else float("inf")
        return f, ss_between / ss_total, ss_within

    f_obs, r2, ssw = pseudo_f(lab)
    rng = np.random.default_rng(seed)
    cnt = 0
    for _ in range(permutations):
        perm = rng.permutation(lab)
        f_p, _, _ = pseudo_f(perm)
        if f_p >= f_obs:
            cnt += 1
    p = (cnt + 1) / (permutations + 1)
    # 小样本时可达的最小 p 受"等价划分"数量限制：组内交换不改变划分
    from math import factorial
    sizes = [int((lab == g).sum()) for g in uniq]
    n_eq = factorial(n) / np.prod([factorial(s) for s in sizes])   # 等价划分数
    min_p = 1.0 / n_eq if n_eq > 0 else float("nan")
    return {"method": "permanova", "distance": "bray_curtis", "F": float(f_obs),
            "R2": float(r2), "p_value": float(p), "permutations": permutations,
            "seed": seed, "n": n, "groups": k, "min_achievable_p": float(min_p)}


# ---------------------------------------------------------------- 遗传
def _alleles(gt) -> List[str]:
    s = str(gt).strip().upper().replace("|", "/")
    if not s or s in ("NAN", "NA", "--"):
        return []
    for sep in ("/", " "):
        if sep in s:
            return [a for a in s.split(sep) if a and a != "-"]
    if len(s) == 2:
        return [s[0], s[1]]
    return [s]


def genetic_diversity(geno: pd.DataFrame, pop_col: str) -> Dict[str, object]:
    """居群遗传多样性：Na / Ne / Ho / He / PIC。

    ``geno``：行=个体，列含 ``pop_col`` 与各 locus（值形如 "A/T"）。
    """
    loci = [c for c in geno.columns if c != pop_col]
    rows = []
    for pop, sub in geno.groupby(pop_col):
        na_list, ne_list, ho_list, he_list, pic_list = [], [], [], [], []
        for loc in loci:
            alleles = [a for gt in sub[loc] for a in _alleles(gt)]
            if not alleles:
                continue
            counts = pd.Series(alleles).value_counts(normalize=True).to_numpy()
            na = float(len(counts))
            ne = float(1 / (counts ** 2).sum())
            he = float(1 - (counts ** 2).sum())
            pic = float(1 - (counts ** 2).sum() - sum(
                2 * (counts[i] ** 2) * (counts[j] ** 2)
                for i in range(len(counts)) for j in range(i + 1, len(counts))))
            ho = float(np.mean([len(set(_alleles(gt))) == 2 for gt in sub[loc] if _alleles(gt)])) \
                if len(sub) else float("nan")
            na_list.append(na); ne_list.append(ne); ho_list.append(ho)
            he_list.append(he); pic_list.append(pic)
        rows.append({"population": str(pop), "n_individuals": int(len(sub)), "n_loci": len(na_list),
                     "Na": round(float(np.mean(na_list)), 4) if na_list else float("nan"),
                     "Ne": round(float(np.mean(ne_list)), 4) if ne_list else float("nan"),
                     "Ho": round(float(np.mean(ho_list)), 4) if ho_list else float("nan"),
                     "He": round(float(np.mean(he_list)), 4) if he_list else float("nan"),
                     "PIC": round(float(np.mean(pic_list)), 4) if pic_list else float("nan")})
    return {"table": rows, "loci_used": len(loci), "n_individuals": int(len(geno))}


# ---------------------------------------------------------------- 模型
def sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def fit_logistic(X: np.ndarray, y: np.ndarray, ridge: float = 1e-6,
                 max_iter: int = 200) -> Dict[str, object]:
    """IRLS 逻辑回归（含岭稳定项）。返回系数、标准误、z、p、AUC。"""
    n, k = X.shape
    Xd = np.column_stack([np.ones(n), X])
    beta = np.zeros(k + 1)
    for _ in range(max_iter):
        eta = Xd @ beta
        p = sigmoid(eta)
        w = np.clip(p * (1 - p), 1e-9, None)
        z = eta + (y - p) / w
        A = Xd.T @ (w[:, None] * Xd) + ridge * np.eye(k + 1)
        try:
            beta_new = np.linalg.solve(A, Xd.T @ (w * z))
        except np.linalg.LinAlgError:
            break
        if np.max(np.abs(beta_new - beta)) < 1e-8:
            beta = beta_new
            break
        beta = beta_new
    eta = Xd @ beta
    p = sigmoid(eta)
    w = np.clip(p * (1 - p), 1e-9, None)
    A = Xd.T @ (w[:, None] * Xd) + ridge * np.eye(k + 1)
    try:
        cov = np.linalg.inv(A)
        se = np.sqrt(np.diag(cov))
    except np.linalg.LinAlgError:
        se = np.full(k + 1, np.nan)
    zval = beta / np.where(se == 0, np.nan, se)
    pval = 2 * (1 - st.norm.cdf(np.abs(zval)))
    auc = auc_score(y, p)
    # 完全/近似完全分离：SE 爆炸、系数过大或 AUC 达到 1 且样本不足以支撑变量数
    separated = bool(np.nanmax(se) > 20 or np.nanmax(np.abs(beta)) > 8 or
                     (auc == 1.0 and n < 10 * (k + 1)))
    return {"coef": beta.tolist(), "se": se.tolist(), "z": zval.tolist(), "p": pval.tolist(),
            "auc": auc, "n": int(n), "iterations": max_iter,
            "separation_suspected": separated}


def auc_score(y: Sequence[float], p: Sequence[float]) -> float:
    y = np.asarray(y, dtype=float); p = np.asarray(p, dtype=float)
    pos = p[y == 1]; neg = p[y == 0]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    ranks = st.rankdata(np.concatenate([pos, neg]))
    return float((ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def pca(X: np.ndarray, n_components: int = 3) -> Dict[str, object]:
    Xc = X - X.mean(axis=0)
    sd = Xc.std(axis=0); sd[sd == 0] = 1
    Xs = Xc / sd
    U, S, Vt = np.linalg.svd(Xs, full_matrices=False)
    var = (S ** 2) / (S ** 2).sum()
    k = min(n_components, len(S))
    return {"scores": (U[:, :k] * S[:k]).tolist(),
            "explained": [float(v) for v in var[:k]],
            "loadings": Vt[:k].tolist(),
            "n": int(X.shape[0]), "p": int(X.shape[1])}


def kmer_similarity(a: str, b: str, k: int = 6) -> float:
    """k-mer Jaccard 相似度（无外部比对器时的确定性替代，报告需注明）。"""
    a = "".join(str(a).split()).upper(); b = "".join(str(b).split()).upper()
    if len(a) < k or len(b) < k:
        return 0.0
    ka = {a[i:i + k] for i in range(len(a) - k + 1)}
    kb = {b[i:i + k] for i in range(len(b) - k + 1)}
    if not ka or not kb:
        return 0.0
    return len(ka & kb) / len(ka | kb)


def growth_curve(x: Sequence[float], y: Sequence[float]) -> Dict[str, object]:
    """线性 / 二次 / 逻辑增长拟合，返回 R² 与最优模型（不解释生物学机制）。"""
    x = np.asarray(x, dtype=float); y = np.asarray(y, dtype=float)
    mask = ~(np.isnan(x) | np.isnan(y))
    x, y = x[mask], y[mask]
    if len(x) < 4:
        return {"note": "数据点 < 4，跳过曲线拟合"}
    res: Dict[str, object] = {"n": int(len(x)), "models": []}
    for deg in (1, 2):
        coef = np.polyfit(x, y, deg)
        pred = np.polyval(coef, x)
        ss_res = ((y - pred) ** 2).sum(); ss_tot = ((y - y.mean()) ** 2).sum()
        r2 = float(1 - ss_res / ss_tot) if ss_tot else float("nan")
        res["models"].append({"model": f"polynomial_deg{deg}", "coef": coef.tolist(), "r2": r2})
    try:
        from scipy.optimize import curve_fit
        def logi(t, K, r, t0):
            return K / (1 + np.exp(-r * (t - t0)))
        p0 = [max(y) * 1.1, 0.5, float(np.median(x))]
        popt, _ = curve_fit(logi, x, y, p0=p0, maxfev=20000)
        pred = logi(x, *popt)
        ss_res = ((y - pred) ** 2).sum(); ss_tot = ((y - y.mean()) ** 2).sum()
        res["models"].append({"model": "logistic", "params": {"K": float(popt[0]), "r": float(popt[1]),
                                                             "t0": float(popt[2])},
                              "r2": float(1 - ss_res / ss_tot) if ss_tot else float("nan")})
    except Exception as e:  # 拟合失败不阻断
        res["models"].append({"model": "logistic", "error": str(e)})
    valid = [m for m in res["models"] if m.get("r2") == m.get("r2") and m.get("r2") is not None]
    if valid:
        best = max(valid, key=lambda m: m["r2"])
        res["best"] = best["model"]; res["best_r2"] = best["r2"]
    return res


def fisher_z_ci(r: float, n: int, alpha: float = 0.05) -> Tuple[float, float]:
    if n < 4 or abs(r) >= 1:
        return (float("nan"), float("nan"))
    z = 0.5 * math.log((1 + r) / (1 - r))
    se = 1 / math.sqrt(n - 3)
    zc = st.norm.ppf(1 - alpha / 2)
    lo, hi = z - zc * se, z + zc * se
    return (float((math.exp(2 * lo) - 1) / (math.exp(2 * lo) + 1)),
            float((math.exp(2 * hi) - 1) / (math.exp(2 * hi) + 1)))
