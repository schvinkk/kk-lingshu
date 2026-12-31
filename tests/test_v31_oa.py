"""v0.31.0 · 开放获取（OA）全文定位测试。"""
from __future__ import annotations

from pathlib import Path

from lingshu.oa import locate_ref, run_oa
from lingshu.oa import lookup as L


def _fake_openalex_oa(url, timeout=20):
    return {"id": "https://openalex.org/W1", "display_name": "Open TCM Paper", "doi": "https://doi.org/10.1000/oa1",
            "publication_year": 2023, "primary_location": {"source": {"display_name": "Journal A"}},
            "open_access": {"is_oa": True, "oa_status": "gold", "oa_url": "https://example.org/oa1.pdf"},
            "best_oa_location": {"pdf_url": "https://example.org/oa1.pdf", "landing_page_url": "https://example.org/oa1",
                                 "license": "cc-by", "source": {"display_name": "Journal A"}},
            "locations": []}


def test_v31_openalex_gold_oa():
    orig = L._get_json
    L._get_json = _fake_openalex_oa
    try:
        out = locate_ref({"index": "1", "title": "Open TCM Paper", "doi": "10.1000/oa1"})
    finally:
        L._get_json = orig
    assert out["is_oa"] is True and out["oa_status"] == "gold"
    assert out["paper_url"] == "https://example.org/oa1.pdf"
    assert out["license"] == "cc-by" and out["oa_source"] == "OpenAlex"


def test_v31_closed_then_europepmc_fallback():
    calls = []

    def fake(url, timeout=20):
        calls.append(url)
        if "openalex" in url:
            return {"id": "https://openalex.org/W2", "display_name": "Closed Paper", "doi": "https://doi.org/10.1000/closed",
                    "publication_year": 2020, "open_access": {"is_oa": False, "oa_status": "closed"}, "locations": []}
        return {"resultList": {"result": [{"title": "Closed Paper", "doi": "10.1000/closed", "pmcid": "PMC12345",
                                           "isOpenAccess": "Y", "pubYear": "2020", "journalTitle": "J B",
                                           "fullTextUrlList": {"fullTextUrl": [
                                               {"availability": "Free", "availabilityCode": "F", "documentStyle": "pdf",
                                                "url": "https://europepmc.org/articles/PMC12345?pdf=render"}]}}]}}

    orig = L._get_json
    L._get_json = fake
    try:
        out = locate_ref({"index": "2", "title": "Closed Paper", "doi": "10.1000/closed"})
    finally:
        L._get_json = orig
    assert any("europepmc" in u for u in calls)
    assert out["is_oa"] is True and out["oa_status"] == "green"
    assert out["pdf_url"].startswith("https://europepmc.org/articles/PMC12345")
    assert "Europe PMC" in out["oa_source"]


def test_v31_not_matched_and_error():
    orig = L._get_json
    L._get_json = lambda url, timeout=20: {}
    try:
        out = locate_ref({"index": "3", "title": "No such paper", "doi": ""})
    finally:
        L._get_json = orig
    assert out["oa_status"] == "not_matched" and out["is_oa"] is False

    def boom(url, timeout=20):
        raise RuntimeError("HTTP 503")

    L._get_json = boom
    try:
        out2 = locate_ref({"index": "4", "title": "Any", "doi": "10.1000/x"})
    finally:
        L._get_json = orig
    assert out2["oa_status"] == "error"


def test_v31_run_oa_outputs_and_report(tmp_path):
    refs = tmp_path / "refs.md"
    refs.write_text("1. Open TCM Paper. doi:10.1000/oa1\n", encoding="utf-8")

    def fake(url, timeout=20):
        if "openalex" in url and "oa1" in url:
            return _fake_openalex_oa(url)
        if "openalex" in url:
            return {"results": []}
        return {"resultList": {"result": []}}

    orig = L._get_json
    L._get_json = fake
    try:
        res = run_oa(refs, out_dir=tmp_path / "oa_out", pause=0)
    finally:
        L._get_json = orig
    assert res["summary"]["n_oa"] == 1
    for k in ("md", "html", "csv", "json"):
        assert Path(res["files"][k]).exists()
    md = Path(res["files"]["md"]).read_text(encoding="utf-8")
    assert "https://example.org/oa1.pdf" in md and "圆桌评审" in md
    assert "不绕过付费墙" in res["declaration"]


def test_v31_cli_registered():
    from lingshu.cli import build_parser

    ap = build_parser()
    args = ap.parse_args(["oa", "--doi", "10.1000/oa1"])
    assert args.cmd == "oa" and args.doi == ["10.1000/oa1"]
