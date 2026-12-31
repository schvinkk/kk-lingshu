"""refs 参考文献核验模块测试：解析 / 判定 / 离线 / 文内引用 / 报告 / CLI（网络全部 mock）。"""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pandas as pd
import pytest

from lingshu.refs import parse as P
from lingshu.refs import verify as V
from lingshu.refs import pipeline as R
from lingshu.refs.report import save_all, render_md
from lingshu.refs import cli as RC

ROOT = Path(__file__).resolve().parent.parent
EX_BIB = ROOT / "examples" / "refs" / "示例_参考文献.bib"
EX_TXT = ROOT / "examples" / "refs" / "示例_参考文献_编号.md"
EX_BODY = ROOT / "examples" / "refs" / "示例_正文.md"


def cand(doi, title, year="2013", journal="Nature", authors=None):
    return {"DOI": doi, "title": [title], "issued": {"date-parts": [[int(year)]]},
            "container-title": [journal], "author": authors or [{"family": "Li", "given": "S"}], "type": "journal-article"}


# ---------- 解析 ----------
def test_parse_bibtex_fields():
    refs = P.parse_references(EX_BIB)["refs"]
    assert len(refs) == 4
    r = refs[0]
    assert r["title"] == "Network pharmacology: the next paradigm in drug discovery"
    assert r["authors"] == "Hopkins, Andrew L" and r["year"] == "2008" and r["doi"] == "10.1038/nchembio.118"
    assert r["journal"] == "Nature Chemical Biology"


def test_parse_numbered_gbt_style():
    refs = P.parse_references(EX_TXT)["refs"]
    assert [r["index"] for r in refs] == [1, 2, 3, 4, 5]
    r1 = refs[0]
    assert r1["title"] == "基于复杂系统熵聚类方法的中药新药处方发现研究思路"
    assert "唐仕欢" in r1["authors"] and r1["year"] == "2009" and r1["journal"].startswith("世界科学技术")
    r2 = refs[1]
    assert r2["title"].startswith("Network pharmacology") and r2["doi"] == "10.1038/nchembio.118"
    # DOI 里带括号不能被截断
    assert refs[3]["doi"] == "10.1016/S1875-5364(13)60037-0"


def test_extract_doi_handles_parens_and_trailing_punct():
    assert P.extract_doi("见 doi:10.1016/S1875-5364(13)60037-0.") == "10.1016/S1875-5364(13)60037-0"
    assert P.extract_doi("(doi:10.1038/nchembio.118)") == "10.1038/nchembio.118"
    assert P.extract_doi("无 DOI 的文本") == ""


def test_parse_ris():
    txt = "TY  - JOUR\nTI  - A test title for RIS parsing\nAU  - Doe J\nAU  - Roe K\nJO  - Test Journal\nPY  - 2020\nDO  - 10.1000/ris.1\nER  - \n"
    refs = P.parse_reference_text(txt)
    assert len(refs) == 1 and refs[0]["title"] == "A test title for RIS parsing"
    assert refs[0]["authors"] == "Doe J; Roe K" and refs[0]["year"] == "2020" and refs[0]["doi"] == "10.1000/ris.1"


def test_parse_docx_csv_xlsx(tmp_path):
    from docx import Document
    d = Document(); d.add_paragraph("参考文献"); d.add_paragraph("[1] 张三. 一个测试标题用于解析[J]. 测试学报, 2021, 3(2): 1-5.")
    p = tmp_path / "r.docx"; d.save(str(p))
    refs = P.parse_references(p)["refs"]
    assert len(refs) == 1 and refs[0]["title"] == "一个测试标题用于解析" and refs[0]["year"] == "2021"
    cp = tmp_path / "r.csv"
    pd.DataFrame([{"标题": "网络药理学研究", "作者": "李四", "年份": "2022", "期刊": "中草药", "DOI": "10.1/x"}]).to_csv(cp, index=False)
    r2 = P.parse_references(cp)["refs"]
    assert r2[0]["title"] == "网络药理学研究" and r2[0]["year"] == "2022" and r2[0]["doi"] == "10.1/x"
    xp = tmp_path / "r.xlsx"
    pd.DataFrame([{"title": "A study of something", "authors": "Wang", "year": "2019", "journal": "J", "doi": ""}]).to_excel(xp, index=False)
    r3 = P.parse_references(xp)["refs"]
    assert r3[0]["title"] == "A study of something" and r3[0]["year"] == "2019"


def test_parse_missing_file_raises():
    with pytest.raises(FileNotFoundError):
        P.parse_references("/no/such/file.bib")


