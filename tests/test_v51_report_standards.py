"""v0.51.0：全模块报告规范三件套（English Summary / 圆桌评审 / 与裸 AI 的对比）。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from lingshu import report as rp
from lingshu import report_standards as rs
from lingshu.flora import report as FR
from lingshu.tcm_clinic.report import _english_summary

ROOT = Path(__file__).resolve().parents[1]


def test_standards_tables_cover_all_domains():
    for d in ("np", "rx", "flora", "tcm_clinic"):
        assert len(rs.roundtable_rows(d)) >= 4
        assert len(rs.ai_compare_rows(d)) >= 3
    assert "| 角色 |" in rs.md_table(rs.roundtable_rows("rx"), ("角色", "看了什么", "仍需人工判断"))
    assert "<table>" in rs.html_table(rs.ai_compare_rows("np"), ("方面", "风险", "做法"))


def test_html_simple_and_docx_include_standard_sections(tmp_path):
    p = rp.html_simple(
        title="处方分析测试", subtitle="sub",
        kpis=[("方剂", 3)], figures={}, captions={},
        tables={"herb_frequency": pd.DataFrame({"herb": ["黄芪"], "count": [2]})},
        methods_md="## 方法\n测试",
        out_dir=tmp_path,
        english_md="This report summarizes 3 prescriptions.",
        roundtable=rs.roundtable_rows("rx"),
        ai_compare=rs.ai_compare_rows("rx"),
    )
    html = p.read_text("utf-8")
    for kw in ("English Summary", "This report summarizes 3 prescriptions.", "圆桌评审（分角色自审）", "与裸 AI 的对比", "只用裸 AI 的常见风险"):
        assert kw in html, kw
    from docx import Document
    doc = Document(str(tmp_path / "处方分析报告.docx"))
    text = "\n".join(x.text for x in doc.paragraphs)
    assert "English Summary" in text and "圆桌评审" in text and "与裸 AI 的对比" in text


def test_np_html_report_includes_standard_sections_and_full_disease(tmp_path):
    ctx = {
        "title": "测试网络药理学", "pack_name": "demo", "herbs": ["黄芪", "丹参"],
        "disease": "MAFLD",
        "disease_resolution": {"name_cn": "代谢相关脂肪性肝病", "query": "MAFLD"},
        "counts": {"n_compounds": 12, "n_target_genes": 80, "n_disease_targets": 1000,
                   "n_shared": 30, "n_ppi_nodes": 28, "n_ppi_edges": 95, "n_modules": 2,
                   "n_go_sig": 40, "n_kegg_sig": 15},
    }
    p = rp.html_report(ctx, tmp_path, figures={}, tables={}, methods_md="## 方法\n测试")
    html = p.read_text("utf-8")
    assert "English Summary" in html and "圆桌评审（分角色自审）" in html and "与裸 AI 的对比" in html
    assert "代谢相关脂肪性肝病（metabolic dysfunction-associated fatty liver disease，MAFLD）" in html
    assert "A total of 12 active compounds" in html
    # 未运行对接时不出现结合能
    assert "kcal/mol" not in html
    from docx import Document
    doc = Document(str(tmp_path / "网络药理学报告.docx"))
    text = "\n".join(x.text for x in doc.paragraphs)
    assert "English Summary" in text and "A total of 12 active compounds" in text


def test_flora_html_includes_standard_sections(tmp_path):
    st = SimpleNamespace(cn="物种组成", key="composition", focus="物种构成", ai_boundary=["仅统计"], acceptance=["门禁"], imrad_hint="IMRAD 提示")
    contract = SimpleNamespace(issues=[], normalization={})
    run = SimpleNamespace(study_type=st, ok=True, contract=contract, tables={}, skipped=[],
                          limitations=["样本量小"], blocks={},
                          provenance={"study_type": "composition", "alpha": 0.05, "seed": 42})
    df = pd.DataFrame({"species_name": ["三七", "重楼", "三七"]})
    out = FR.write_html(run, df, tmp_path, title="flora 测试", inputs={"in": "abc"}, figures=[], command="pytest")
    html = out.read_text("utf-8")
    assert "八、English Summary" in html and "九、圆桌评审（分角色自审）" in html and "十、与裸 AI 的对比" in html
    assert "3 records covering 2 species" in html


def test_tcm_clinic_english_summary_and_reports():
    run = {
        "contract": {"n_input": 10, "n_usable": 8, "blocks": ["x"], "issues": []},
        "constitution_assoc": {"contingency_table": None, "error_code": "UNDERPOWERED"},
        "syndrome_audit": [{"match_level": "full_match"}, {"match_level": "partial_match"},
                           {"match_level": "insufficient_evidence"}],
        "formula_match": [{"blocked": False, "match_score": 0.8}, {"blocked": False, "match_score": 0.6}],
        "outcome_audit": {"n_measures": 2},
        "meta": {},
    }
    en = _english_summary(run)
    assert "10 cases" in en and "8 entered analysis" in en and "0.70" in en and "not_assessable" in en
    src = (ROOT / "lingshu" / "tcm_clinic" / "report.py").read_text(encoding="utf-8")
    for kw in ("十、English Summary", "十一、圆桌评审（分角色自审）", "十二、与裸 AI 的对比"):
        assert kw in src
    doc = (ROOT / "docs" / "报告规范三件套.md").read_text(encoding="utf-8")
    assert "English Summary" in doc and "圆桌评审" in doc and "裸 AI" in doc
