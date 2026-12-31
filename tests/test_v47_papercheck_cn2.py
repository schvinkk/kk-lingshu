"""v0.47.0：中文规则扩至 16 类（P 值方向说反、性别例数合计）。"""
from __future__ import annotations

from pathlib import Path

from lingshu.papercheck.checks import check_p_value_direction, check_sex_count_sum
from lingshu.papercheck.reader import PaperDoc

ROOT = Path(__file__).resolve().parents[1]


def _doc(t):
    return PaperDoc(path="x", text=t, paragraphs=[], tables=[])


def test_p_value_direction_flags_inversions():
    assert len(check_p_value_direction(_doc("两组比较差异无统计学意义（P<0.05）。"))) == 1
    assert len(check_p_value_direction(_doc("P>0.05，差异有统计学意义。"))) == 1
    assert check_p_value_direction(_doc("两组比较，差异有统计学意义（P<0.05）。")) == []
    assert check_p_value_direction(_doc("两组比较差异无统计学意义（P>0.05）。")) == []
    # 相邻句子里的相反表述不能被误连
    assert check_p_value_direction(_doc("A组P<0.05，与B组比较差异无统计学意义。")) == []


def test_sex_count_sum():
    r = check_sex_count_sum(_doc("共纳入120例患者，其中男68例，女50例。"))
    assert r and r[0]["level"] == "高" and "118" in r[0]["detail"]
    assert check_sex_count_sum(_doc("共纳入120例，男62例，女58例。")) == []
    assert check_sex_count_sum(_doc("共60例，女30例，男30例。")) == []
    # 不同组别各自男/女例数，不跨句误判
    assert check_sex_count_sum(_doc("治疗组60例，男30例，女30例；对照组60例，男32例，女28例。")) == []


def test_counts_and_docs_16():
    for f in ("lingshu/cli.py", "lingshu/ui.py", "lingshu/papercheck/report.py", "README.md", "docs/论文反向核查.md"):
        assert "16 类" in (ROOT / f).read_text(encoding="utf-8"), f
    doc = (ROOT / "docs" / "论文反向核查.md").read_text(encoding="utf-8")
    assert "P 值方向说反" in doc and "性别例数合计" in doc