def test_title_similarity():
    assert P.title_similarity("Network pharmacology: the next paradigm", "network pharmacology - the next paradigm!") > 0.95
    assert P.title_similarity("完全不同", "Totally different title") < 0.3


# ---------- 核验判定（mock 网络） ----------
def test_verify_doi_verified(monkeypatch):
    monkeypatch.setattr(V, "_http_get_json", lambda url, timeout=20: {"message": cand("10.1/a", "A great paper title", "2020")})
    r = V.verify_ref({"index": 1, "title": "A great paper title", "doi": "10.1/a", "year": "2020", "raw": ""})
    assert r["status"] == "verified" and r["title_similarity"] >= 0.99 and r["checked_by"] == "crossref_doi"


def test_verify_doi_mismatch(monkeypatch):
    monkeypatch.setattr(V, "_http_get_json", lambda url, timeout=20: {"message": cand("10.1/a", "Completely unrelated paper", "2020")})
    r = V.verify_ref({"index": 1, "title": "A great paper title about herbs", "doi": "10.1/a", "year": "2020", "raw": ""})
    assert r["status"] == "mismatch"


def test_verify_doi_404_then_search_finds_correct_doi(monkeypatch):
    def fake(url, timeout=20):
        if "/10.1/wrong" in url:
            return {}
        return {"message": {"items": [cand("10.1/right", "A great paper title", "2020")]}}
    monkeypatch.setattr(V, "_http_get_json", fake)
    r = V.verify_ref({"index": 1, "title": "A great paper title", "doi": "10.1/wrong", "year": "2020", "raw": ""})
    assert r["status"] == "doi_not_found" and r["suggested_doi"] == "10.1/right"
    assert "10.1/right" in r["note"]


def test_verify_no_doi_search_verified_and_not_found(monkeypatch):
    monkeypatch.setattr(V, "_http_get_json", lambda url, timeout=20: {"message": {"items": [cand("10.1/a", "A great paper title", "2020")]}})
    r = V.verify_ref({"index": 2, "title": "A great paper title", "year": "2020", "raw": ""})
    assert r["status"] == "verified" and r["suggested_doi"] == "10.1/a" and "10.1/a" in r["note"]

    monkeypatch.setattr(V, "_http_get_json", lambda url, timeout=20: {"message": {"items": []}})
    r2 = V.verify_ref({"index": 3, "title": "An entirely fictional manuscript", "year": "2021", "raw": ""})
    assert r2["status"] == "not_found"


def test_verify_year_mismatch_gives_probable(monkeypatch):
    monkeypatch.setattr(V, "_http_get_json", lambda url, timeout=20: {"message": {"items": [cand("10.1/a", "A great paper title", "2015")]}})
    r = V.verify_ref({"index": 1, "title": "A great paper title", "year": "2020", "raw": ""})
    assert r["status"] == "probable" and r["year_match"] is False


def test_verify_only_doi_backfills_title(monkeypatch):
    monkeypatch.setattr(V, "_http_get_json", lambda url, timeout=20: {"message": cand("10.1/a", "A great paper title", "2020")})
    r = V.verify_ref({"index": 1, "title": "", "doi": "10.1/a", "raw": ""})
    assert r["status"] == "verified" and r["title"] == "A great paper title"


def test_verify_only_doi_not_found(monkeypatch):
    monkeypatch.setattr(V, "_http_get_json", lambda url, timeout=20: {})
    r = V.verify_ref({"index": 1, "title": "", "doi": "10.1/none", "raw": ""})
    assert r["status"] == "doi_not_found"


def test_verify_network_error(monkeypatch):
    def boom(url, timeout=20):
        raise V.NetworkError("timed out")
    monkeypatch.setattr(V, "_http_get_json", boom)
    r = V.verify_ref({"index": 1, "title": "A great paper title", "doi": "10.1/a", "raw": ""})
    assert r["status"] == "network_error" and "timed out" in r["note"]


