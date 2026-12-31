"""v0.45.0：heritage 报告附录——国际公约与国内法规参考（信息提示，非法律意见）。"""
from __future__ import annotations

from pathlib import Path

from lingshu.heritage.report import LEGAL_REFS


def test_legal_refs_grounded_fields():
    names = " ".join(g["name"] for g in LEGAL_REFS)
    for key in ("保护非物质文化遗产公约", "生物多样性公约", "名古屋议定书", "中医药法", "非物质文化遗产法"):
        assert key in names, key
    assert any("2016 年 9 月 6 日" in g["name"] for g in LEGAL_REFS)
    assert any("中医针灸（2010）" in g["note"] and "藏医药浴法（2018）" in g["note"] for g in LEGAL_REFS)


def test_report_contains_legal_appendix(tmp_path):
    from lingshu.heritage import write_template, run_heritage
    t = write_template(tmp_path / "tpl")
    res = run_heritage(t["xlsx"], out_dir=tmp_path / "out")
    md = Path(res["files"]["md"]).read_text("utf-8")
    htm = Path(res["files"]["html"]).read_text("utf-8")
    for s in (md, htm):
        assert "国际公约与国内法规参考" in s and "名古屋议定书" in s and "不构成法律意见" in s
    # 附录顺序在 English Summary 之后
    assert md.index("English Summary") < md.index("七、国际公约与国内法规参考")
