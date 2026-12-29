"""v0.5 处方真实数据兼容性测试：杂乱导出表解析、剂量、炮制名归一、数据体检。"""

from __future__ import annotations

import pandas as pd

from lingshu.rx import core as rxc


def test_parse_herb_cell_variants():
    assert rxc.parse_herb_cell("黄芪30g") == ("黄芪", 30.0)
    assert rxc.parse_herb_cell("黄芪 30 g") == ("黄芪", 30.0)
    assert rxc.parse_herb_cell("黄芪(30g)") == ("黄芪", 30.0)
    assert rxc.parse_herb_cell("炙甘草（先煎）6g") == ("炙甘草", 6.0)
    assert rxc.parse_herb_cell("煅牡蛎(先煎)30g") == ("煅牡蛎", 30.0)
    assert rxc.parse_herb_cell("大枣3枚") == ("大枣", 3.0)
    assert rxc.parse_herb_cell("黄芪（后下）") == ("黄芪", None)
    assert rxc.parse_herb_cell("30g") == ("", None)
    assert rxc.parse_herb_cell("") == ("", None)


def test_wide_table_with_dose_gbk(tmp_path):
    wide = pd.DataFrame({
        "方名": ["补中益气汤", "归脾汤"],
        "黄芪": ["30", "20g"],
        "炒白术": ["10g", "10"],
        "大枣": ["3枚", ""],
        "当归": ["10", "10"],
    })
    p = tmp_path / "wide.csv"
    wide.to_csv(p, index=False, encoding="gbk")
    df = rxc.load_formulas(p)
    assert df["formula_name"].nunique() == 2
    sub = df[df["formula_name"] == "补中益气汤"].set_index("herb")
    assert set(sub.index) == {"黄芪", "炒白术", "大枣", "当归"}
    assert sub.loc["黄芪", "dose"] == 30.0 and sub.loc["大枣", "dose"] == 3.0
    # 没有剂量数据的组织单位会被解析（3枚 → 3.0），不影响药名
    assert sub.loc["炒白术", "dose"] == 10.0


def test_long_table_dose_and_normalize(tmp_path):
    rows = []
    for h in ["黄芪30g", "炒白术 10 g", "炙甘草（先煎）6g", "煅牡蛎(先煎)30g"]:
        rows.append({"formula_id": "P1", "formula_name": "方1", "herb": h})
    p = tmp_path / "long.csv"
    pd.DataFrame(rows).to_csv(p, index=False, encoding="utf-8-sig")
    raw = rxc.load_formulas(p)
    assert set(raw["herb"]) == {"黄芪", "炒白术", "炙甘草", "煅牡蛎"}
    assert raw.set_index("herb").loc["炙甘草", "dose"] == 6.0
    norm = rxc.load_formulas(p, normalize=True)
    assert set(norm["herb"]) == {"黄芪", "白术", "甘草", "牡蛎"}


def test_dose_stats_and_check(tmp_path):
    rows = []
    for fid, items in {"P1": ["黄芪30g", "当归10g"], "P2": ["黄芪20g", "当归10g"]}.items():
        for h in items:
            rows.append({"formula_id": fid, "formula_name": fid, "herb": h})
    p = tmp_path / "f.csv"
    pd.DataFrame(rows).to_csv(p, index=False, encoding="utf-8")
    df = rxc.load_formulas(p)
    ds = rxc.herb_dose_stats(df).set_index("herb")
    assert ds.loc["黄芪", "mean"] == 25.0 and ds.loc["黄芪", "max"] == 30.0
    chk = rxc.check_formulas(p)
    assert chk["n_formulas"] == 2 and chk["n_herbs"] == 2
    assert chk["has_dose"] is True and chk["n_dose_records"] == 4
    # 黄芪、当归都在内置属性表中
    assert chk["n_attr_matched"] == 2


def test_no_dose_column_kept_compatible(tmp_path):
    df = pd.DataFrame({"formula_id": ["F1", "F1"], "formula_name": ["方", "方"], "herb": ["黄芪", "当归"]})
    p = tmp_path / "plain.csv"
    df.to_csv(p, index=False, encoding="utf-8")
    out = rxc.load_formulas(p)
    assert "dose" not in out.columns
    assert rxc.herb_dose_stats(out).empty