"""v0.48.0：heritage DOCX 报告与 MD/HTML 信息对齐（English Summary、圆桌、与裸 AI 的对比、法规附录）。"""
from __future__ import annotations

from pathlib import Path


def test_docx_contains_all_sections(tmp_path):
    from lingshu.heritage import write_template, run_heritage
    from docx import Document
    t = write_template(tmp_path / "tpl")
    res = run_heritage(t["xlsx"], out_dir=tmp_path / "out")
    d = Document(res["files"]["docx"])
    txt = "\n".join(p.text for p in d.paragraphs)
    for key in ("English Summary", "Grade", "Top gaps", "Boundary", "圆桌评审", "与裸 AI 的对比",
                "国际公约与国内法规参考", "名古屋议定书", "不构成法律意见", "保护非物质文化遗产公约"):
        assert key in txt, key
    # 英文摘要字段齐全
    e = __import__("lingshu.heritage.report", fromlist=["english_summary"]).english_summary(res)
    assert f"Grade {e['grade']}" in txt and f"Entries: {e['entries']}" in txt
