"""富集统计与绘图冒烟测试（离线）。"""

from __future__ import annotations

import numpy as np
import pytest

from lingshu.sources import genesets
from lingshu.viz import plots


# --------------------------------------------------------------------------- #
# BH 校正：与 R 的 p.adjust(method="BH") 对拍
# --------------------------------------------------------------------------- #
def test_bh_adjust_matches_r():
    p = np.array([0.01, 0.02, 0.03, 0.04, 0.05])
    # R: p.adjust(c(0.01,0.02,0.03,0.04,0.05), method="BH")
    expected = np.array([0.05, 0.05, 0.05, 0.05, 0.05])
    assert genesets.bh_adjust(p) == pytest.approx(expected, abs=1e-12)


def test_bh_adjust_with_na_like_values():
    p = np.array([0.001, 0.5, 0.9])
    q = genesets.bh_adjust(p)
    assert q[0] == pytest.approx(0.003)
    assert np.all(q >= p - 1e-12)
    assert np.all(q <= 1.0)


def test_bh_adjust_empty():
    assert genesets.bh_adjust([]).size == 0


# --------------------------------------------------------------------------- #
# 绘图冒烟：能出文件、不抛异常
# --------------------------------------------------------------------------- #
def test_venn_writes_three_formats(tmp_path):
    counts = plots.venn(
        {"黄芪 成分靶点": {"TP53", "AKT1", "BCL2"}, "糖尿病肾病 疾病靶点": {"AKT1", "EGFR"}},
        tmp_path / "venn",
    )
    assert counts
    for ext in ("png", "pdf", "svg"):
        assert (tmp_path / f"venn.{ext}").exists()


def test_venn_three_sets_counts(tmp_path):
    from lingshu.np.core import venn_counts

    a, b, c = {"A", "B", "C", "D"}, {"C", "D", "E"}, {"D", "F"}
    counts = plots.venn({"甲": a, "乙": b, "丙": c}, tmp_path / "venn3")
    # 三个集合的交集应等于 D 单独一个
    assert venn_counts(a, b)["both"] == 2
    joined = [v for k, v in counts.items() if k.count("+") == 2]
    assert joined and min(joined) >= 1


def test_network_writes(tmp_path):
    import networkx as nx

    G = nx.Graph()
    G.add_edges_from([("A", "B"), ("B", "C"), ("C", "A"), ("C", "D")])
    plots.network(G, tmp_path / "net", title="测试网络", node_value={"A": 1.0, "B": 2.0}, value_label="MCC")
    assert (tmp_path / "net.png").exists()


def test_enrich_bubble(tmp_path):
    import pandas as pd

    df = pd.DataFrame(
        {
            "description": ["Pathway A", "Pathway B"],
            "gene_ratio": [0.2, 0.1],
            "gene_count": [8, 4],
            "p_adjust": [0.001, 0.01],
        }
    )
    plots.enrich_bubble(df, tmp_path / "bubble")
    assert (tmp_path / "bubble.png").exists()


def test_dendrogram(tmp_path):
    from scipy.cluster.hierarchy import linkage

    Z = linkage([[0.0], [1.0], [5.0], [6.0]], method="average")
    plots.dendrogram(Z, ["甲", "乙", "丙", "丁"], tmp_path / "tree")
    assert (tmp_path / "tree.png").exists()
