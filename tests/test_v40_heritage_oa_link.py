"""v0.40.0：OA 报告 HTML 补圆桌评审/对比段；heritage 体系名称标准化提示（与 9 体系联动）。"""
from __future__ import annotations

from pathlib import Path

from lingshu.heritage.core import audit, from_ethnic

ROOT = Path(__file__).resolve().parents[1]


def test_oa_html_has_roundtable_and_compare():
    from lingshu.oa.report import render_html
    res = {
        "meta": {"generated_at": "2026-01-01 00:00:00"},
        "summary": {"n_oa": 0, "n_refs": 1, "n_closed": 1, "n_not_matched": 0, "n_error": 0},
        "declaration": "仅本机处理 DOI/标题。",
        "results": [{"index": 1, "title": "T", "matched_title": "", "doi": "10.1/x", "doi_url": "https://doi.org/10.1/x",
                     "oa_status": "closed", "is_oa": False, "paper_url": "", "pdf_url": "", "oa_source": "",
                     "license": "", "year": "", "venue": "", "note": "未发现"}],
        "retrieval_guides": [{"channel": "NSTL", "url": "https://www.nstl.gov.cn", "how": "检索", "note": "n"}],
        "limitations": ["仅合法 OA"],
    }
    htm = render_html(res)
    assert "圆桌评审（分角色自审）" in htm and "与裸 AI 的对比" in htm and "正规获取途径（不绕过付费墙）" in htm


def test_heritage_system_normalization_hint():
    def rec(i, sysv):
        return {"id": str(i), "name": f"资源{i}", "category": "传统知识", "system": sysv, "source": "某公告",
                "authorization": "公开", "level": "省级", "inheritance": "活跃"}
    hits = [f for f in audit([rec(1, "古彝医")]) if f["rule"] == "体系名称标准化"]
    assert hits and hits[0]["level"] == "提示"
    for ok in ("藏医", "苗医", "壮医", "瑶医", "朝医", "哈萨克医", "中医", "中医药"):
        assert not [f for f in audit([rec(1, ok)]) if f["rule"] == "体系名称标准化"], ok


def test_from_ethnic_systems_recognized():
    src = Path("/home/user/Doubao/chats/38462647826809346/训练数据_20261231")
    eth = None
    for cand in [Path("/home/user/.doubao/agent_mode/workspace/smoke_v33/eth_demo.xlsx")]:
        if cand.exists():
            eth = cand
    if eth is None:
        return
    recs = from_ethnic(eth)["records"]
    assert recs
    assert not [f for f in audit(recs) if f["rule"] == "体系名称标准化"]