def test_verify_offline_makes_no_network_call(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("离线模式不应发起网络请求")
    monkeypatch.setattr(V, "_http_get_json", boom)
    r = V.verify_ref({"index": 1, "title": "A great paper title", "doi": "10.1/a", "raw": ""}, offline=True)
    assert r["status"] == "not_checked_offline"


def test_missing_title_without_doi():
    r = V.verify_ref({"index": 1, "title": "", "raw": "只有一段话"}, offline=False)
    assert r["status"] == "missing_title"


def test_verify_all_limit(monkeypatch):
    monkeypatch.setattr(V, "_http_get_json", lambda url, timeout=20: {"message": {"items": [cand("10.1/a", "A great paper title", "2020")]}})
    refs = [{"index": i, "title": "A great paper title", "year": "2020", "raw": ""} for i in (1, 2, 3)]
    res = V.verify_all(refs, limit=1, pause=0)
    assert res[0]["status"] == "verified" and res[1]["status"] == "not_checked_offline" and res[2]["status"] == "not_checked_offline"


# ---------- 结构检查与文内引用 ----------
def test_structural_checks():
    refs = [
        {"index": 1, "title": "A great paper title", "year": "2020", "doi": "10.1/a", "authors": "Li", "journal": "J"},
        {"index": 2, "title": "A great paper title!", "year": "", "doi": "10.1/A", "authors": "", "journal": "J"},
        {"index": 3, "title": "基于复杂系统熵聚类的中药处方发现研究", "year": "2009", "doi": "", "authors": "唐", "journal": "世界"},
    ]
    codes = [i["code"] for i in R.structural_checks(refs)]
    assert "DUPLICATE_DOI" in codes and "DUPLICATE_TITLE" in codes and "MISSING_YEAR" in codes
    assert "MISSING_DOI" in codes and "CJK_REF" in codes and "MISSING_FIELD" in codes


def test_intext_citations():
    nums = P.extract_intext_citations("见文献[1]、[2,3]、[4-6] 与 [8—9]，不是引用的[abc]和[1000-2000]。")
    assert nums == [1, 2, 3, 4, 5, 6, 8, 9]
    chk = R.check_citations(nums, [{"index": i} for i in range(1, 8)])
    assert chk["cited_not_listed"] == [8, 9] and chk["listed_not_cited"] == [7] and not chk["ok"]


# ---------- 流水线与报告 ----------
def test_run_refs_offline_pipeline(tmp_path):
    run = R.run_refs(EX_BIB, text_path=EX_BODY, offline=True)
    assert run["meta"]["n_refs"] == 4 and run["summary"]["counts"]["not_checked_offline"] == 4
    assert run["citation_check"]["cited_not_listed"] == [9]  # [1-2] 与 [4] 命中，[9] 不在表内
    paths = save_all(run, tmp_path)
    for k in ("md", "html", "docx", "xlsx", "manifest"):
        assert Path(paths[k]).exists() and Path(paths[k]).stat().st_size > 0
    xl = pd.ExcelFile(paths["xlsx"])
    assert {"总览", "逐条核验", "结构问题", "文内引用核对", "判定口径"} <= set(xl.sheet_names)
    md = render_md(run)
    assert "圆桌评审" in md and "不补写" in md and "not_checked_offline" in md


def test_run_refs_live_mocked(monkeypatch):
    def fake(url, timeout=20):
        if "/10.1038/nchembio.118" in url:
            return {"message": cand("10.1038/nchembio.118", "Network pharmacology: the next paradigm in drug discovery", "2008", "Nature Chemical Biology")}
        return {"message": {"items": []}}
    monkeypatch.setattr(V, "_http_get_json", fake)
    run = R.run_refs(EX_BIB, pause=0)
    st = {r["index"]: r["status"] for r in run["results"]}
    assert st[1] == "verified"
    assert run["summary"]["counts"]["verified"] >= 1


def test_refs_module_uses_stdlib_network_only():
    for f in (ROOT / "lingshu" / "refs").glob("*.py"):
        src = f.read_text(encoding="utf-8")
        assert "import requests" not in src and "import openai" not in src


# ---------- CLI ----------
def test_cli_refs_check_offline(tmp_path):
    from lingshu.cli import main
    out = tmp_path / "refs_out"
    rc = main(["refs", "check", "--refs", str(EX_TXT), "--offline", "--out", str(out), "--json"])
    assert rc == 0 and (out / "refs报告.html").exists() and (out / "refs结果.xlsx").exists()


def test_cli_refs_export_bib(tmp_path):
    from lingshu.cli import main
    bib = tmp_path / "out.bib"
    assert main(["refs", "export-bib", "--refs", str(EX_TXT), "--out", str(bib)]) == 0
    txt = bib.read_text(encoding="utf-8")
    assert txt.count("@article{") == 5 and "title = {Network pharmacology" in txt


def test_cli_refs_dispatch():
    from lingshu.cli import build_parser
    ap = build_parser()
    a = ap.parse_args(["refs", "check", "--refs", "x.bib"])
    assert a.func.__name__ == "cmd_refs" and a.refs_cmd == "check"
    b = ap.parse_args(["refs", "export-bib", "--refs", "x.bib"])
    assert b.func.__name__ == "cmd_refs" and b.refs_cmd == "export-bib"
