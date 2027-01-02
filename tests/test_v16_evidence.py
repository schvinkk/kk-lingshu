"""v0.16：成分-靶点证据分级与分层溯源测试（不联网）。"""
from __future__ import annotations

import pandas as pd

from lingshu import evidence as ev
from lingshu import report


def test_classify_pair_levels():
    assert ev.classify_pair("ChEMBL", "pChEMBL=6.92") == ev.LEVEL_L1
    # 数据库名称本身不能证明某条关系具有实验测量依据。
    assert ev.classify_pair("ChEMBL", "record imported from ChEMBL") == ev.LEVEL_L4
    assert ev.classify_pair("BindingDB", "") == ev.LEVEL_L4
    assert ev.classify_pair("PubChem BioAssay", "") == ev.LEVEL_L4  # 来源名称不是单条实验数据
    assert ev.classify_pair("Unknown", "in vitro bioassay performed") == ev.LEVEL_L4
    assert ev.classify_pair("Unknown", "experimental measurement, IC50 (nM)=2.3") == ev.LEVEL_L1
    assert ev.classify_pair("Unknown", "pChEMBL=6.92") == ev.LEVEL_L1
    assert ev.classify_pair("PubChem", "IC50=2.3 uM") == ev.LEVEL_L1
    assert ev.classify_pair("SymMap v2.0", "SymMap ingredient-target association (score=4.3)") == ev.LEVEL_L2
    assert ev.classify_pair("TCMSP", "TCMSP herb-target association") == ev.LEVEL_L2
    assert ev.classify_pair("SwissTargetPrediction", "predicted target (probability 0.8)") == ev.LEVEL_L3
    # 同时出现数据库名和 predicted 时按预测来源处理（更保守）
    assert ev.classify_pair("SymMap", "predicted association") == ev.LEVEL_L3
    assert ev.classify_pair("", "") == ev.LEVEL_L4
    assert ev.classify_pair("unknown source", "some evidence text") == ev.LEVEL_L4


def test_annotate_and_summarize():
    ct = pd.DataFrame({
        "compound_id": ["C1", "C1", "C2", "C3", "C4"],
        "gene": ["IL6", "TNF", "IL6", "TP53", "MYC"],
        "source": ["ChEMBL", "SymMap v2.0", "SymMap v2.0", "SwissTargetPrediction", "UnknownDb"],
        "evidence": ["pChEMBL=6.5", "association score=4.0", "association score=3.0", "predicted", ""],
    })
    orig_cols = list(ct.columns)
    out = ev.annotate_targets(ct)
    assert list(ct.columns) == orig_cols  # 不修改原表
    assert out["evidence_level"].tolist() == [
        ev.LEVEL_L1, ev.LEVEL_L2, ev.LEVEL_L2, ev.LEVEL_L3, ev.LEVEL_L4]
    assert out["evidence_level_cn"].tolist()[:2] == ["实验实测", "数据库关联"]
    s = ev.summarize(out)
    assert list(s["evidence_level"]) == [ev.LEVEL_L1, ev.LEVEL_L2, ev.LEVEL_L3, ev.LEVEL_L4]
    row_l1 = s[s["evidence_level"] == ev.LEVEL_L1].iloc[0]
    assert int(row_l1["n_pairs"]) == 1 and float(row_l1["pct_pairs"]) == 0.2
    assert int(row_l1["n_genes"]) == 1 and int(row_l1["n_compounds"]) == 1
    row_l2 = s[s["evidence_level"] == ev.LEVEL_L2].iloc[0]
    assert int(row_l2["n_pairs"]) == 2 and int(row_l2["n_genes"]) == 2 and int(row_l2["n_compounds"]) == 2
    assert "SymMap v2.0" in row_l2["sources"]


def test_notes_and_citation_block():
    ct = pd.DataFrame({
        "compound_id": ["C1", "C2"], "gene": ["IL6", "TNF"],
        "source": ["ChEMBL", "SymMap v2.0"], "evidence": ["pChEMBL=6.5", "association"],
    })
    s = ev.summarize(ev.annotate_targets(ct))
    zh = ev.note_zh(s)
    en = ev.note_en(s)
    assert "L1 实验实测 1 条（50.0%）" in zh
    assert "experimental measurements: 1 (50.0%)" in en
    # 空表安全
    assert ev.note_zh(pd.DataFrame()) == "" and ev.note_en(pd.DataFrame()) == ""
    ctx = {
        "pack_name": "demo_pack", "pack_source": "SymMap v2.0", "pack_citation": "Xu HY et al. NAR 2019",
        "pack_url": "http://www.symmap.org/", "pack_retrieved_at": "2026-12-30T00:00:00",
        "disease_source": "Open Targets", "retrieved_date": "2026-12-30", "command": "lingshu np run ...",
        "params": {"ob": 30, "dl": 0.18, "ppi_score": 400, "fdr": 0.05},
    }
    block = ev.citation_block(ctx, s)
    assert "分层溯源" in block and "evidence_summary" not in block  # Markdown 表格 markdown 展示
    assert "| L1_实验实测 | 实验实测 | 1 | 50.0% |" in block
    assert "Xu HY et al. NAR 2019" in block and "lingshu np run" in block


def test_report_methods_include_evidence_note():
    ctx = {
        "herbs": ["黄芪"], "pack_name": "p", "pack_source": "SymMap v2.0", "dl_available": False,
        "screen_text_zh": "按 OB ≥ 30% 筛选。", "evidence_note": "证据分级：L1 1 条。",
        "evidence_note_en": "Evidence levels: experimental measurements 1.",
        "counts": {"n_compounds": 1, "n_target_genes": 1, "n_disease_targets": 1, "n_shared": 1,
                   "n_ppi_nodes": 1, "n_ppi_edges": 0, "n_modules": 0, "n_go_sig": 0, "n_kegg_sig": 0,
                   "background_size": 1, "n_ctp_nodes": 1, "n_ctp_edges": 0},
        "params": {"ob": 30, "dl": 0.18, "ppi_score": 400, "fdr": 0.05, "top_pathways": 10},
        "disease": "x", "retrieved_date": "2026-12-30",
    }
    zh = report.methods_zh(ctx)
    en = report.methods_en(ctx)
    assert "证据分级：L1 1 条。" in zh
    assert "Evidence levels: experimental measurements 1." in en

def test_write_manifest_records_evidence_summary(tmp_path):
    import json
    from lingshu import report

    ctx = {"params": {}, "counts": {"n_evidence_records": 2}, "command": "lingshu np run",
           "evidence_summary": [{"evidence_level": "L1_实验实测", "n_pairs": 3, "pct_pairs": 1.0}],
           "evidence_records_summary": [{"evidence_grade": "L1_实验实测", "n_records": 2}],
           "evidence_records_issues": []}
    p = report.write_manifest(ctx, tmp_path)
    m = json.loads(p.read_text("utf-8"))
    assert m["evidence_summary"][0]["evidence_level"] == "L1_实验实测"
    assert m["evidence_summary"][0]["n_pairs"] == 3
    assert m["evidence_records_summary"][0]["evidence_grade"] == "L1_实验实测"
    assert m["evidence_records_summary"][0]["n_records"] == 2
