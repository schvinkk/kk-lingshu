"""v0.19：真实处方导出数据的鲁棒读取与解析回归测试。

覆盖中文契约 Excel、GBK 宽表、表头前标题行、多工作表、重复表头/合计行、
HIS 列名、空首列表头、组成字符串、单列「处方」、炮制括号、非克单位、属性表回退等。
"""
from pathlib import Path

import pandas as pd
import pytest

from lingshu.rx import core, io
from lingshu.rx.normalize import normalize_records, read_prescription_input


def _write_csv(df: pd.DataFrame, path: Path, encoding: str = "utf-8-sig") -> Path:
    df.to_csv(path, index=False, encoding=encoding)
    return path


def test_split_composition_brackets_units_and_spacing():
    assert io.split_composition("黄芪30g、当归10g（后下）") == [("黄芪", "30g"), ("当归", "10g")]
    assert io.split_composition("甘草(炙)6g") == [("炙甘草", "6g")]
    assert io.split_composition("黄芪30g当归10g") == [("黄芪", "30g"), ("当归", "10g")]
    assert io.split_composition("生姜3片") == [("生姜", "3片")]
    assert io.split_composition("黄芪15-30g") == [("黄芪", "15-30g")]
    assert core.parse_herb_cell("甘草(炙)6g") == ("炙甘草", 6.0)
    assert core.parse_herb_cell("炙甘草（先煎）6g") == ("炙甘草", 6.0)
    assert core.parse_herb_cell("黄 芪 30g") == ("黄芪", 30.0)
    # legacy parse_herb_cell 保留数值解析；load_formulas 中片/枚等不当作克（见下方测试）


def test_single_composition_column_csv(tmp_path):
    p = _write_csv(pd.DataFrame({
        "处方": ["黄芪30g、当归10g", "柴胡10g，白芍12g", "黄芪20g、当归6g、甘草3g"],
    }), tmp_path / "single.csv")
    cm = io.classify_table(io.read_table_auto(p))
    assert cm.get("composition") == "处方" and "herb" not in cm
    df = core.load_formulas(p)
    assert df["formula_id"].nunique() == 3
    assert set(df["herb"]) == {"黄芪", "当归", "柴胡", "白芍", "甘草"}
    assert float(df.loc[df["herb"] == "黄芪", "dose"].max()) == 30.0
    raw = read_prescription_input(p)
    assert raw["formula_id"].nunique() == 3 and len(raw) == 7


def test_gbk_wide_table_with_chinese_name_header(tmp_path):
    df = pd.DataFrame({
        "处方名称": ["方一", "方二", "方三"],
        "黄芪": [30, 20, 15],
        "当归": [10, 12, 9],
        "甘草": [6, 5, 3],
    })
    p = _write_csv(df, tmp_path / "wide_gbk.csv", encoding="gbk")
    out = core.load_formulas(p)
    assert out["formula_id"].nunique() == 3
    assert set(out["herb"]) == {"黄芪", "当归", "甘草"}
    assert float(out[(out["formula_id"] == "F001") & (out["herb"] == "黄芪")]["dose"].iloc[0]) == 30.0
    raw = read_prescription_input(p)
    recs = normalize_records(raw)["records"]
    assert len(recs) == 9 and set(recs["canonical_herb"]) == {"黄芪", "当归", "甘草"}


def test_messy_csv_repeated_header_and_total_rows(tmp_path):
    p = tmp_path / "messy.csv"
    p.write_text(
        "处方编号,处方名称,药名,剂量,单位,炮制\n"
        "P1,方一,黄芪,30,g,\n"
        "处方编号,处方名称,药名,剂量,单位,炮制\n"
        "P1,方一,当归,10,g,\n"
        "合计,,,,,\n"
        "P2,方二,甘草,6,g,炙\n"
        "注：示例数据仅供参考,,,,,\n",
        encoding="utf-8-sig",
    )
    out = core.load_formulas(p)
    assert out["formula_id"].nunique() == 2
    assert len(out) == 3
    assert set(out["herb"]) == {"黄芪", "当归", "炙甘草"}
    check = core.check_formulas(p)
    assert check["suspicious_herbs"] == []


