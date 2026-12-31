"""v0.43.0：民族医药体系扩至 15 个（回医/黎医）。"""
from __future__ import annotations

from pathlib import Path

from lingshu.ethnic_medicine.vocab import SYSTEMS, normalize_framework
from lingshu.heritage.core import _system_recognized, audit

ROOT = Path(__file__).resolve().parents[1]


def test_hui_li_in_vocab():
    for k in ("hui", "li"):
        s = SYSTEMS[k]
        assert s["en"] and s["source"] and s["frameworks"] and "待核实" in s["source"]
    assert len([k for k in SYSTEMS if k != "other"]) == 15


def test_hui_li_aliases():
    assert normalize_framework("hui", "真一|四元|四液") == ["zhen_yi", "seven_elements", "four_humors"]
    assert normalize_framework("li", "风,毒,火,瘀,痧,麦滋囵,骨伤") == ["wind", "toxin", "fire", "stasis", "sha", "maizilun", "bone_setting"]
    # TCM 寒热虚实不能借别名混入回医/黎医受控字段
    assert normalize_framework("hui", "寒") == ["寒"]


def test_heritage_and_ui_and_docs():
    assert _system_recognized("回医") and _system_recognized("黎医")
    hits = [f for f in audit([{"id": "1", "name": "X", "category": "传统知识", "system": "傈僳医", "source": "s",
                               "authorization": "公开", "level": "省级", "inheritance": "活跃"}]) if f["rule"] == "体系名称标准化"]
    assert hits and "回医" in hits[0]["detail"] and "黎医" in hits[0]["detail"]
    ui = (ROOT / "lingshu" / "ui.py").read_text(encoding="utf-8")
    assert 'value="hui"' in ui and 'value="li"' in ui
    doc = (ROOT / "docs" / "民族医药术语标准登记.md").read_text(encoding="utf-8")
    assert "| hui |" in doc and "| li |" in doc
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "回医" in readme and "黎医" in readme
