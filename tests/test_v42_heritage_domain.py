"""v0.42.0：heritage 取值规范提示 + 保护级别与名录编号联动。"""
from __future__ import annotations

from lingshu.heritage.core import audit


def _rec(**kw):
    r = {"id": "1", "name": "资源A", "category": "传统知识", "system": "藏医", "region": "云南",
         "source": "某政府公告 2024-01", "authorization": "公开", "level": "国家级", "inheritance": "活跃",
         "registry_no": "第五批国家级非遗 Ⅸ-16", "measures": "建档"}
    r.update(kw)
    return r


def _rules(recs):
    return [(f["rule"], f["level"], f["title"]) for f in audit(recs)]


def test_clean_record_has_no_findings():
    assert _rules([_rec()]) == []


def test_listed_level_without_registry_no_hint():
    r = _rules([_rec(registry_no="")])
    assert ("名录编号", "提示", "已填保护级别但未填名录批次或编号") in r


def test_unlisted_with_registry_no_hint():
    r = _rules([_rec(level="未列入", registry_no="Ⅸ-16")])
    assert any(x[0] == "名录编号" and "未列入" in x[2] for x in r)


def test_invalid_domain_values_hint_only():
    r = _rules([_rec(level="国级", authorization="允许", inheritance="不错")])
    titles = [x[2] for x in r if x[0] == "取值规范"]
    assert len(titles) == 3 and all(x[1] == "提示" for x in r if x[0] == "取值规范")


def test_unlisted_empty_registry_is_clean():
    assert _rules([_rec(level="未列入", registry_no="")]) == []
