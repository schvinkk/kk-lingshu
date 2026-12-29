"""Network 药理学核心算法测试：筛选、交集、拓扑、MCC、MCODE。

这些测试全部离线，不访问任何数据源。
"""

from __future__ import annotations

import math

import networkx as nx
import pandas as pd
import pytest

from lingshu.np import core


# --------------------------------------------------------------------------- #
# 活性成分筛选
# --------------------------------------------------------------------------- #
def _compounds() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "compound_id": ["C1", "C2", "C3", "C4"],
            "name": ["高OB高DL", "低OB", "低DL", "缺OB"],
            "ob": [45.0, 12.0, 50.0, None],
            "dl": [0.30, 0.40, 0.05, 0.20],
        }
    )


def test_screen_compounds_thresholds():
    out = core.screen_compounds(_compounds(), ob_cutoff=30, dl_cutoff=0.18, keep_missing=False)
    assert list(out["compound_id"]) == ["C1"]
    assert "OB ≥ 30%" in out["screen_rule"].iloc[0]


def test_screen_compounds_keeps_missing_by_default():
    out = core.screen_compounds(_compounds(), ob_cutoff=30, dl_cutoff=0.18, keep_missing=True)
    # C4 的 OB 缺失：保留，但必须标记
    assert set(out["compound_id"]) == {"C1", "C4"}
    assert bool(out.loc[out["compound_id"] == "C4", "ob_dl_missing"].iloc[0]) is True
    assert bool(out.loc[out["compound_id"] == "C1", "ob_dl_missing"].iloc[0]) is False


def test_screen_compounds_without_ob_dl_columns():
    df = pd.DataFrame({"compound_id": ["A", "B"], "name": ["x", "y"]})
    out = core.screen_compounds(df)
    assert len(out) == 2
    assert "ChEMBL" in out["screen_rule"].iloc[0] or "证据" in out["screen_rule"].iloc[0]


# --------------------------------------------------------------------------- #
# 交集 / 韦恩计数
# --------------------------------------------------------------------------- #
def test_venn_counts_two_sets():
    a = {"TP53", "AKT1", "BCL2"}
    b = {"AKT1", "BCL2", "EGFR"}
    vc = core.venn_counts(a, b)
    assert vc == {"a_only": 1, "b_only": 1, "both": 2, "union": 4}


def test_intersect_is_case_insensitive():
    ct = pd.DataFrame(
        {
            "compound_id": ["C1", "C1", "C2"],
            "gene": ["tp53", "AKT1", "EGFr"],
        }
    )
    shared_df, genes = core.intersect(ct, {"TP53", "egfr"})
    assert set(genes) == {"TP53", "EGFR"}
    # 明细表里 EGFR 只由 C2 贡献，TP53 只由 C1 贡献
    assert len(shared_df) == 2


# --------------------------------------------------------------------------- #
# MCC / MNC / EPC
# --------------------------------------------------------------------------- #
def test_mcc_matches_hand_calculation():
    # 两个三角形共用一个节点 -> 该节点 MCC = 2*(3-1)! = 4，其余 = 1
    G = nx.Graph()
    G.add_edges_from([(0, 1), (1, 2), (0, 2), (2, 3), (3, 4), (2, 4)])
    mcc, mnc = core._clique_scores(G)
    assert mcc[2] == pytest.approx(math.log10(4), abs=1e-4)  # 实现保留 4 位小数
    assert mcc[1] == pytest.approx(math.log10(2), abs=1e-4)
    assert mnc[2] == 3


def test_mcc_single_edge():
    G = nx.Graph()
    G.add_edge("A", "B")
    mcc, _ = core._clique_scores(G)
    # 只有 2-团：(2-1)! = 1
    assert mcc["A"] == pytest.approx(0.0, abs=1e-4)


def test_epc_prefers_dense_region():
    G = nx.Graph()
    G.add_edges_from([(1, 2), (2, 3), (1, 3), (3, 4)])
    epc = core._epc(G)
    # 尾部节点 4 的 EPC 应低于稠密三角内部的节点
    assert epc[4] < epc[1]
    assert epc[4] < epc[3]


def test_topology_table_columns():
    G = nx.karate_club_graph()
    df = core.topology(G)
    for col in ("node", "degree", "betweenness", "closeness", "mcc", "mcc_raw", "mnc", "epc"):
        assert col in df.columns
    # mcc 降序
    assert df["mcc"].is_monotonic_decreasing


# --------------------------------------------------------------------------- #
# MCODE
# --------------------------------------------------------------------------- #
def test_mcode_finds_dense_clique():
    G = nx.complete_graph(6)
    G.add_edges_from([(5, 6), (6, 7)])  # 挂一条尾巴
    mods = core.modules_mcode(G)
    assert mods, "至少应识别出一个模块"
    assert max(m["n_nodes"] for m in mods) >= 5
    assert any(set(range(6)) <= set(m["nodes"]) for m in mods)


def test_mcode_on_empty_graph():
    assert core.modules_mcode(nx.Graph()) == []


# --------------------------------------------------------------------------- #
# 枢纽基因
# --------------------------------------------------------------------------- #
def test_hub_genes_top_n():
    G = nx.star_graph(9)
    topo = core.topology(G)
    hubs = core.hub_genes(topo, method="degree", top_n=3)
    assert len(hubs) == 3


# --------------------------------------------------------------------------- #
# 数据包
# --------------------------------------------------------------------------- #
def test_builtin_demo_pack_loads():
    from lingshu.datasets import load_pack

    pack = load_pack("demo_huangqi_danshen")
    assert len(pack.compounds) >= 10
    assert not pack.compound_targets.empty
    assert pack.herb_names()


def test_subset_herbs():
    from lingshu.datasets import load_pack

    pack = load_pack("demo_huangqi_danshen")
    names = pack.herb_names()
    sub = pack.subset_herbs([names[0]])
    assert set(sub.herb_names()) == {names[0]}
    assert len(sub.compounds) <= len(pack.compounds)
