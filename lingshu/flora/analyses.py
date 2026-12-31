"""flora 分析引擎：把 12 个研究类型映射到确定性统计块。

一次运行 = 契约校验 → 按类型启用统计块 → 汇总限制 → 产出表与清单。
引擎本身不含任何"解释性结论"，只输出统计量与可追溯的过程记录。
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd
from scipy import stats as st
from scipy.spatial import ConvexHull, distance_matrix

from . import stats as S
from .contract import ContractResult, Issue, validate
from .species import species_card
from .types import StudyType, get as get_type

GROUP_COL: Dict[str, str] = {
    "physiology": "group", "cultivation": "treatment", "postharvest": "treatment",
    "biotech": "treatment", "breeding": "genotype_group", "ecology": "locality",
    "microbiome": "group", "metabolism": "group", "conservation": "region",
    "ethnobotany": "ethnic_group", "general": "group", "genetics": "population",
    "taxonomy": "species_name",
}

ID_LIKE = {
    "sample_id", "project_id", "batch_hash", "taxon_id", "voucher_specimen_id",
    "species_name", "species_name_raw", "sample_part", "locality", "group", "treatment",
    "method", "identification_method", "population", "genotype_group", "local_name",
    "notes", "note", "remark", "env_source", "env_version", "env_resolution",
    "collection_date", "habitat", "ethnic_group", "region", "threat", "presence",
    "label", "synthetic", "time", "time_point", "days", "weeks", "hours", "stage",
    "marker", "sequence", "ref_species", "ref_sequence", "compound", "metabolite",
    "intensity", "abundance", "count", "taxon",
}

SPATIAL_EXCLUDE = {"latitude", "longitude"}

TIME_CANDIDATES = ["time", "time_point", "days", "day", "weeks", "hours", "stage",
                   "时间", "天数", "处理时间", "取样时间"]


def sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def numeric_columns(df: pd.DataFrame, extra_exclude: Sequence[str] = ()) -> List[str]:
    out = []
    skip = set(ID_LIKE) | SPATIAL_EXCLUDE | set(extra_exclude or ())
    for c in df.columns:
        if c in skip:
            continue
        s = pd.to_numeric(df[c], errors="coerce")
        if s.notna().sum() >= 3 and s.notna().mean() >= 0.5:
            out.append(c)
    return out


def _pick_group(df: pd.DataFrame, st: StudyType) -> Optional[str]:
    prefer = GROUP_COL.get(st.key)
    if prefer and prefer in df.columns and df[prefer].nunique() > 0:
        return prefer
    for c in df.columns:
        if c in ID_LIKE and c in ("group", "treatment", "genotype_group", "locality",
                                  "region", "ethnic_group", "population"):
            if c in df.columns and 1 < df[c].nunique() <= 15:
                return c
    return None


def _pivot_long(df: pd.DataFrame, sample_col: str = "sample_id") -> Optional[pd.DataFrame]:
    """把 (sample, feature, value) 长表透视成 (sample × feature) 宽表。"""
    fcol = next((c for c in ("compound", "metabolite", "taxon", "feature", "gene") if c in df.columns), None)
    vcol = next((c for c in ("intensity", "abundance", "count", "value", "area") if c in df.columns), None)
    if not fcol or not vcol or sample_col not in df.columns:
        return None
    try:
        wide = df.pivot_table(index=sample_col, columns=fcol, values=vcol, aggfunc="mean")
        return wide if wide.shape[1] >= 2 else None
    except Exception:
        return None


@dataclass
class RunResult:
    study_type: StudyType
    contract: ContractResult
    blocks: Dict[str, dict] = field(default_factory=dict)
    tables: Dict[str, pd.DataFrame] = field(default_factory=dict)
    limitations: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)
    provenance: Dict[str, object] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.contract.ok


# ------------------------------------------------------------------ 各统计块
def _block_desc(df: pd.DataFrame, st: StudyType, res: RunResult) -> dict:
    values = numeric_columns(df)
    desc = []
    for c in values:
        desc.append({"variable": c, **S.describe(pd.to_numeric(df[c], errors="coerce").dropna())})
    res.tables["描述统计"] = pd.DataFrame(desc)

    sp = []
    if "species_name" in df.columns:
        g = df.groupby("species_name")
        for name, sub in g:
            card = species_card(name)
            sp.append({"物种（拉丁名）": name, "中文名": card["cn"], "科": card["family"],
                       "样本数": int(len(sub)),
                       "产地数": int(sub["locality"].nunique()) if "locality" in sub.columns else None,
                       "部位": "、".join(sorted(set(sub["sample_part"].astype(str)))) if "sample_part" in sub.columns else ""})
        res.tables["物种构成"] = pd.DataFrame(sp)
    return {"n_samples": int(len(df)), "n_variables": len(values), "variables": values,
            "species_count": int(df["species_name"].nunique()) if "species_name" in df.columns else 0,
            "descriptives": desc}


def _block_group_effect(df: pd.DataFrame, st: StudyType, res: RunResult, alpha: float) -> dict:
    gcol = _pick_group(df, st)
    if not gcol:
        res.skipped.append("group_effect：找不到分组列（group/treatment/genotype_group/locality 等）")
        return {"skipped": "no_group_column"}
    vals = numeric_columns(df)
    if not vals:
        res.skipped.append("group_effect：没有可用数值指标列")
        return {"skipped": "no_numeric"}
    out = S.group_effect(df, gcol, vals, alpha=alpha)
    rows = []
    for t in out["tests"]:
        rows.append({"指标": t["variable"], "分组依据": gcol, "检验": t["method"],
                     "统计量": round(t["statistic"], 4) if t["statistic"] == t["statistic"] else None,
                     "p": round(t["p_value"], 6),
                     "q(BH)": round(t.get("q_value", float("nan")), 6),
                     "效应量类型": t["effect_size"]["type"],
                     "效应量": round(t["effect_size"]["value"], 4) if t["effect_size"]["value"] == t["effect_size"]["value"] else None,
                     "组1 n": t["n"][0], "组2 n": t["n"][1] if len(t["n"]) > 1 else None,
                     "underpowered": t.get("underpowered", False)})
    res.tables["组间比较"] = pd.DataFrame(rows) if rows else pd.DataFrame(
        [{"提示": "无有效检验", "说明": "；".join(out.get("notes", []))}])
    if any(t.get("underpowered") for t in out["tests"]):
        res.limitations.append("部分指标每组重复数 < 3，已标 underpowered，不输出显著性结论")
    return out


def _block_correlation(df: pd.DataFrame, st: StudyType, res: RunResult) -> dict:
    vals = numeric_columns(df)
    if len(vals) < 2:
        res.skipped.append("correlation：数值指标少于 2 个")
        return {"skipped": "need_two_numeric"}
    rows = S.correlation_table(df, vals)
    if not rows:
        res.skipped.append("correlation：成对样本不足 5")
        return {"skipped": "insufficient_pairs"}
    tab = []
    for r in rows:
        lo, hi = S.fisher_z_ci(r["spearman_rho"], r["n"])
        tab.append({"变量A": r["x"], "变量B": r["y"], "n": r["n"],
                    "Spearman rho": round(r["spearman_rho"], 4),
                    "rho 95%CI": f"[{lo:.3f}, {hi:.3f}]" if lo == lo else "NA",
                    "p": round(r["spearman_p"], 6), "q(BH)": round(r.get("q_value", float("nan")), 6),
                    "Pearson r": round(r["pearson_r"], 4)})
    res.tables["相关性"] = pd.DataFrame(tab)
    res.limitations.append("相关分析为观察性关联，不构成因果；|rho|<0.3 的结果不建议解读")
    return {"pairs": len(rows), "method": "spearman_primary", "rows": rows}


def _block_contingency(df: pd.DataFrame, st: StudyType, res: RunResult) -> dict:
    cand = [c for c in ("ethnic_group", "use_category", "local_name", "species_name",
                        "sample_part", "locality", "identification_method") if c in df.columns]
    if len(cand) < 2:
        res.skipped.append("contingency：分类字段不足 2 个")
        return {"skipped": "need_two_categorical"}
    a, b = cand[0], cand[1]
    out = S.contingency(df, a, b)
    if out.get("table"):
        res.tables["列联表"] = pd.DataFrame(out["table"]).fillna(0).astype(int)
    res.tables["列联检验"] = pd.DataFrame([{
        "字段A": a, "字段B": b, "检验": out.get("test_method"), "统计量": out.get("statistic"),
        "p": out.get("p_value"), "Cramers V": out.get("cramers_v"), "n": out.get("n"),
        "最小期望频数": out.get("min_expected")}])
    res.limitations.append("列联检验只说明分类变量间的关联强度，不说明因果或优劣")
    return out


def _counts_table(df: pd.DataFrame, extras: Dict) -> Optional[pd.DataFrame]:
    a = extras.get("abundance")
    if a is not None:
        a = a.copy()
        # 长表（sample, taxon/feature, count/value）先透视成宽表
        low = {c.lower() for c in a.columns}
        fcol = next((c for c in a.columns if c.lower() in ("taxon", "feature", "asv", "otu", "species")), None)
        vcol = next((c for c in a.columns if c.lower() in ("count", "value", "abundance", "intensity", "reads")), None)
        if fcol and vcol:
            sc = "sample_id" if "sample_id" in a.columns else a.columns[0]
            wide = a.pivot_table(index=sc, columns=fcol, values=vcol, aggfunc="mean").fillna(0)
            return wide if wide.shape[1] >= 2 else None
        if "sample_id" in a.columns:
            return a.set_index("sample_id")
        if isinstance(a.index, pd.RangeIndex):
            return a.set_index(a.columns[0])   # 第一列当样本名
        return a                                # 已自带样本索引，原样使用
    return _pivot_long(df)


def _block_diversity(df: pd.DataFrame, st: StudyType, res: RunResult, extras: Dict) -> dict:
    counts = _counts_table(df, extras)
    if counts is None:
        res.skipped.append("diversity：未提供丰度表（sample × taxon），也未检测到长表（sample/taxon/count）")
        return {"skipped": "no_abundance"}
    alpha = S.alpha_diversity(counts)
    res.tables["α多样性"] = pd.DataFrame(alpha)
    out = {"alpha": alpha, "n_samples": len(alpha)}
    gcol = _pick_group(df, st)
    if gcol and len(alpha) == len(df):
        adf = pd.DataFrame(alpha)
        merged = df[[gcol, "sample_id"]].merge(adf, left_on="sample_id", right_on="sample_id", how="inner")
        if len(merged) >= 6 and merged[gcol].nunique() >= 2:
            ge = S.group_effect(merged, gcol, ["observed", "shannon", "simpson", "chao1"])
            res.tables["α多样性组间比较"] = pd.DataFrame([
                {"指标": t["variable"], "检验": t["method"], "p": t["p_value"],
                 "q(BH)": t.get("q_value"), "效应量": t["effect_size"]["value"]}
                for t in ge["tests"]])
            out["group_test"] = ge
    return out


def _block_community(df: pd.DataFrame, st: StudyType, res: RunResult, extras: Dict) -> dict:
    counts = _counts_table(df, extras)
    if counts is None:
        res.skipped.append("community：缺丰度表，无法算 β 多样性")
        return {"skipped": "no_abundance"}
    dist = S.bray_curtis(counts)
    gcol = _pick_group(df, st)
    out: Dict[str, object] = {"n_samples": int(dist.shape[0]), "distance": "bray_curtis"}
    labels = None
    if gcol:
        mapping = dict(zip(df["sample_id"].astype(str), df[gcol].astype(str)))
        labels = [mapping.get(str(s), "NA") for s in dist.index]
    if labels and len(set(labels)) >= 2:
        pm = S.permanova(dist, labels)
        out["permanova"] = pm
        res.tables["PERMANOVA"] = pd.DataFrame([pm])
        if pm.get("p_value") is not None and pm["p_value"] < 0.05:
            res.limitations.append("PERMANOVA 显著仅表示群落结构与分组存在关联，不能推出因果")
    pcoa = S.pca(dist.to_numpy(dtype=float), 3)
    res.tables["β多样性_PCoA"] = pd.DataFrame({
        "sample_id": list(dist.index),
        "PCo1": [s[0] for s in pcoa["scores"]],
        "PCo2": [s[1] if len(s) > 1 else 0.0 for s in pcoa["scores"]],
        "explained_PCo1": pcoa["explained"][0] if pcoa["explained"] else None,
        "explained_PCo2": pcoa["explained"][1] if len(pcoa["explained"]) > 1 else None,
    })
    out["pcoa_explained"] = pcoa["explained"]
    return out


def _block_genetics(df: pd.DataFrame, st: StudyType, res: RunResult, extras: Dict) -> dict:
    geno = extras.get("genotype")
    if geno is None:
        res.skipped.append("genetics：未提供基因型表（individual × locus，值如 A/T）")
        return {"skipped": "no_genotype"}
    pop = "population" if "population" in geno.columns else GROUP_COL.get(st.key, "population")
    if pop not in geno.columns:
        res.skipped.append("genetics：基因型表缺 population 列")
        return {"skipped": "no_population"}
    out = S.genetic_diversity(geno, pop)
    res.tables["遗传多样性"] = pd.DataFrame(out["table"])
    if out["table"]:
        res.limitations.append("遗传多样性指标依赖位点数量与样本量，位点 < 5 时结论不稳")
    return out


def _block_barcode(df: pd.DataFrame, st: StudyType, res: RunResult, extras: Dict) -> dict:
    ref = extras.get("references")
    seqs_col = "sequence" if "sequence" in df.columns else None
    if seqs_col is None:
        res.skipped.append("barcode：样本表无 sequence 列")
        return {"skipped": "no_sequence"}
    if ref is None or len(ref) == 0:
        res.skipped.append("barcode：未提供参考序列库（ref_species/ref_sequence），不得给出物种归属")
        res.limitations.append("缺参考序列库，条形码鉴定未执行；不得用最相似物种填补结论")
        return {"skipped": "no_reference_library"}
    rows = []
    ref_sp = ref["ref_species"].astype(str).tolist()
    ref_seq = ref["ref_sequence"].astype(str).tolist()
    for _, r in df.iterrows():
        seq = str(r[seqs_col])
        sims = [S.kmer_similarity(seq, s, k=6) for s in ref_seq]
        if not sims:
            continue
        best = int(np.argmax(sims)); sim = float(sims[best])
        if sim >= 0.98:
            verdict, level = ref_sp[best], "species"
        elif sim >= 0.95:
            verdict, level = ref_sp[best].split()[0] + " sp.", "genus"
        else:
            verdict, level = "unassigned", "unassigned"
        rows.append({"sample_id": r.get("sample_id"), "marker": r.get("marker", ""),
                     "best_match": ref_sp[best], "similarity": round(sim, 4),
                     "assignment": verdict, "level": level})
    res.tables["条形码比对"] = pd.DataFrame(rows)
    n_un = sum(1 for r in rows if r["level"] == "unassigned")
    res.limitations.append("相似度为 k-mer Jaccard 替代值，非 BLAST/最大似然比对；阈值 0.98/0.95 需按标记校正")
    return {"n": len(rows), "unassigned": n_un, "thresholds": {"species": 0.98, "genus": 0.95}}


def _block_name_mapping(df: pd.DataFrame, st: StudyType, res: RunResult) -> dict:
    rows = []
    for name in sorted(set(df.get("species_name", pd.Series(dtype=str)).astype(str))):
        if not name:
            continue
        card = species_card(name)
        raw = ""
        if "species_name_raw" in df.columns:
            sub = df[df["species_name"].astype(str) == name]
            raw = "、".join(sorted(set(sub["species_name_raw"].astype(str))))
        rows.append({"地方名/原始名": raw, "中药正名": card["cn"], "拉丁名": name,
                     "科": card["family"], "映射状态": "mapped" if card["cn"] else "unmapped",
                     "依据": card["source"]})
    res.tables["物种映射"] = pd.DataFrame(rows)
    unmapped = [r for r in rows if r["映射状态"] == "unmapped"]
    if unmapped:
        res.limitations.append(f"{len(unmapped)} 个物种未映射到中文正名，已单列，未合并")
    return {"n": len(rows), "unmapped": len(unmapped)}


def _block_suitability(df: pd.DataFrame, st: StudyType, res: RunResult, alpha: float) -> dict:
    # 环境变量显式优先：列名以 env_ 开头（env_source/version/resolution 除外）
    explicit = [c for c in df.columns
                if c.startswith("env_") and c not in ("env_source", "env_version", "env_resolution")]
    if explicit:
        env_cols, selection = explicit, "explicit_env_prefix"
    else:
        env_cols = [c for c in df.columns if c not in ID_LIKE
                    and pd.to_numeric(df[c], errors="coerce").notna().mean() > 0.6]
        env_cols = [c for c in env_cols if c not in ("latitude", "longitude")]
        selection = "all_numeric"
        if env_cols:
            res.limitations.append("未用 `env_` 前缀标记环境变量，已将全部数值列纳入模型；"
                                   "把环境列改名为 `env_年均温` 这类前缀可避免品质指标混入")
    if not env_cols:
        res.skipped.append("suitability：缺环境变量列（温度/降水/海拔/土壤等）")
        return {"skipped": "no_env_variables"}
    label_col = next((c for c in ("presence", "label", "occurrence") if c in df.columns), None)
    out: Dict[str, object] = {"env_variables": env_cols, "n": int(len(df)),
                              "env_selection": selection}

    if label_col and set(pd.to_numeric(df[label_col], errors="coerce").dropna().unique()) <= {0, 1} \
            and pd.to_numeric(df[label_col], errors="coerce").nunique() == 2:
        y = pd.to_numeric(df[label_col], errors="coerce").to_numpy(dtype=float)
        X = df[env_cols].apply(pd.to_numeric, errors="coerce")
        X = X.fillna(X.median()).to_numpy(dtype=float)
        fit = S.fit_logistic(X, y)
        out["model"] = "logistic_regression"
        out["auc"] = fit["auc"]
        separated = bool(fit.get("separation_suspected"))
        out["separation_suspected"] = separated
        pvals = [None] * len(fit["p"]) if separated else fit["p"]
        coef = pd.DataFrame({"变量": ["截距"] + env_cols, "系数": fit["coef"],
                             "标准误": fit["se"], "z": fit["z"], "p": pvals})
        if separated:
            res.limitations.append(
                "出现完全/近似完全分离（AUC=1 或系数/标准误爆炸）：样本量相对变量数不足，"
                "**系数与 p 值不可解释**，只能说明该批样本在环境空间上可分；请补样本或减变量")
        res.tables["适生模型系数"] = coef
        prob = S.sigmoid(np.column_stack([np.ones(len(X)), X]) @ np.asarray(fit["coef"]))
        res.tables["适生概率"] = pd.DataFrame({"sample_id": df["sample_id"], "label": y,
                                              "probability": prob,
                                              "above_threshold": prob >= 0.5})
        if fit["auc"] == fit["auc"]:
            if fit["auc"] < 0.7:
                res.limitations.append(f"模型 AUC={fit['auc']:.3f} < 0.7，判别力弱，仅作探索性结果")
            else:
                res.limitations.append(f"模型 AUC={fit['auc']:.3f}；逻辑回归判别力不等于生态位真实性")
        out["coefficients"] = coef.to_dict("records")
        return out

    # 无背景点：环境包络 + 马氏距离（声明为非 MaxEnt）
    X = df[env_cols].apply(pd.to_numeric, errors="coerce")
    X = X.fillna(X.median())
    lo = X.quantile(0.05); hi = X.quantile(0.95)
    inside = ((X >= lo) & (X <= hi)).mean(axis=1)
    mu = X.mean().to_numpy(); cov = np.cov(X.to_numpy().T) + np.eye(len(env_cols)) * 1e-6
    inv = np.linalg.pinv(cov)
    md = np.array([math.sqrt(max((row - mu) @ inv @ (row - mu), 0)) for row in X.to_numpy()])
    out.update({"model": "environmental_envelope", "envelope_inclusion": inside.tolist(),
                "mahalanobis": md.tolist()})
    res.tables["环境包络评分"] = pd.DataFrame({"sample_id": df["sample_id"],
                                              "包络内变量比例": inside, "马氏距离": md})
    res.limitations.append("未提供背景点（presence=0），采用环境包络+马氏距离的简化适生评分，"
                           "不等同于 MaxEnt/BIOCLIM 输出；需在方法中如实声明")
    return out


def _block_growth(df: pd.DataFrame, st: StudyType, res: RunResult) -> dict:
    tcol = next((c for c in TIME_CANDIDATES if c in df.columns), None)
    if not tcol:
        res.skipped.append("growth_curve：无时间列（time/days/weeks/stage 等）")
        return {"skipped": "no_time_column"}
    vals = numeric_columns(df)
    rows, fits = [], {}
    for v in vals:
        f = S.growth_curve(df[tcol], df[v])
        fits[v] = f
        if f.get("best"):
            rows.append({"指标": v, "时间列": tcol, "最优模型": f["best"], "R2": round(f["best_r2"], 4),
                         "数据点": f["n"]})
    res.tables["增长曲线拟合"] = pd.DataFrame(rows) if rows else pd.DataFrame([{"提示": "无可用拟合"}])
    return fits


def _block_draft_assessment(df: pd.DataFrame, st: StudyType, res: RunResult) -> dict:
    lat = pd.to_numeric(df.get("latitude"), errors="coerce")
    lon = pd.to_numeric(df.get("longitude"), errors="coerce")
    mask = lat.notna() & lon.notna()
    pts = np.column_stack([lon[mask], lat[mask]])
    out: Dict[str, object] = {"n_points": int(len(pts)), "criteria": []}
    if len(pts) < 5:
        out["note"] = "分布点 < 5，不计算分布区面积类指标（IUCN 准则 B 不适用）"
        res.tables["保护评估草案"] = pd.DataFrame([{"项目": "分布点", "值": len(pts),
                                                    "说明": out["note"]}])
        res.limitations.append("分布点不足 5 个，保护评估草案不完整，不得据此推断受威胁等级")
        return out
    # 平面近似（km）：赤道 111.32 km/度
    lat0 = np.radians(pts[:, 1].mean())
    xy = np.column_stack([pts[:, 0] * 111.32 * math.cos(lat0), pts[:, 1] * 110.57])
    try:
        if len(np.unique(np.round(xy[:, 0], 6))) < 3 and len(np.unique(np.round(xy[:, 1], 6))) < 3:
            raise ValueError("分布点近似共线")
        hull = ConvexHull(xy)
        eoo = float(hull.volume)  # 2D 凸包"体积"即面积
    except Exception as e:
        eoo = float("nan")
        res.limitations.append(f"分布点几何退化（{e}），EOO 不可靠，需补充真实分布点")
    # AOO：2×2 km 网格占用数 × 4 km²
    cells = {(int(x // 2), int(y // 2)) for x, y in xy}
    aoo = len(cells) * 4.0
    d = distance_matrix(xy, xy)
    np.fill_diagonal(d, np.inf)
    nn = d.min(axis=1)
    out.update({"EOO_km2": eoo, "AOO_km2": aoo, "n_cells_2km": len(cells),
                "nn_distance_median_km": float(np.median(nn)),
                "nn_distance_max_km": float(np.max(nn))})
    rows = [
        {"准则": "B1 分布区面积(EOO)", "值": f"{eoo:.1f} km²" if eoo == eoo else "NA",
         "阈值提示": "EOO<2000 或 AOO<10 需进一步评估", "数据要求": "分布点、去重规则、投影"},
        {"准则": "B2 占有面积(AOO)", "值": f"{aoo:.1f} km²（2km 网格 {len(cells)} 个）",
         "阈值提示": "AOO<10 km²", "数据要求": "2×2 km 网格标准"},
        {"准则": "B 亚准则(a) 严重破碎", "值": f"最近邻间距中位数 {np.median(nn):.1f} km",
         "阈值提示": "需结合栖息地连续性判断", "数据要求": "栖息地图层"},
        {"准则": "D 种群规模", "值": "缺数据", "阈值提示": "成熟个体数<250/50", "数据要求": "种群计数"},
        {"准则": "威胁与保护行动", "值": "、".join(sorted(set(df["threat"].astype(str)))) if "threat" in df.columns else "缺数据",
         "阈值提示": "—", "数据要求": "威胁分类（IUCN Threats Classification）"},
    ]
    res.tables["保护评估草案"] = pd.DataFrame(rows)
    res.limitations.append("保护评估为按规则计算的草案（EOO/AOO 为平面近似），不替代 IUCN 正式评估")
    out["criteria"] = rows
    return out


def _block_enrichment(df: pd.DataFrame, st: StudyType, res: RunResult, extras: Dict) -> dict:
    from scipy import stats as _sci          # 避免与形参 st（StudyType）同名冲突
    sets = extras.get("gene_sets")
    genes = extras.get("genes")
    if not genes:
        vals = numeric_columns(df)
        if "gene" in df.columns:
            genes = sorted(set(df["gene"].astype(str)))
    if not genes:
        res.skipped.append("enrichment：未提供差异基因列表或 gene 列")
        return {"skipped": "no_genes"}
    if not sets:
        res.skipped.append("enrichment：未提供基因集（GMT/字典），不做通路富集（不得编造通路）")
        res.limitations.append("缺基因集文件，通路富集未执行；报告中不得出现未计算的通路 p 值")
        return {"skipped": "no_gene_sets", "n_genes": len(genes)}
    genes = set(genes)
    universe = set().union(*[set(v) for v in sets.values()])
    rows = []
    for name, members in sets.items():
        mem = set(members) & universe
        if not mem:
            continue
        k = len(genes & mem)
        N, K, n = len(universe), len(mem), len(genes)
        p = float(_sci.hypergeom.sf(k - 1, N, K, n)) if k > 0 else 1.0
        rows.append({"通路/基因集": name, "命中数": k, "基因集大小": K, "背景大小": N,
                     "p": p, "命中基因": "、".join(sorted(genes & mem))})
    if rows:
        for r, q in zip(rows, S.bh([r["p"] for r in rows])):
            r["q(BH)"] = q
    res.tables["通路富集"] = pd.DataFrame(rows) if rows else pd.DataFrame([{"提示": "无命中"}])
    return {"n": len(rows), "universe": len(universe)}


# ------------------------------------------------------------------ 引擎
BLOCK_FUNCS = {
    "desc": _block_desc,
    "group_effect": _block_group_effect,
    "correlation": _block_correlation,
    "contingency": _block_contingency,
    "diversity": _block_diversity,
    "community": _block_community,
    "genetic_diversity": _block_genetics,
    "barcode": _block_barcode,
    "name_mapping": _block_name_mapping,
    "suitability": _block_suitability,
    "growth_curve": _block_growth,
    "draft_assessment": _block_draft_assessment,
    "enrichment": _block_enrichment,
}

SPECIFIC_LIMITS = {
    "taxonomy": "条形码结论受参考库完整度限制；库外物种只能标 unassigned",
    "genetics": "遗传多样性不能替代居群遗传结构（需 Fst/Structure 等专门分析）",
    "ecology": "适生区为统计模型输出，不能作为种植推广的唯一依据",
    "cultivation": "田间试验结论受地块、年份、气候影响，跨年跨点需重复验证",
    "metabolism": "代谢物注释等级（Level 1–4）决定结论强度，未标级别者按 Level 3 处理",
    "microbiome": "16S/ITS 扩增子数据不能直接推断功能或表型",
    "breeding": "参试材料与地点有限，排序结果不代表区域适应性",
    "conservation": "保护评估草案不替代 IUCN 正式评估与专家评议",
    "postharvest": "加工参数未标准化时，成分差异可能来自工艺而非材料",
    "biotech": "离体体系结果不能外推到田间或工业化生产",
    "ethnobotany": "用途记录为受访者陈述，未做临床验证",
}


def run_analysis(df: pd.DataFrame, study_type: str = "general", extras: Optional[Dict] = None,
                 alpha: float = 0.05, allow_synthetic: bool = False) -> RunResult:
    st = get_type(study_type)
    extras = extras or {}
    contract = validate(df, st.key, allow_synthetic=allow_synthetic)
    res = RunResult(study_type=st, contract=contract, blocks={}, tables={})
    res.limitations.extend([
        "本工具只做确定性统计，不产生 AI 结论；所有数字可由输入表与参数复算",
        "相关不等于因果；观察性数据不支持因果表述",
    ])
    if st.key in SPECIFIC_LIMITS:
        res.limitations.append(SPECIFIC_LIMITS[st.key])
    res.provenance = {"study_type": st.key, "alpha": alpha, "seed": S.SEED,
                      "n_rows": int(len(df)), "n_cols": int(df.shape[1]),
                      "species_normalization": contract.normalization}
    if not contract.ok:
        return res

    clean = contract.df
    for block in st.blocks:
        fn = BLOCK_FUNCS.get(block)
        if fn is None:
            res.skipped.append(f"未知统计块 {block}")
            continue
        try:
            if block in ("group_effect", "suitability"):
                res.blocks[block] = fn(clean, st, res, alpha)
            elif block in ("diversity", "community", "genetic_diversity", "barcode", "enrichment"):
                res.blocks[block] = fn(clean, st, res, extras)
            else:
                res.blocks[block] = fn(clean, st, res)
        except Exception as e:  # 单块失败不影响其他块，但必须记录
            res.skipped.append(f"{block} 执行异常：{type(e).__name__}: {e}")
    return res


def extras_from_paths(paths: Dict[str, str]) -> Dict[str, object]:
    """把 CLI 传入的附加表路径读成引擎需要的对象。"""
    import json

    from .contract import read_samples

    out: Dict[str, object] = {}
    for key, p in (paths or {}).items():
        if not p:
            continue
        if key == "gene_sets" and str(p).endswith(".json"):
            out[key] = json.loads(Path(p).read_text(encoding="utf-8"))
        elif key == "genes":
            txt = Path(p).read_text(encoding="utf-8")
            out[key] = [g.strip() for g in txt.splitlines() if g.strip()]
        else:
            out[key] = read_samples(p)
    return out
