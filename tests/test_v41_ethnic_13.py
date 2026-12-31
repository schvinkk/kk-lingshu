"""v0.41.0：民族医药体系扩至 13 个（彝医/土家医/侗医/畲医），UI 下拉、vocab 归一与 heritage 识别联动。"""
from __future__ import annotations

from pathlib import Path

from lingshu.ethnic_medicine.vocab import SYSTEMS, normalize_framework
from lingshu.heritage.core import _system_recognized, audit

ROOT = Path(__file__).resolve().parents[1]
NEW = ("yi", "tujia", "dong", "she")


def test_new_systems_have_en_source_frameworks():
    for k in NEW:
        s = SYSTEMS[k]
        assert s["en"] and s["source"] and s["frameworks"] and s["aliases"]
        assert "待核实" in s["source"]
    assert len([k for k in SYSTEMS if k != "other"]) == 13


def test_new_systems_normalize_aliases():
    assert normalize_framework("yi", "清气") == ["two_qi"]
    assert set(normalize_framework("tujia", "上元|气血精")) == {"three_yuan", "qi_xue_jing"}
    assert normalize_framework("dong", "六性,六味") == ["six_natures", "six_flavors"]
    assert normalize_framework("she", "六神/疳积/痧症") == ["six_shen", "ganji", "sha"]


def test_heritage_recognizes_new_system_names():
    for cn in ("彝医", "土家医", "侗医", "畲医"):
        assert _system_recognized(cn), cn
    hits = [f for f in audit([{"id": "1", "name": "X", "category": "传统知识", "system": "哈尼医", "source": "s",
                               "authorization": "公开", "level": "省级", "inheritance": "活跃"}]) if f["rule"] == "体系名称标准化"]
    assert hits and "彝医" in hits[0]["detail"] and "畲医" in hits[0]["detail"]


def test_ui_dropdown_and_docs_synced():
    ui = (ROOT / "lingshu" / "ui.py").read_text(encoding="utf-8")
    for k in NEW:
        assert f'value="{k}"' in ui
    doc = (ROOT / "docs" / "民族医药术语标准登记.md").read_text(encoding="utf-8")
    for k in NEW:
        assert f"| {k} |" in doc
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "彝医" in readme and "畲医" in readme
