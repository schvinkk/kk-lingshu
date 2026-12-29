"""v0.2 新功能离线测试：CytoHubba 12 指标、consensus、多基因文件合并。"""

from __future__ import annotations

import networkx as nx
import pandas as pd
import pytest

from lingshu import config
from lingshu.np import core
from lingshu.pipeline import _read_gene_file, load_disease_gene_files


def test_version_at_least_v02():
    assert tuple(int(x) for x in config.VERSION.split(".")[:2]) >= (0, 2)


def test_hub_methods_full_set():
    assert len(core.HUB_METHODS) == 12
    for m in ("mcc", "mnc", "dmnc", "epc", "degree", "betweenness",
              "bottleneck", "closeness", "eccentricity", "radiality",
              "stress", "clustering"):
        assert m in core.HUB_METHODS


def test_stress_centrality_path():
    p3 = nx.path_graph(3)
    # 口径：有序对 (s,t) 计数，端点不计。P3 中间的节点只经过 1 条最短路 (0,2)，
    # 正反两个方向 → 2；端点永远是 0。
    assert [core._stress_centrality(p3)[n] for n in (0, 1, 2)] == [0, 2, 0]
    p4 = nx.path_graph(4)
    assert [core._stress_centrality(p4)[n] for n in (0, 1, 2, 3)] == [0, 4, 4, 0]


def test_topology_has_all_columns():
    topo = core.topology(nx.karate_club_graph())
    for col in ("node", "degree", "betweenness", "bottleneck", "closeness",
                "clustering", "eccentricity", "radiality", "stress", "mcc",
                "mcc_raw", "mnc", "dmnc", "epc"):
        assert col in topo.columns, col
    assert topo["stress"].notna().all()


def test_hub_genes_each_metric_and_consensus():
    topo = core.topology(nx.karate_club_graph())
    for m in core.HUB_METHODS:
        h = core.hub_genes(topo, method=m, top_n=5)
        ranked = topo.sort_values([m, "degree"], ascending=False).iloc[0]["node"]
        assert len(h) == 5 and h.iloc[0]["node"] == ranked
    c = core.hub_genes(topo, method="consensus", top_n=5)
    assert len(c) == 5 and "consensus" in c.columns and "mcc" in c.columns
    with pytest.raises(ValueError):
        core.hub_genes(topo, method="not_a_metric", top_n=3)


def test_dmnc_and_mnc_definitions():
    # 三角形 + 一条尾巴：N(中心)∪中心 诱导子图
    G = nx.Graph([(1, 2), (2, 3), (1, 3), (3, 4)])
    topo = core.topology(G).set_index("node")
    assert topo.loc[1, "mnc"] == 3            # N(1)={2,3} → {1,2,3} 三角形
    assert topo.loc[4, "mnc"] == 2            # N(4)={3} → 边
    assert topo.loc[1, "dmnc"] == pytest.approx(3 / (3 ** 1.1), rel=1e-6)


def test_gene_file_readers(tmp_path):
    t = tmp_path / "a.txt"
    t.write_text("TP53\nAKT1\n\nnfkb1\n")
    assert _read_gene_file(t) == ["TP53", "AKT1", "NFKB1"]

    c = tmp_path / "b.csv"
    pd.DataFrame({"Gene": ["TP53", "EGFR"]}).to_csv(c, index=False)
    assert set(_read_gene_file(c)) == {"TP53", "EGFR"}

    x = tmp_path / "c.xlsx"
    pd.DataFrame({"target": ["STAT3", "TP53"]}).to_excel(x, index=False)
    assert set(_read_gene_file(x)) == {"STAT3", "TP53"}

    assert load_disease_gene_files([t, c], merge="union") == ["AKT1", "EGFR", "NFKB1", "TP53"]
    assert load_disease_gene_files([t, c], merge="intersection") == ["TP53"]
    assert load_disease_gene_files([t]) == ["AKT1", "NFKB1", "TP53"]


def test_ui_module_exists():
    from lingshu import ui
    assert callable(ui.serve)
    assert "灵素 Lingshu" in ui._PAGE

def test_eccentricity_disconnected_graph():
    G = nx.Graph([(1, 2), (2, 3), (1, 3), (4, 5)])
    G.add_node(9)  # 孤立点
    topo = core.topology(G).set_index("node")
    assert topo.loc[1, "eccentricity"] == 1.0
    assert topo.loc[9, "eccentricity"] == 0.0
    assert topo.loc[1, "radiality"] > 0
    p = core.topology(nx.path_graph(3)).set_index("node")
    assert p.loc[0, "eccentricity"] == 0.5      # 1/ecc, ecc=2
    assert p.loc[1, "eccentricity"] == 1.0      # ecc=1
