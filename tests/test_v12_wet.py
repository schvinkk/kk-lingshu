"""v0.12：湿实验数据管理（方法学验证统计 / 异常值人工审核 / 审计日志）测试。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from lingshu import wet


def test_calibration_ols_lod_loq():
    df = pd.DataFrame({"concentration": [1, 2, 5, 10, 20], "response": [102, 204, 498, 1005, 1998]})
    r = wet.calibration_stats(df)
    assert r["n_levels"] == 5 and r["n_points"] == 5
    assert r["r2"] > 0.9999
    assert abs(r["slope"] - 99.82) < 1.0
    # LOD = 3.3σ/S, LOQ = 10σ/S
    assert r["lod"] == pytest.approx(3.3 * r["s_yx"] / r["slope"], rel=1e-6)
    assert r["loq"] == pytest.approx(10.0 * r["s_yx"] / r["slope"], rel=1e-6)
    # 少于 5 个浓度水平给出复核提示
    r2 = wet.calibration_stats(df.head(4))
    assert any("5" in f for f in r2["review_flags"])


def test_precision_and_grubbs_flag_only():
    rows = []
    for c, base in [(10, 1000.0), (50, 5000.0)]:
        for day, f in [("D1", 1.0), ("D2", 1.01)]:
            for v in [base * f, base * f * 1.005, base * f * 0.995]:
                rows.append({"concentration": c, "day": day, "measured": v})
    rows[-1]["measured"] = 6500.0  # 明显异常
    r = wet.precision_stats(pd.DataFrame(rows))
    s = r["summary"].set_index("concentration")
    assert s.loc[10, "n"] == 6 and s.loc[10, "n_days"] == 2
    assert s.loc[10, "rsd_pct"] < 2.0
    assert s.loc[50, "rsd_pct"] > 2.0  # 异常值未被自动剔除，拉高 RSD
    assert len(r["outliers"]) == 1 and r["outliers"][0]["dataset"] == "precision"
    g = wet.grubbs_test([10, 10.1, 9.9, 10.05, 9.95, 30])
    assert g["is_outlier"] and g["g"] > g["g_crit"]
    assert wet.grubbs_test([1, 2])["g"] is None  # n<3 不检验


def test_recovery_with_and_without_background():
    df = pd.DataFrame({"level": ["low"] * 3 + ["high"] * 3,
                       "added": [10, 10, 10, 50, 50, 50],
                       "sample": [5, 5, 5, 5, 5, 5],
                       "found": [14.5, 14.8, 14.7, 53.5, 54.0, 52.5]})
    r = wet.recovery_stats(df)
    s = r["summary"].set_index("level")
    assert s.loc["low", "mean_recovery_pct"] == pytest.approx(96.67, abs=0.2)
    assert s.loc["high", "mean_recovery_pct"] == pytest.approx(96.67, abs=0.2)
    assert len(r["outliers"]) == 0


def test_project_validation_audit_and_review(tmp_path: Path):
    cal = tmp_path / "cal.csv"
    pd.DataFrame({"concentration": [1, 2, 5, 10, 20], "response": [102, 204, 498, 1005, 1998]}).to_csv(
        cal, index=False, encoding="utf-8-sig")
    prec = tmp_path / "prec.csv"
    rows = []
    for c, base in [(10, 1000.0), (50, 5000.0)]:
        for day, f in [("D1", 1.0), ("D2", 1.01)]:
            for v in [base * f, base * f * 1.005, base * f * 0.995]:
                rows.append({"concentration": c, "day": day, "measured": v})
    rows[-1]["measured"] = 6500.0
    pd.DataFrame(rows).to_csv(prec, index=False, encoding="utf-8-sig")
    rec = tmp_path / "rec.csv"
    pd.DataFrame({"level": ["low"] * 3, "added": [10, 10, 10], "found": [9.6, 9.8, 9.7]}).to_csv(
        rec, index=False, encoding="utf-8-sig")
    proj = tmp_path / "proj"
    res = wet.run_validation(proj, calibration=cal, precision=prec, recovery=rec, analyte="黄芪甲苷")
    assert res["report"].exists() and (proj / "derived" / "outliers.csv").exists()
    assert (proj / "figures" / "calibration_curve.png").exists()
    assert len(res["outliers_df"]) == 1 and res["outliers_df"].iloc[0]["outlier_id"] == "O001"
    # 原始副本只读且有 SHA-256
    raw_files = list((proj / "raw").glob("*"))
    assert len(raw_files) == 3
    assert all(not os.access(f, os.W_OK) for f in raw_files) or os.name == "nt"
    logs = [json.loads(x) for x in (proj / "audit_log.jsonl").read_text("utf-8").splitlines()]
    assert any(e["action"] == "validate" and e.get("analyte") == "黄芪甲苷" for e in logs)
    assert any(e["action"] == "register_raw" and len(e.get("sha256", "")) == 64 for e in logs)
    # 人工审核必填理由；写入审计日志并可复现报告
    with pytest.raises(ValueError):
        wet.review_outlier(proj, "O001", "exclude", "  ")
    r = wet.review_outlier(proj, "O001", "exclude", "进样瓶破损，复测替代", reviewer="张三")
    assert r["decision"] == "exclude"
    logs2 = [json.loads(x) for x in (proj / "audit_log.jsonl").read_text("utf-8").splitlines()]
    assert logs2[-1]["action"] == "outlier_review" and logs2[-1]["outlier_id"] == "O001"
    rep = res["report"].read_text("utf-8")
    assert "异常值" in rep and "不自动剔除" in rep

    # CLI 入口
    from lingshu.cli import main
    argv = sys.argv[:]
    try:
        sys.argv = ["lingshu", "wet", "validate", "--project", str(tmp_path / "proj2"),
                    "--calibration", str(cal), "--precision", str(prec), "--analyte", "测试"]
        assert main() in (None, 0)
        sys.argv = ["lingshu", "wet", "review", "--project", str(tmp_path / "proj2"),
                    "--outlier", "O001", "--decision", "keep", "--reason", "复核后保留"]
        assert main() in (None, 0)
    finally:
        sys.argv = argv