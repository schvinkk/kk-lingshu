"""v0.52.0：剩余模块报告补齐 English Summary / 圆桌评审 / 与裸 AI 的对比（checkup/ethnic/oa/refs/papercheck/orig）。"""
from __future__ import annotations

from pathlib import Path

from lingshu import report_standards as rs
from lingshu.checkup import report as CK
from lingshu.ethnic_medicine import report as EM
from lingshu.oa import report as OA
from lingshu.orig import report as OR
from lingshu.papercheck import report as PC
from lingshu.refs import report as RF

ROOT = Path(__file__).resolve().parents[1]


def test_checkup_english_and_ai_compare(tmp_path):
    run = {"meta": {"manuscript": "m", "np": "", "paper": "", "version": "0.52.0", "generated_at": "2027-01-01"},
           "counts": {"PASS": 3, "WARN": 1, "FAIL": 0, "INFO": 0, "SKIP": 2},
           "items": [], "verdict": "可提交（有提醒）", "grade": "B", "numbers_audit": None, "papercheck": None}
    en = CK.english_summary(run)
    assert "PASS 3" in en and "WARN 1" in en and "does not guarantee acceptance" in en
    md = CK.render_md(run)
    assert "English Summary" in md and "与裸 AI 的对比" in md
    html = CK.render_html(run)
    assert "English Summary" in html and "与裸 AI 的对比" in html
    p = tmp_path / "c.docx"
    CK.write_docx(run, p)
    from docx import Document
    txt = "\n".join(x.text for x in Document(str(p)).paragraphs)
    assert "English Summary" in txt and "与裸 AI 的对比" in txt


def test_ethnic_oa_refs_papercheck_english_summaries():
    run_em = {
        "meta": {"system": "dai", "system_cn": "傣医", "version": "0.52.0"},
        "subgraph": {"subgraph_version": "v1", "n_nodes": 5, "n_edges": 4},
        "contract": {"n_blocks": 0, "n_warnings": 2},
        "cross_mapping": {"unmapped_terms": ["a", "b"]},
    }
    s = EM._english_summary(run_em)
    assert "傣医" in s and "5 nodes" in s and "2 unmapped terms" in s and "never merged" in s

    res_oa = {"summary": {"n_refs": 10, "n_oa": 4, "n_closed": 5, "n_not_matched": 1, "n_error": 0}}
    so = OA.english_summary(res_oa)
    assert "4 open access" in so and "does not bypass paywalls" in so
    assert "English Summary" in (ROOT / "lingshu" / "oa" / "report.py").read_text(encoding="utf-8")

    run_rf = {"meta": {"offline": False},
              "summary": {"n_refs": 8, "needs_attention": 2, "n_structural_issues": 1,
                          "counts": {"verified": 5, "probable": 1, "mismatch": 1, "doi_not_found": 0,
                                     "not_found": 1, "missing_title": 0, "network_error": 0, "not_checked_offline": 0}}}
    sr = RF.english_summary(run_rf)
    assert "verifies 8 references" in sr and "not prove non-existence" in sr
    src_rf = (ROOT / "lingshu" / "refs" / "report.py").read_text(encoding="utf-8")
    assert "8. English Summary" in src_rf

    res_pc = {"paper_name": "测试稿.docx", "chars": 5000, "n_tables": 3, "source": "docx", "score": 88,
              "grade": "A", "verdict": "未检出硬性矛盾", "counts": {"高": 0, "中": 1, "低": 2},
              "findings": [{"level": "中", "rule": "r", "title": "t", "detail": "d"}],
              "generated_at": "2027-01-01", "paper_path": "x.docx"}
    sp = PC.english_summary(res_pc)
    assert "88/100" in sp and "does not" in sp and "conclude data fabrication" in sp
    md = PC.render_md(res_pc)
    assert "English Summary" in md and "圆桌评审" in md
    assert "17 类中文 + 9 类英文" in md


def test_orig_english_and_sections():
    style = {"score": 42, "band": "中低", "confidence": "中", "features": [1], "risky_paragraphs": []}
    sim = {"has_corpus": False}
    dup = {"n_duplicate_sentences": 0}
    en = OR._english_summary("测试.docx", "正文内容" * 20, style, sim, dup, None, None)
    assert "42/100" in en and "NOT an official AIGC-detector percentage" in en
    assert "No comparison corpus was provided" in en
    src = (ROOT / "lingshu" / "orig" / "report.py").read_text(encoding="utf-8")
    for kw in ("九、English Summary", "十、圆桌评审（分角色自审）", "十一、与裸 AI 的对比"):
        assert kw in src


def test_standards_cover_new_domains():
    for d in ("checkup", "orig"):
        assert len(rs.roundtable_rows(d)) >= 4 and len(rs.ai_compare_rows(d)) >= 4
    doc = (ROOT / "docs" / "报告规范三件套.md").read_text(encoding="utf-8")
    assert "总检" in doc and "原创性" in doc
