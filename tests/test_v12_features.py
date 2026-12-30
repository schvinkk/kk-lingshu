"""v0.12：处方术语规范化、剂量换算、配伍禁忌拦截与 rx 集成测试。"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from lingshu.pipeline import run_rx
from lingshu.rx import normalize as nz

CONTRACT_CSV = """prescription_name,herb_name,dose,unit,processing,role,source_book,source_edition,notes
测试方A,甘草,6,g,炙,佐使,伤寒论,宋本,
测试方A,海藻,10,g,,使,伤寒论,宋本,
测试方B,黄芪,30,g,,君,,,
测试方B,当归,2,两,,臣,,,
测试方B,生姜,3,片,,佐,,,
测试方C,附子,9,g,制,君,,,
测试方C,半夏,9,g,法,臣,,,
测试方D,关木通,6,g,,君,,,
测试方E,云苓,15,g,,臣,,,
测试方E,双花,10,g,,臣,,,
测试方F,丁香,3,g,,臣,,,
测试方F,郁金,9,g,,臣,,,
"""


def _write(tmp_path: Path) -> Path:
    p = tmp_path / "prescriptions.csv"
    p.write_text(CONTRACT_CSV, encoding="utf-8-sig")
    return p


def test_clean_alias_processing_and_ambiguity():
    alias, known = nz.load_alias_table()
    r = nz.normalize_herb("炙甘草", alias, known)
    assert r["canonical_herb"] == "甘草" and r["processing"] == "炙" and r["match_type"] == "processing"
    r = nz.normalize_herb("法半夏", alias, known)
    assert r["canonical_herb"] == "半夏" and r["processing"] == "法"
    r = nz.normalize_herb("双花", alias, known)
    assert r["canonical_herb"] == "金银花" and r["processing"] == ""
    r = nz.normalize_herb("黄耆", alias, known)   # 繁体 + 异体 → 黄芪
    assert r["canonical_herb"] == "黄芪" and not r["needs_review"]
    r = nz.normalize_herb("蜜炒黄芪", alias, known)  # 通用炮制前缀 + 正名
    assert r["canonical_herb"] == "黄芪" and r["processing"] == "蜜炒"
    r = nz.normalize_herb("芍药", alias, known)   # 歧义名不自动选
    assert r["match_type"] == "ambiguous" and r["needs_review"] and "赤芍" in r["ambiguous_candidates"]
    r = nz.normalize_herb("生地黄", alias, known)
    assert r["canonical_herb"] == "生地黄" and r["processing"] == ""  # 生熟异用不合并
    r = nz.normalize_herb("熟地黄", alias, known)
    assert r["canonical_herb"] == "熟地黄"
    r = nz.normalize_herb("白蒺藜", alias, known)  # 未收录 → 保留原名并标 needs_review
    assert r["match_type"] == "unmatched" and r["needs_review"]
    # 字符定位：原词 "黄芪30g" 中 黄芪 的 span 为 0-2
    r = nz.normalize_herb("黄芪30g", alias, known)
    assert r["raw_herb"] == "黄芪" and r["raw_span"] == "0-2"


def test_dose_conversion_never_silent():
    assert nz.convert_dose(30, 30, "g")["dose_status"] == "direct"
    assert nz.convert_dose(500, 500, "mg")["dose_g"] == 0.5
    assert nz.convert_dose(2, 2, "两", liang_grams=None)["dose_status"] == "ambiguous_unit"
    assert nz.convert_dose(2, 2, "两", liang_grams=30)["dose_g"] == 60.0
    assert nz.convert_dose(3, 3, "钱", liang_grams=30)["dose_g"] == 9.0
    assert nz.convert_dose(3, 3, "片")["dose_status"] == "unconverted_nonstandard"
    assert nz.convert_dose(10, 15, "g")["dose_status"] == "range_not_converted"
    assert nz.convert_dose(10, 10, "")["dose_status"] == "assumed_g"
    assert nz.convert_dose(10, 10, "ml")["dose_status"] == "volume_not_converted"


def test_contraindications_and_audit(tmp_path: Path):
    raw = nz.read_prescription_input(_write(tmp_path))
    res = nz.normalize_records(raw, liang_grams=30)
    rec, contra = res["records"], res["contraindications"]
    blocked = set(contra["formula_id"])
    # 甘草+海藻、附子+半夏、关木通、丁香+郁金 均阻断
    for fid in ["F001", "F003", "F004", "F006"]:
        assert fid in blocked
    # 正常方放行，且炮制/别名归并保留
    assert res["formula_status"]["F002"] == "pass"
    row = rec[(rec["formula_id"] == "F002") & (rec["raw_herb"] == "当归")].iloc[0]
    assert row["dose_g"] == 60.0 and row["dose_status"] == "converted"
    row = rec[(rec["formula_id"] == "F002") & (rec["raw_herb"] == "生姜")].iloc[0]
    assert pd.isna(row["dose_g"]) and row["dose_status"] == "unconverted_nonstandard"
    row = rec[(rec["formula_id"] == "F005") & (rec["raw_herb"] == "云苓")].iloc[0]
    assert row["canonical_herb"] == "茯苓"
    types = set(contra["rule_type"])
    assert {"EIGHTEEN_INCOMPATIBLE", "NINETEEN_RESTRAINT", "ARISTOLOCHIC_ACID"} <= types
    # 警告：制附子/法半夏含毒性警告，但不影响阻断
    assert (res["warnings"]["warning_type"] == "TOXICITY_WARNING").any()

    out = tmp_path / "norm"
    nres = nz.normalize_file(_write(tmp_path), out, liang_grams=30)
    for fn in ["normalized_records.csv", "normalization_audit.csv", "contraindication_audit.csv",
               "blocked_formulas.csv", "analysis_input.csv", "normalization_report.md"]:
        assert (out / fn).exists(), fn
    ana = pd.read_csv(out / "analysis_input.csv")
    assert set(ana["formula_id"]) == {"F002", "F005"}
    assert "附子" not in set(ana["herb"])
    assert nres["counts"]["n_blocked_formulas"] == 4
    rep = (out / "normalization_report.md").read_text("utf-8")
    assert "ROUTE_BLOCKED_CONTRAINDICATION" in rep and "不替代药师审方" in rep


def test_manual_override_and_custom_alias(tmp_path: Path):
    extra = tmp_path / "extra_alias.csv"
    extra.write_text("alias,canonical,kind,note\n夜猫子草,酸枣仁,alias,自建\n", encoding="utf-8-sig")
    ov = tmp_path / "overrides.csv"
    ov.write_text("raw_herb,canonical_herb,processing\n芍药,白芍,生\n", encoding="utf-8-sig")
    p = tmp_path / "x.csv"
    p.write_text("prescription_name,herb_name,dose,unit\n方1,夜猫子草,15,g\n方1,芍药,10,g\n", encoding="utf-8-sig")
    res = nz.normalize_file(p, tmp_path / "o", extra_alias_path=extra, overrides_path=ov)
    rec = res["records"]
    assert list(rec["canonical_herb"]) == ["酸枣仁", "白芍"]
    assert rec.iloc[0]["match_type"] == "alias"
    assert rec.iloc[1]["match_type"] == "manual_override" and rec.iloc[1]["processing"] == "生"


def test_rx_run_with_normalize_terms_excludes_blocked(tmp_path: Path):
    src = _write(tmp_path)
    out = tmp_path / "rx"
    res = run_rx(src, out, min_support=0.1, min_confidence=0.5, min_lift=1.0, top=20, min_count=1,
                 normalize_terms=True, liang_grams=30)
    c = res["counts"]
    assert c["n_formulas"] == 2 and c["n_blocked_formulas"] == 4
    assert (out / "normalization" / "normalization_report.md").exists()
    methods = (out / "methods_zh.md").read_text("utf-8")
    assert "术语规范化" in methods and "十八反" in methods and "不替代执业药师审方" in methods
    # CLI：rx normalize --json
    from lingshu.cli import main
    argv = sys.argv[:]
    try:
        sys.argv = ["lingshu", "--json", "rx", "normalize", "--input", str(src),
                    "--out", str(tmp_path / "cli_norm"), "--liang-grams", "30"]
        assert main() in (None, 0)
    finally:
        sys.argv = argv
    import json
    assert (tmp_path / "cli_norm" / "contraindication_audit.csv").exists()