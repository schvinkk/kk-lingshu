"""v0.35.0：纯 DOI 清单解析修复 + OA 缓存/并发/Semantic Scholar 兜底。"""
from __future__ import annotations

import time
from pathlib import Path

from lingshu.oa import lookup as L
from lingshu.refs.parse import parse_references


def test_bare_doi_list_is_not_misread_as_numbered_refs(tmp_path):
    f = tmp_path / "dois.txt"
    f.write_text("10.1038/nature12373\nhttps://doi.org/10.1016/j.phymed.2017.08.012\nDOI: 10.1000/xyz123\n", encoding="utf-8")
    refs = parse_references(f)["refs"]
    assert [r["doi"] for r in refs] == ["10.1038/nature12373", "10.1016/j.phymed.2017.08.012", "10.1000/xyz123"]
    assert all(r["index"] == i for i, r in enumerate(refs, 1))
    assert all(r["title"] == "" for r in refs)


def test_numbered_refs_still_work(tmp_path):
    f = tmp_path / "refs.txt"
    f.write_text("1. 张三. 某研究[J]. 中国中药杂志, 2020, 45(1): 1-5. doi:10.1000/abc\n10. 李四. 第十条文献[J]. 中草药, 2021.\n",
                 encoding="utf-8")
    refs = parse_references(f)["refs"]
    assert len(refs) == 2
    assert refs[0]["doi"] == "10.1000/abc" and "某研究" in refs[0]["title"]
    assert refs[1]["title"].startswith("第十条文献")


def test_oa_cache_prevents_second_network_call(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "_cache_file", lambda: tmp_path / "oa_cache.json")
    monkeypatch.setattr(L, "_cache_enabled", lambda: True)
    calls = []

    def fake(url, timeout=20):
        calls.append(url)
        if "openalex" in url:
            return {"id": "https://openalex.org/W1", "display_name": "Cached Paper", "doi": "https://doi.org/10.1000/c1",
                    "publication_year": 2024, "open_access": {"is_oa": True, "oa_status": "gold"},
                    "best_oa_location": {"pdf_url": "https://example.org/c1.pdf"}, "locations": []}
        return {}

    monkeypatch.setattr(L, "_get_json", fake)
    a = L.locate_ref({"index": "1", "title": "", "doi": "10.1000/c1"})
    n1 = len(calls)
    b = L.locate_ref({"index": "2", "title": "", "doi": "10.1000/c1"})
    assert a["is_oa"] is True and b["is_oa"] is True
    assert len(calls) == n1, "第二次应命中本地缓存，不再发请求"
    assert "缓存" in b["note"] and b["index"] == "2"


def test_semantic_scholar_fallback(monkeypatch):
    monkeypatch.setattr(L, "_cache_enabled", lambda: False)

    def fake(url, timeout=20):
        if "semanticscholar" in url:
            return {"title": "S2 Paper", "year": 2022, "venue": "J S2", "isOpenAccess": True,
                    "openAccessPdf": {"url": "https://s2.example/paper.pdf"},
                    "externalIds": {"DOI": "10.1000/s2"}}
        return {}

    monkeypatch.setattr(L, "_get_json", fake)
    out = L.locate_ref({"index": "1", "title": "S2 Paper", "doi": "10.1000/s2"})
    assert out["is_oa"] is True and out["pdf_url"] == "https://s2.example/paper.pdf"
    assert "Semantic Scholar" in out["oa_source"]


def test_locate_all_parallel_preserves_order_and_is_faster(monkeypatch):
    def slow(ref, mailto=""):
        time.sleep(0.15)
        return {"index": ref["index"], "oa_status": "closed", "is_oa": False}

    monkeypatch.setattr(L, "locate_ref", slow)
    refs = [{"index": str(i), "title": f"t{i}", "doi": f"10.1/{i}"} for i in range(6)]
    t0 = time.time()
    out = L.locate_all(refs, workers=4)
    dt = time.time() - t0
    assert [o["index"] for o in out] == ["0", "1", "2", "3", "4", "5"]
    assert dt < 0.6, f"并发未生效：{dt:.2f}s"


def test_cli_has_workers_flag():
    from lingshu.cli import build_parser
    args = build_parser().parse_args(["oa", "--doi", "10.1000/x", "--workers", "2"])
    assert args.workers == 2
