"""湿实验数据管理（v0.12）：原始数据登记、方法学验证统计、异常值提示与人工审核。

设计原则（对应 ALCOA+ 与 ICH Q2(R2)）：
- **只管理、不生成**实验数据；原始文件复制进 project/raw/ 后设为只读，记录 SHA-256，不覆盖。
- 线性/准确度/精密度/LOD/LOQ 全部为确定性统计；公式写入 `docs/方法学验证.md`。
- **异常值只提示、不自动删除**：Grubbs 检验仅标注候选；是否剔除必须 `wet review` 人工确认并记入审计日志。
- 所有操作追加到 `audit_log.jsonl`（时间、版本、输入哈希、参数），不修改历史记录。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import statistics as st
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from .config import VERSION

# ICH Q2(R2) 与常见方法学参考阈值（仅提示，不是法规判定）
REF_R2 = 0.99
REF_RECOVERY = (80.0, 120.0)
REF_RSD = 2.0


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _read_table(p: Path) -> pd.DataFrame:
    if p.suffix.lower() in (".xlsx", ".xls", ".xlsm"):
        df = pd.read_excel(p)
    else:
        df = None
        for enc in ("utf-8-sig", "gbk", "gb18030", "utf-8"):
            try:
                df = pd.read_csv(p, sep=None, engine="python", encoding=enc)
                break
            except (UnicodeDecodeError, LookupError):
                continue
        if df is None:
            raise ValueError(f"无法读取 CSV：{p}")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _col(df: pd.DataFrame, *names: str) -> Optional[str]:
    low = {str(c).strip().lower(): c for c in df.columns}
    for n in names:
        if n.lower() in low:
            return low[n.lower()]
    return None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _init_project(project: str | Path, name: Optional[str] = None) -> Path:
    p = Path(project)
    (p / "raw").mkdir(parents=True, exist_ok=True)
    (p / "derived").mkdir(parents=True, exist_ok=True)
    (p / "figures").mkdir(parents=True, exist_ok=True)
    meta = p / "project.json"
    if not meta.exists():
        meta.write_text(json.dumps({
            "project": name or p.name, "created_at": _now(), "created_by_version": VERSION,
            "policy": "raw files are read-only; outliers are flagged only, never auto-deleted",
        }, ensure_ascii=False, indent=2), "utf-8")
    return p


def _audit(project: Path, action: str, detail: Dict) -> None:
    rec = {"time": _now(), "version": VERSION, "action": action, **detail}
    with open(project / "audit_log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")


def register_raw(project: str | Path, file_path: str | Path, kind: str = "raw",
                 meta: Optional[Dict] = None) -> Dict:
    """登记原始文件：复制进 project/raw/、设只读、记录 SHA-256；同一内容不重复复制。"""
    p = _init_project(project)
    src = Path(file_path).expanduser()
    if not src.exists():
        raise FileNotFoundError(f"找不到原始文件：{src}")
    h = _sha256(src)
    dest = p / "raw" / f"{h[:12]}_{src.name}"
    created = False
    if not dest.exists():
        shutil.copy2(src, dest)
        try:
            os.chmod(dest, 0o444)
        except OSError:
            pass
        created = True
    rec = {
        "registered_at": _now(), "kind": kind, "original_name": src.name,
        "original_path": str(src), "raw_file": str(dest.relative_to(p)),
        "sha256": h, "size_bytes": src.stat().st_size, **(meta or {}),
    }
    _audit(p, "register_raw", {"raw_file": rec["raw_file"], "sha256": h, "kind": kind, "copied": created})
    return rec


# --------------------------------------------------------------------------- #
# 方法学验证统计
# --------------------------------------------------------------------------- #
def grubbs_test(values: Sequence[float], alpha: float = 0.05) -> Dict[str, object]:
    """双侧 Grubbs 检验（n=3–30）。返回 G、G_crit、是否显著（显著仅提示为候选异常值）。"""
    from scipy import stats

    vals = np.asarray([float(v) for v in values if pd.notna(v)], dtype=float)
    n = len(vals)
    if n < 3 or n > 30:
        return {"n": n, "g": None, "g_crit": None, "is_outlier": False, "reason": "n<3 或 n>30，不做 Grubbs 检验"}
    sd = float(np.std(vals, ddof=1))
    if sd <= 1e-12:
        return {"n": n, "g": None, "g_crit": None, "is_outlier": False, "reason": "标准差为 0"}
    mean = float(np.mean(vals))
    idx = int(np.argmax(np.abs(vals - mean)))
    g = float(abs(vals[idx] - mean) / sd)
    t = float(stats.t.ppf(1.0 - alpha / (2.0 * n), n - 2))
    g_crit = (n - 1) / np.sqrt(n) * np.sqrt(t * t / (n - 2 + t * t))
    return {"n": n, "g": round(g, 4), "g_crit": round(float(g_crit), 4),
            "is_outlier": bool(g > g_crit), "index": idx, "value": float(vals[idx]),
            "mean": round(mean, 6), "sd": round(sd, 6), "reason": ""}


def calibration_stats(df: pd.DataFrame, alpha: float = 0.05) -> Dict[str, object]:
    """标准曲线：OLS 回归、R²、残差 SD、LOD=3.3σ/S、LOQ=10σ/S（ICH Q2(R2)）。"""
    c_col = _col(df, "concentration", "conc", "浓度", "浓度水平", "x")
    r_col = _col(df, "response", "area", "peak_area", "峰面积", "响应", "y")
    if not c_col or not r_col:
        raise ValueError("标准曲线表需含列：concentration（浓度）与 response（峰面积/响应）")
    d = df[[c_col, r_col]].apply(pd.to_numeric, errors="coerce").dropna()
    d.columns = ["x", "y"]
    if len(d) < 2 or d["x"].nunique() < 2:
        raise ValueError("标准曲线至少需要 2 个浓度点、2 条记录")
    x, y = d["x"].to_numpy(float), d["y"].to_numpy(float)
    n = len(x)
    slope, intercept = np.polyfit(x, y, 1)
    y_hat = intercept + slope * x
    ss_res = float(np.sum((y - y_hat) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else float("nan")
    s_yx = float(np.sqrt(ss_res / (n - 2))) if n > 2 else float("nan")
    lod = 3.3 * s_yx / slope if slope > 0 and np.isfinite(s_yx) else float("nan")
    loq = 10.0 * s_yx / slope if slope > 0 and np.isfinite(s_yx) else float("nan")
    n_levels = int(d["x"].nunique())
    review = []
    if n_levels < 5:
        review.append(f"浓度水平仅 {n_levels} 个（ICH Q2(R2) 建议至少 5 个）")
    if not (r2 >= REF_R2):
        review.append(f"R²={r2:.4f} < {REF_R2}（常见参考阈值）")
    resid = y - y_hat
    # 残差游程符号检验（n≥8 时给提示；不替代正式回归诊断）
    signs = np.sign(resid)
    runs = int(1 + np.sum(signs[1:] != signs[:-1])) if n >= 2 else 0
    res_df = pd.DataFrame({"concentration": x, "response": y, "predicted": y_hat,
                           "residual": resid, "pct_residual": np.where(y != 0, resid / y * 100, np.nan)})
    return {
        "n_points": n, "n_levels": n_levels, "slope": float(slope), "intercept": float(intercept),
        "r2": float(r2), "s_yx": float(s_yx) if np.isfinite(s_yx) else None,
        "lod": float(lod) if np.isfinite(lod) else None, "loq": float(loq) if np.isfinite(loq) else None,
        "residual_runs": runs, "residuals": res_df, "review_flags": review,
    }


def precision_stats(df: pd.DataFrame) -> Dict[str, object]:
    """精密度：日内重复性（pooled within-day SD）、日间中间精密度（daily means SD）、总 RSD。"""
    c_col = _col(df, "concentration", "conc", "浓度", "nominal", "level", "水平")
    v_col = _col(df, "measured", "value", "response", "peak_area", "测得量", "测定值", "含量", "response")
    day_col = _col(df, "day", "日期", "run", "批次")
    if not c_col or not v_col:
        raise ValueError("精密度表需含列：concentration（浓度/水平）与 measured（测得值/响应），可选 day（日期）")
    d = df.copy()
    d[c_col] = pd.to_numeric(d[c_col], errors="coerce")
    d[v_col] = pd.to_numeric(d[v_col], errors="coerce")
    d = d.dropna(subset=[c_col, v_col])
    d["_day"] = d[day_col].astype(str) if day_col else "D1"
    rows, groups = [], []
    for conc, sub in d.groupby(c_col, sort=True):
        vals = sub[v_col].to_numpy(float)
        mean = float(np.mean(vals))
        sd = float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0
        rsd = sd / abs(mean) * 100 if mean != 0 else float("nan")
        within_vars, daily_means, daily_rsd = [], [], []
        for day, ds in sub.groupby("_day"):
            dv = ds[v_col].to_numpy(float)
            if len(dv) > 1:
                ds_sd = float(np.std(dv, ddof=1))
                within_vars.append((len(dv) - 1, ds_sd ** 2))
                daily_rsd.append(ds_sd / abs(np.mean(dv)) * 100 if np.mean(dv) != 0 else float("nan"))
            daily_means.append(float(np.mean(dv)))
        if within_vars:
            dof = sum(w[0] for w in within_vars)
            pooled = float(np.sqrt(sum(w[0] * w[1] for w in within_vars) / dof)) if dof > 0 else 0.0
            rep_rsd = pooled / abs(mean) * 100 if mean != 0 else float("nan")
        else:
            pooled, rep_rsd = 0.0, float("nan")
        if len(daily_means) > 1:
            between = float(np.std(daily_means, ddof=1)) / abs(mean) * 100 if mean != 0 else float("nan")
        else:
            between = float("nan")
        rows.append({"concentration": float(conc), "n": len(vals), "mean": round(mean, 6),
                     "sd": round(sd, 6), "rsd_pct": round(rsd, 3) if np.isfinite(rsd) else np.nan,
                     "n_days": len(daily_means), "within_day_pooled_sd": round(pooled, 6),
                     "repeatability_rsd_pct": round(rep_rsd, 3) if np.isfinite(rep_rsd) else np.nan,
                     "between_day_rsd_pct": round(between, 3) if np.isfinite(between) else np.nan})
        # Grubbs 提示（按浓度组）
        gt = grubbs_test(vals)
        if gt["is_outlier"]:
            groups.append({"dataset": "precision", "group": f"concentration={conc:g}", "idx_in_group": gt["index"],
                           "value": gt["value"], "n": gt["n"], "grubbs_g": gt["g"], "grubbs_crit": gt["g_crit"],
                           "reason": "Grubbs 双侧检验提示候选异常值（仅提示，不剔除）"})
    summary = pd.DataFrame(rows)
    flags = []
    bad = summary[summary["rsd_pct"] > REF_RSD]
    if len(bad):
        flags.append(f"{len(bad)} 个浓度组总 RSD > {REF_RSD}%（常见参考阈值，是否合格以方法标准为准）")
    return {"summary": summary, "outliers": groups, "review_flags": flags}


def recovery_stats(df: pd.DataFrame) -> Dict[str, object]:
    """加样回收率：recovery% = (found − sample) / added × 100（无 sample 列时 found/added×100）。"""
    a_col = _col(df, "added", "spiked", "added_amount", "加入量", "加样量")
    f_col = _col(df, "found", "measured", "found_amount", "测得量", "测定量")
    s_col = _col(df, "sample", "background", "本底", "样品本底")
    l_col = _col(df, "level", "水平", "浓度水平", "group")
    if not a_col or not f_col:
        raise ValueError("回收率表需含列：added（加入量）与 found（测得量），可选 sample（本底）、level（水平）")
    d = df.copy()
    for c in [a_col, f_col] + ([s_col] if s_col else []):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna(subset=[a_col, f_col])
    if s_col:
        d[s_col] = pd.to_numeric(d[s_col], errors="coerce").fillna(0.0)
        d["_rec"] = (d[f_col] - d[s_col]) / d[a_col] * 100
    else:
        d["_rec"] = d[f_col] / d[a_col] * 100
    d["_level"] = d[l_col].astype(str) if l_col else "全部"
    rows, outliers = [], []
    for lv, sub in d.groupby("_level", sort=False):
        v = sub["_rec"].to_numpy(float)
        mean = float(np.mean(v))
        sd = float(np.std(v, ddof=1)) if len(v) > 1 else 0.0
        rsd = sd / abs(mean) * 100 if mean != 0 else float("nan")
        rows.append({"level": lv, "n": len(v), "mean_recovery_pct": round(mean, 3),
                     "sd": round(sd, 3), "rsd_pct": round(rsd, 3) if np.isfinite(rsd) else np.nan})
        gt = grubbs_test(v)
        if gt["is_outlier"]:
            outliers.append({"dataset": "recovery", "group": f"level={lv}", "idx_in_group": gt["index"],
                             "value": round(gt["value"], 3), "n": gt["n"], "grubbs_g": gt["g"],
                             "grubbs_crit": gt["g_crit"], "reason": "Grubbs 双侧检验提示候选异常值（仅提示，不剔除）"})
    summary = pd.DataFrame(rows)
    flags = []
    lo, hi = REF_RECOVERY
    bad = summary[(summary["mean_recovery_pct"] < lo) | (summary["mean_recovery_pct"] > hi)]
    if len(bad):
        flags.append(f"{len(bad)} 个水平平均回收率超出 {lo:g}–{hi:g}%（常见参考阈值，是否合格以方法标准为准）")
    return {"summary": summary, "outliers": outliers, "review_flags": flags}


# --------------------------------------------------------------------------- #
# 项目级验证 + 报告 + 人工审核
# --------------------------------------------------------------------------- #
def run_validation(project: str | Path, calibration: Optional[str | Path] = None,
                   precision: Optional[str | Path] = None, recovery: Optional[str | Path] = None,
                   analyte: str = "", alpha: float = 0.05) -> Dict[str, object]:
    p = _init_project(project)
    der = p / "derived"
    der.mkdir(exist_ok=True)
    if not any([calibration, precision, recovery]):
        raise ValueError("至少提供 --calibration / --precision / --recovery 之一")
    inputs: Dict[str, str] = {}
    registered: List[Dict] = []
    result: Dict[str, object] = {"analyte": analyte, "outliers": [], "review_flags": [], "tables": {}}
    if calibration:
        registered.append(register_raw(p, calibration, kind="calibration"))
        inputs["calibration"] = str(calibration)
        cal = calibration_stats(_read_table(Path(calibration)), alpha=alpha)
        cal["residuals"].to_csv(der / "calibration_residuals.csv", index=False, encoding="utf-8-sig")
        result["tables"].update({
            "n_points": cal["n_points"], "n_levels": cal["n_levels"], "slope": cal["slope"],
            "intercept": cal["intercept"], "r2": cal["r2"], "s_yx": cal["s_yx"],
            "lod": cal["lod"], "loq": cal["loq"], "residual_runs": cal["residual_runs"],
        })
        result["review_flags"] += [f"标准曲线：{x}" for x in cal["review_flags"]]
        _cal_plot(cal["residuals"], p / "figures" / "calibration_curve")
    if precision:
        registered.append(register_raw(p, precision, kind="precision"))
        inputs["precision"] = str(precision)
        pr = precision_stats(_read_table(Path(precision)))
        pr["summary"].to_csv(der / "precision_summary.csv", index=False, encoding="utf-8-sig")
        result["tables"]["precision"] = pr["summary"]
        result["outliers"] += pr["outliers"]
        result["review_flags"] += pr["review_flags"]
    if recovery:
        registered.append(register_raw(p, recovery, kind="recovery"))
        inputs["recovery"] = str(recovery)
        rc = recovery_stats(_read_table(Path(recovery)))
        rc["summary"].to_csv(der / "recovery_summary.csv", index=False, encoding="utf-8-sig")
        result["tables"]["recovery"] = rc["summary"]
        result["outliers"] += rc["outliers"]
        result["review_flags"] += rc["review_flags"]

    # 异常值列表（只提示不删除）
    out_rows = []
    for i, o in enumerate(result["outliers"], start=1):
        out_rows.append({"outlier_id": f"O{i:03d}", **o})
    out_df = pd.DataFrame(out_rows, columns=["outlier_id", "dataset", "group", "idx_in_group", "value", "n",
                                             "grubbs_g", "grubbs_crit", "reason"])
    out_df.to_csv(der / "outliers.csv", index=False, encoding="utf-8-sig")
    result["outliers_df"] = out_df
    if outlier_reviews_path(p).exists():
        reviews = pd.read_json(outlier_reviews_path(p), lines=True)
        result["reviews"] = reviews
    else:
        result["reviews"] = pd.DataFrame()

    report = write_validation_report(p, result, analyte=analyte)
    _audit(p, "validate", {"inputs": inputs, "analyte": analyte, "alpha": alpha,
                           "raw_sha256": {r["original_name"]: r["sha256"] for r in registered},
                           "n_outliers_flagged": int(len(out_df)), "report": str(report.relative_to(p))})
    result["project"] = p
    result["report"] = report
    result["registered"] = registered
    return result


def outlier_reviews_path(project: Path) -> Path:
    return Path(project) / "derived" / "outlier_reviews.jsonl"


def review_outlier(project: str | Path, outlier_id: str, decision: str, reason: str,
                   reviewer: str = "") -> Dict:
    if decision not in ("keep", "exclude"):
        raise ValueError("decision 只能是 keep 或 exclude")
    p = Path(project)
    if not reason.strip():
        raise ValueError("必须填写 reason（人工判断依据）")
    out_csv = p / "derived" / "outliers.csv"
    if not out_csv.exists():
        raise FileNotFoundError(f"项目中没有 outliers.csv，请先运行 wet validate：{out_csv}")
    od = pd.read_csv(out_csv, dtype=str)
    row = od[od["outlier_id"] == outlier_id]
    if row.empty:
        raise ValueError(f"未找到 outlier_id={outlier_id}（见 {out_csv}）")
    rec = {"reviewed_at": _now(), "version": VERSION, "outlier_id": outlier_id, "decision": decision,
           "reason": reason.strip(), "reviewer": reviewer.strip(), "outlier_row": row.iloc[0].to_dict()}
    with open(outlier_reviews_path(p), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
    _audit(p, "outlier_review", {"outlier_id": outlier_id, "decision": decision,
                                 "reason": reason.strip(), "reviewer": reviewer.strip()})
    return rec


def _fnum(v, nd: int = 3) -> str:
    return "" if pd.isna(v) else f"{float(v):.{nd}f}"


def write_validation_report(project: Path, result: Dict, analyte: str = "") -> Path:
    der = project / "derived"
    L = ["# 湿实验方法学验证报告", "",
         f"- 分析物：{analyte or '（未填写）'}；生成时间：{_now()}；灵素 v{VERSION}",
         "- 原始数据已复制到 `raw/`（只读）并登记 SHA-256；本报告所有数值均由 `lingshu wet` 确定性计算。", ""]
    t = result.get("tables", {})
    if "slope" in t:
        L += ["## 1. 标准曲线与线性（OLS）", "",
              "| 指标 | 结果 |", "|---|---|",
              f"| 点数 / 浓度水平 | {t['n_points']} / {t['n_levels']} |",
              f"| 回归方程 | y = {t['slope']:.6g} x + {t['intercept']:.6g} |",
              f"| R² | {t['r2']:.6f} |",
              f"| 残差标准差 s(y/x) | {t['s_yx']:.6g} |" if t.get("s_yx") is not None else "| 残差标准差 s(y/x) | NA（点数不足） |",
              f"| LOD = 3.3σ/S | {t['lod']:.6g} |" if t.get("lod") is not None else "| LOD | NA（斜率≤0 或点数不足） |",
              f"| LOQ = 10σ/S | {t['loq']:.6g} |" if t.get("loq") is not None else "| LOQ | NA |",
              "", f"_σ 取回归残差标准差 s(y/x)，S 为斜率（ICH Q2(R2) 3.2.3.3）。残差明细：`derived/calibration_residuals.csv`，图：`figures/calibration_curve.png`。_", ""]
    if "precision" in t:
        L += ["## 2. 精密度", "", "| 浓度 | n | 均值 | SD | 总 RSD% | 天数 | 日内 pooled SD | 重复性 RSD% | 日间 RSD% |",
              "|---|---|---|---|---|---|---|---|---|"]
        for _, r in t["precision"].iterrows():
            L.append(f"| {r['concentration']:g} | {int(r['n'])} | {r['mean']:.6g} | {r['sd']:.6g} | {r['rsd_pct']:.3f} | "
                     f"{int(r['n_days'])} | {r['within_day_pooled_sd']:.6g} | "
                     f"{_fnum(r['repeatability_rsd_pct'])} | {_fnum(r['between_day_rsd_pct'])} |")
        L += ["", "_重复性 RSD%：按浓度对日内方差做自由度加权 pooled SD 再除以总均值；日间 RSD%：各日日均值的 SD 除以总均值。_", ""]
    if "recovery" in t:
        L += ["## 3. 加样回收率", "", "| 水平 | n | 平均回收率% | SD | RSD% |", "|---|---|---|---|---|"]
        for _, r in t["recovery"].iterrows():
            L.append(f"| {r['level']} | {int(r['n'])} | {r['mean_recovery_pct']:.3f} | {r['sd']:.3f} | {r['rsd_pct']:.3f} |")
        L += ["", "_回收率% = (测得量 − 样品本底) / 加入量 × 100；未提供本底列时按 测得量 / 加入量 × 100。_", ""]
    od = result.get("outliers_df")
    L += ["## 4. 异常值提示（Grubbs 双侧检验，仅提示、不自动剔除）", ""]
    if od is not None and len(od):
        L += ["| ID | 数据集 | 组 | 值 | n | G | G_crit | 说明 |", "|---|---|---|---|---|---|---|---|"]
        for _, r in od.iterrows():
            L.append(f"| {r['outlier_id']} | {r['dataset']} | {r['group']} | {r['value']} | {int(r['n'])} | "
                     f"{r['grubbs_g']} | {r['grubbs_crit']} | {r['reason']} |")
        L += ["", "> 异常值是否剔除必须由审核人执行 `lingshu wet review` 并填写理由，记录写入 `audit_log.jsonl`；"
                  "统计结果目前仍按全部数据计算，未自动剔除任何点。", ""]
    else:
        L += ["未发现 Grubbs 提示的候选异常值（或样本量不足未检验）。", ""]
    rv = result.get("reviews")
    if rv is not None and len(rv):
        L += ["## 5. 人工审核记录", "", "| 时间 | outlier_id | 决定 | 审核人 | 理由 |", "|---|---|---|---|---|"]
        for _, r in rv.iterrows():
            L.append(f"| {r['reviewed_at']} | {r['outlier_id']} | {r['decision']} | {r.get('reviewer','')} | {r['reason']} |")
        L.append("")
    L += ["## 6. 提示与边界", ""]
    if result.get("review_flags"):
        for f in result["review_flags"]:
            L.append(f"- {f}")
    else:
        L.append("- 未触发参考阈值提示（不代表方法学验证通过）。")
    L += ["- 参考阈值（R²≥0.99、回收率 80–120%、RSD≤2%）仅为常见提示线，实际接受标准以所依据的药典/ICH Q2(R2)/方法学方案为准。",
          "- Grubbs 检验在 n<3 或 n>30 时不做；检出异常值不等于数据无效，必须结合实验记录人工判断。",
          "- 本模块只管理用户真实实验数据，不生成、不补造任何实验数值；合成示例数据仅用于测试且与真实项目物理分离。"]
    rp = der / "validation_report.md"
    rp.write_text("\n".join(L) + "\n", "utf-8")
    return rp


def _cal_plot(res_df: pd.DataFrame, out_base: Path) -> None:
    from .viz import theme
    import matplotlib.pyplot as plt

    theme.setup_style()
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.8))
    ax = axes[0]
    ax.scatter(res_df["concentration"], res_df["response"], s=22, color=theme.PALETTE["blue"], zorder=3)
    xs = np.linspace(res_df["concentration"].min(), res_df["concentration"].max(), 50)
    coef = np.polyfit(res_df["concentration"], res_df["response"], 1)
    ax.plot(xs, np.polyval(coef, xs), color=theme.PALETTE["red"], lw=1.2)
    ax.set_xlabel("浓度")
    ax.set_ylabel("响应")
    ax.set_title("标准曲线（OLS）", fontsize=10)
    ax = axes[1]
    ax.axhline(0, color="#888888", lw=0.8)
    ax.scatter(res_df["concentration"], res_df["residual"], s=22, color=theme.PALETTE["green"], zorder=3)
    ax.set_xlabel("浓度")
    ax.set_ylabel("残差")
    ax.set_title("残差图", fontsize=10)
    fig.tight_layout()
    theme.save(fig, out_base)