def test_excel_title_rows_and_multisheet(tmp_path):
    from openpyxl import Workbook

    p = tmp_path / "multisheet.xlsx"
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "说明"
    ws0.append(["本文件为示例导出"])
    ws1 = wb.create_sheet("处方数据")
    ws1.append(["某院门诊中药处方统计表"])
    ws1.append([])
    ws1.append(["处方编号", "方名", "组成"])
    ws1.append(["P1", "方一", "黄芪30g、当归10g"])
    ws1.append(["P2", "方二", "柴胡10g、白芍12g、甘草6g"])
    wb.save(p)

    out = core.load_formulas(p)
    assert out["formula_id"].nunique() == 2
    assert set(out["herb"]) == {"黄芪", "当归", "柴胡", "白芍", "甘草"}
    assert "某院门诊中药处方统计表" not in set(out["herb"])
    raw = read_prescription_input(p)
    assert list(dict.fromkeys(raw["formula_name"])) == ["方一", "方二"]
    assert len(raw) == 5
    assert "说明" not in set(raw["formula_name"])


def test_processing_column_does_not_pollute_herb_name(tmp_path):
    p = _write_csv(pd.DataFrame({
        "处方编号": ["P1", "P1", "P2"],
        "处方名称": ["方一", "方一", "方二"],
        "药名": ["砂仁", "甘草", "白术"],
        "剂量": [6, 6, 10],
        "单位": ["g", "g", "g"],
        "炮制": ["后下", "炙", "炒"],
        "备注": ["", "", ""],
    }), tmp_path / "proc.csv")
    raw = read_prescription_input(p)
    recs = normalize_records(raw)["records"]
    herbs = set(recs["cleaned_herb"])
    assert "后下砂仁" not in herbs and "砂仁" in herbs
    assert "炙甘草" in herbs and "炒白术" in herbs
    # 煎服注记不写进药名，而是落到 notes/decoction_note 字段
    row = recs[recs["cleaned_herb"] == "砂仁"].iloc[0]
    assert "后下" not in row["cleaned_herb"]
    assert "后下" in (str(row.get("notes", "")) + str(row.get("decoction_note", "")))
    # 无剂量列时，片/枚等非克单位不当作克
    p2 = _write_csv(pd.DataFrame({
        "方名": ["方一"], "药名": ["黄芪"], "剂量": [30], "单位": ["g"],
    }), tmp_path / "dose_unit.csv")
    out = core.load_formulas(p2)
    assert float(out["dose"].iloc[0]) == 30.0


def test_paren_processing_and_non_gram_unit_in_load_formulas(tmp_path):
    p = _write_csv(pd.DataFrame({
        "处方编号": ["P1", "P1", "P1"],
        "处方名称": ["方一", "方一", "方一"],
        "药名": ["甘草(炙)", "生姜", "黄芪 30g"],
        "剂量": ["6g", "3片", ""],
        "单位": ["", "", ""],
    }), tmp_path / "paren.csv")
    out = core.load_formulas(p)
    assert set(out["herb"]) == {"炙甘草", "生姜", "黄芪"}
    assert out.loc[out["herb"] == "生姜", "dose"].isna().all()
    assert float(out.loc[out["herb"] == "黄芪", "dose"].iloc[0]) == 30.0


def test_his_style_columns(tmp_path):
    p = _write_csv(pd.DataFrame({
        "处方号": ["H001", "H001", "H002"],
        "患者姓名": ["张三", "张三", "李四"],
        "药品名称": ["黄芪", "当归", "甘草"],
        "单次剂量": [30, 10, 6],
        "单位": ["g", "g", "g"],
    }), tmp_path / "his.csv")
    out = core.load_formulas(p)
    assert out["formula_id"].nunique() == 2
    assert set(out["herb"]) == {"黄芪", "当归", "甘草"}
    assert "张三" not in set(out["herb"]) and "李四" not in set(out["herb"])


def test_attribute_fallback_for_processed_names(tmp_path):
    p = _write_csv(pd.DataFrame({
        "处方编号": ["P1", "P1", "P1", "P1", "P2", "P2"],
        "处方名称": ["方一", "方一", "方一", "方一", "方二", "方二"],
        "药名": ["炙甘草", "炒白术", "炙黄芪", "法半夏", "炙甘草", "黄芪"],
        "剂量": [6, 10, 30, 9, 6, 15],
        "单位": ["g", "g", "g", "g", "g", "g"],
    }), tmp_path / "attr.csv")
    check = core.check_formulas(p)
    # 炮制品应通过别名/规范名回退匹配到属性表，不应报“未收录”
    assert check["missing_in_attr_table"] == []
    assert check["n_attr_matched"] == 5
    df = core.load_formulas(p)
    props = core.load_herb_properties()
    stats = core.attribute_stats(df, props)
    assert not stats.empty and set(stats.attrs.get("matched_herbs", [])) == {"炙甘草", "炒白术", "炙黄芪", "法半夏", "黄芪"}
    combos = core.attribute_combos(df, props)
    assert not combos.empty


