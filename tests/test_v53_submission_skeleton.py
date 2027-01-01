"""v0.53 测试：投稿稿骨架（题名页 / Highlights / 中英文结构式摘要 / 关键词 / Declarations）。"""

from __future__ import annotations

import pandas as pd

from lingshu.manuscript import build_submission_skeleton


def _np_man():
    return {
        "herbs": ["黄芪", "丹参"],
        "params": {"ob": 30, "dl": 0.18, "ppi_score": 400, "hub_top_n": 10, "hub_method": "mcc",
                   "disease_max_targets": 1200, "fdr": 0.05},
        "counts": {"n_compounds": 42, "n_target_genes": 318, "n_disease_targets": 1200, "n_shared": 96,
                   "n_ppi_nodes": 91, "n_ppi_edges": 512, "n_modules": 4, "n_go_sig": 233, "n_kegg_sig": 18},
        "data_sources": [{"source": "Open Targets"}, {"source": "STRING"}, {"source": "Enrichr"}],
        "disease_resolution": {"name_cn": "代谢相关脂肪性肝病",
                               "resolved_name": "metabolic dysfunction-associated fatty liver disease"},
        "dl_available": True,
    }


def _rx_man():
    return {"params": {"min_support": 0.2, "min_confidence": 0.6},
            "counts": {"n_formulas": 30, "n_herbs": 88, "n_rules": 57, "n_edges": 240, "n_nodes": 88}}


def test_submission_skeleton_with_np_and_docking(tmp_path):
    dock = pd.DataFrame({"gene": ["AKT1", "TP53"], "compound": ["Q", "K"], "pdb_id": ["1UNQ", "1TSR"],
                         "best_affinity_kcal_mol": [-8.4, -6.1], "status": ["ok", "ok"]})
    info = build_submission_skeleton(
        tmp_path, title="黄芪丹参干预MAFLD的网络药理学研究", author="张三",
        np_man=_np_man(), rx_man=None, dock_df=dock, n_figures=8, n_tables=5,
        target_journal="Frontiers in Pharmacology", collected={"np_top_hubs": ["AKT1", "TP53"], "np_top_kegg": ["Pathway X"]},
    )
    md = open(info["md"], encoding="utf-8").read()
    assert info["has_dock"] is True and info["n_highlights"] == 4
    assert "Structured Abstract (English)" in md and "中文结构式摘要" in md
    assert "Background:" in md and "Objective:" in md and "Methods:" in md and "Results:" in md and "Conclusion:" in md
    assert "42 active compounds" in md and "96 shared targets" in md
    assert "18 KEGG pathways" in md and "Pathway X" in md
    assert "-8.40 kcal/mol" in md and "AKT1" in md
    assert "代谢相关脂肪性肝病" in md
    assert "【作者补全" in md and "Declarations" in md and "Use of AI" in md
    assert "github.com/schvinkk/kk-lingshu" in md and "SCM 0061—2021" in md
    assert "Keywords (suggested, to be confirmed)" in md and "关键词（建议，作者确认）" in md


def test_submission_skeleton_no_docking_no_fabricated_affinity(tmp_path):
    info = build_submission_skeleton(
        tmp_path, title="题名", author=None, np_man=_np_man(), rx_man=None,
        dock_df=pd.DataFrame(), n_figures=3, n_tables=2, target_journal=None,
    )
    md = open(info["md"], encoding="utf-8").read()
    assert info["has_dock"] is False
    assert "kcal/mol" not in md
    assert "Molecular docking (AutoDock Vina) was performed" not in md
    assert "作者姓名与顺序" in md
    # 数据源缺失/无 rx 时不出现 rx 数字
    assert "association rules" not in md


def test_submission_skeleton_rx_only(tmp_path):
    info = build_submission_skeleton(
        tmp_path, title="30 首方剂用药规律研究", author=None, np_man=None, rx_man=_rx_man(),
        dock_df=None, n_figures=4, n_tables=3,
    )
    md = open(info["md"], encoding="utf-8").read()
    assert "30 prescriptions" in md and "57 association rules" in md
    assert "30 首方剂" in md and "57 条" in md
    assert "network pharmacology" not in md.lower()  # 未运行 NP 不应出现 NP 摘要措辞
    assert "处方数据挖掘" in md


def test_submission_skeleton_dl_not_available_wording(tmp_path):
    man = _np_man(); man["dl_available"] = False
    info = build_submission_skeleton(tmp_path, title="t", author=None, np_man=man, rx_man=None,
                                     dock_df=None, n_figures=0, n_tables=1)
    md = open(info["md"], encoding="utf-8").read()
    assert "DL >= 0.18" not in md
    assert "no DL filter was applied" in md and "未施加 DL 筛选" in md
