"""v0.14：SymMap 自动建包（免注册）与 DL 诚实表述测试（全部用假接口，不联网）。"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from lingshu import report
from lingshu.datasets import load_pack
from lingshu.sources import symmap


class _Resp:
    def __init__(self, js):
        self.status_code = 200
        self._js = js

    def json(self):
        return self._js


def _fake_post(url, data=None, headers=None, timeout=None):
    data = data or {}
    if url.endswith("/search/"):
        key = data.get("key")
        table = {
            "黄芪": {"Herb_id": "SMHB00001", "Chinese_name": "黄芪", "Pinyin_name": "Huangqi",
                   "Latin_name": "Astragali Radix", "Class_Chinese": "补气药"},
            "测试草": {"Herb_id": "SMHB00002", "Chinese_name": "测试草", "Pinyin_name": "Ceshi",
                    "Latin_name": "Testus Herba", "Class_Chinese": "测试药"},
        }
        return _Resp({"data": [table[key]] if key in table else []})
    if url.endswith("/related_components/"):
        rrid, table_name = data.get("rrid"), data.get("table_name")
        if table_name == "Mol" and rrid == "SMHB00001":
            return _Resp({"data": [
                {"MOL_id": "SMIT00001", "Molecule_name": "Quercetin", "OB_score": 46.43,
                 "PubChem_CID": "5280343", "TCMSP_id": "MOL000098"},
                {"MOL_id": "SMIT00002", "Molecule_name": "LowOB", "OB_score": 12.0},
                {"MOL_id": "SMIT00003", "Molecule_name": "NoOB", "OB_score": None},
            ]})
        if table_name == "Mol" and rrid == "SMHB00002":
            return _Resp({"data": [
                {"MOL_id": "SMIT00001", "Molecule_name": "Quercetin", "OB_score": 46.43},
                {"MOL_id": "SMIT00004", "Molecule_name": "Other", "OB_score": 55.0},
            ]})
        if table_name == "Gene" and rrid == "SMIT00001":
            return _Resp({"data": [
                {"Gene_symbol": "A2M", "score": 2.5},
                {"Gene_symbol": "A2M", "score": 2.5},   # 重复应去重
                {"Gene_symbol": "IL6", "score": 1.2},
            ]})
        if table_name == "Gene" and rrid == "SMIT00004":
            return _Resp({"data": [{"Gene_symbol": "TNF", "score": 1.0}]})
        return _Resp({"data": []})
    raise AssertionError(f"unexpected url {url}")


@pytest.fixture()
def fake_symmap(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(symmap, "cache_dir", lambda: tmp_path / "cache")
    monkeypatch.setattr(symmap.requests, "post", _fake_post)
    return tmp_path


def test_build_pack_from_symmap_filters_and_attributes(fake_symmap, tmp_path: Path):
    out = tmp_path / "pack"
    res = symmap.build_pack(["黄芪"], out, ob=30, workers=2)
    meta = res["meta"]
    assert meta["n_herbs"] == 1 and meta["n_compounds"] == 1  # 只保留 OB≥30 的 Quercetin
    assert meta["n_pairs"] == 2  # A2M 去重后 + IL6
    assert meta["filters"]["dl_available"] is False
    assert "未执行 DL 筛选" in meta["filters"]["dl_rule"]
    p = load_pack(out)
    p.validate()
    assert p.herb_names() == ["黄芪"]
    comp = p.compounds.iloc[0]
    assert comp["compound_id"] == "SMIT00001" and comp["name"] == "Quercetin"
    assert float(comp["ob"]) == pytest.approx(46.43) and pd.isna(comp["dl"])
    assert set(p.compound_targets["gene"]) == {"A2M", "IL6"}
    hc = p.tables["herb_compounds"]
    assert len(hc) == 1 and hc.iloc[0]["compound_id"] == "SMIT00001"
    # 子包按药味筛选后仍保留 herb_compounds 多药归属
    sub = p.subset_herbs(["黄芪"])
    assert "herb_compounds" in sub.tables and len(sub.tables["herb_compounds"]) == 1


def test_include_ob_missing_and_unknown_herb(fake_symmap, tmp_path: Path):
    out = tmp_path / "pack2"
    res = symmap.build_pack(["黄芪", "不存在的草"], out, ob=30, include_ob_missing=True, workers=2)
    assert res["unresolved"] == ["不存在的草"]
    assert res["meta"]["n_compounds"] == 2  # Quercetin + NoOB 纳入
    comp = load_pack(out).compounds
    assert set(comp["name"]) == {"Quercetin", "NoOB"}
    assert comp.loc[comp["name"] == "NoOB", "ob"].isna().all()


def test_ensure_pack_for_herbs_auto_fallback(fake_symmap, tmp_path: Path):
    # 内置黄芪-丹参包提供 黄芪，但缺少 测试草 → 自动用 SymMap 重建全部请求药味
    pack, info = symmap.ensure_pack_for_herbs(
        "demo_huangqi_danshen", ["黄芪", "测试草"], auto=True, out_dir=tmp_path / "auto_pack", workers=2)
    assert info is not None and Path(info["out"]).exists()
    assert set(pack.herb_names()) == {"黄芪", "测试草"}
    # 成分映射：Quercetin 归属两味药、Other 只属测试草
    hc = pack.tables["herb_compounds"]
    assert set(hc["compound_id"]) == {"SMIT00001", "SMIT00004"}
    assert len(hc) == 3
    sub = pack.subset_herbs(["测试草"])
    assert set(sub.compounds["compound_id"]) == {"SMIT00001", "SMIT00004"}
    # 关闭 auto 时应抛出清晰错误
    from lingshu.datasets import PackError

    with pytest.raises(PackError):
        symmap.ensure_pack_for_herbs("demo_huangqi_danshen", ["测试草"], auto=False)
    # 药味都在包里时不重建
    p2, info2 = symmap.ensure_pack_for_herbs("demo_huangqi_danshen", ["黄芪", "丹参"], auto=True)
    assert info2 is None and p2.name == "demo_huangqi_danshen"


def test_methods_do_not_claim_dl_when_unavailable():
    ctx = {
        "herbs": ["黄芪"], "pack_name": "symmap_auto_黄芪", "pack_source": "SymMap v2.0",
        "pack_citation": "Xu HY, et al. Nucleic Acids Res. 2019.", "dl_available": False,
        "screen_text_zh": "按口服生物利用度 OB ≥ 30% 筛选活性成分，共获得活性成分 1 个；"
                          "**该数据源（SymMap v2.0）不提供类药性 DL 字段，未施加 DL 筛选**。",
        "counts": {"n_compounds": 1, "n_disease_targets": 10, "n_shared": 2, "n_ppi_nodes": 2,
                   "n_ppi_edges": 1, "n_modules": 0, "n_go_sig": 2, "n_kegg_sig": 1,
                   "background_size": 20000, "n_target_genes": 3, "n_ctp_nodes": 2, "n_ctp_edges": 1},
        "params": {"ob": 30, "dl": 0.18, "ppi_score": 400, "fdr": 0.05, "top_pathways": 10},
        "disease": "diabetic nephropathy", "retrieved_date": "2026-12-30",
    }
    zh = report.methods_zh(ctx)
    assert "未施加 DL 筛选" in zh and "DL ≥ 0.18 为阈值" not in zh
    en = report.methods_en(ctx)
    assert "no DL filter was applied" in en and "DL >= 0.18" not in en

def test_html_simple_exports_editable_docx(tmp_path: Path):
    pytest.importorskip("docx")
    import zipfile
    import pandas as pd
    from docx import Document

    p = report.html_simple(
        "测试处方分析", "副标题", [("方剂", 30), ("药物", 12)], {}, {},
        {"herb_frequency": pd.DataFrame({"herb": ["酸枣仁", "茯苓"], "count": [28, 20]})},
        "## 方法\n\n### 1. 数据\n\n本文使用 30 首方剂。", tmp_path)
    assert p.exists()
    docx_p = tmp_path / "处方分析报告.docx"
    assert docx_p.exists() and zipfile.is_zipfile(docx_p)
    doc = Document(str(docx_p))
    text = "\n".join(x.text for x in doc.paragraphs)
    assert "测试处方分析" in text and "方法学" in text and "herb_frequency" in text
    assert len(doc.tables) >= 2  # KPI 表 + 数据表


def test_qc_handles_symmap_pack_without_dl(fake_symmap, tmp_path: Path):
    from lingshu import qc

    out = tmp_path / "pack_qc"
    symmap.build_pack(["黄芪"], out, ob=30, workers=2)
    res = qc.check_pack(load_pack(out))
    m = res["metrics"]
    assert m["dl_available"] is False
    assert m["n_ob_pass"] == 1 and m["n_dl_pass"] == 0 and m["n_both_pass"] == 1
    assert m["n_empty_herbs"] == 0
    txt = qc.format_qc(res)
    assert "未做 DL 筛选" in txt and "没有任何成分通过筛选" not in txt and "无成分药材 0 味" in txt