def test_blank_first_header_and_generic_herb_slots(tmp_path):
    p = _write_csv(pd.DataFrame({
        "": ["方一", "方二"],
        "黄芪": [30, 20],
        "当归": [10, 12],
        "甘草": [6, 5],
    }), tmp_path / "blank_header.csv")
    out = core.load_formulas(p)
    assert out["formula_id"].nunique() == 2
    assert set(out["herb"]) == {"黄芪", "当归", "甘草"}

    p2 = _write_csv(pd.DataFrame({
        "方名": ["方一", "方二"],
        "药1": ["黄芪30g", "柴胡10g"],
        "药2": ["当归10g", "白芍12g"],
    }), tmp_path / "slots.csv")
    out2 = core.load_formulas(p2)
    assert out2["formula_id"].nunique() == 2
    assert set(out2["herb"]) == {"黄芪", "当归", "柴胡", "白芍"}


def test_contract_chinese_xlsx_core_and_normalize_agree(tmp_path):
    p = tmp_path / "contract.xlsx"
    pd.DataFrame({
        "处方编号": ["P001", "P001", "P002", "P002"],
        "处方名称": ["方一", "方一", "方二", "方二"],
        "药名": ["黄芪", "甘草", "柴胡", "甘草"],
        "剂量": [30, 6, 10, 6],
        "单位": ["g", "g", "g", "g"],
        "炮制": ["", "炙", "", "炙"],
        "君臣佐使": ["君", "使", "君", "使"],
    }).to_excel(p, index=False)
    df = core.load_formulas(p)
    raw = read_prescription_input(p)
    recs = normalize_records(raw)["records"]
    assert df["formula_id"].nunique() == raw["formula_id"].nunique() == 2
    assert len(df) == len(raw) == 4
    assert set(df["herb"]) == {"黄芪", "炙甘草", "柴胡"}
    assert set(recs["cleaned_herb"]) == {"黄芪", "炙甘草", "柴胡"}
    assert not recs["needs_review"].any()


def test_ui_exposes_term_normalization_and_downloads(tmp_path):
    from lingshu import ui
    assert "rxNormTerms" in ui._PAGE and "rxLiang" in ui._PAGE
    assert "下载 Word 报告" in ui._PAGE and "下载 Excel 表格" in ui._PAGE
    assert "normalize_terms" in ui._PAGE and "liang_grams" in ui._PAGE
    f = tmp_path / "a.docx"
    f.write_bytes(b"x")
    got = ui._serve_file(f, tmp_path)
    assert got is not None and "wordprocessingml" in got[1]


def test_hospital_review_sheet_composition_column_and_suffix(tmp_path):
    """医院「点评工作表」：处方药品使用情况列 + 配方颗粒后缀 + 表尾统计脚注。"""
    p = tmp_path / "点评工作表.xlsx"
    rows = [
        ["点评工作表", None, None, None, None],
        ["制表机构：某市中医医院", None, None, None, None],
        ["序号", "处方号", "问题分析", "处方药品使用情况", "处方备注"],
        [1, "R001", "诊断与用药不相关、可能存在超适应症用药", "土茯苓配方颗粒15g、淫羊藿配方颗粒6g、甘草片10g、蜈蚣3条(炒，研磨分次服)", "每日1剂"],
        [2, "R002", "不相关", "黄芪15g、当归10g、甘草6g", "水煎400ml"],
        ["合计", None, None, None, None],
        ["1.统计范围", "抽样2份", None, None, None],
    ]
    pd.DataFrame(rows).to_excel(p, index=False, header=False)
    out = core.load_formulas(p)
    assert out["formula_id"].nunique() == 2
    assert len(out) == 7
    assert "土茯苓" in set(out["herb"]) and "淫羊藿" in set(out["herb"])
    assert "甘草片" in set(out["herb"]) and "甘草" in set(out["herb"])
    assert "蜈蚣" in set(out["herb"])
    assert not {"炒", "研磨分次服", "诊断", "不相关"} & set(out["herb"])
    assert out.loc[out["herb"] == "蜈蚣", "dose"].isna().all()
    check = core.check_formulas(p)
    assert check["n_formulas"] == 2 and check["n_records"] == 7
    assert check["missing_in_attr_table"] == [] or "蜈蚣" in check["missing_in_attr_table"]
