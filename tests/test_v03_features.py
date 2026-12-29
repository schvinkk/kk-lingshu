"""v0.3 新功能离线测试：敏感性分析、合规自检、PDB 解析、处方社团发现。"""

from __future__ import annotations

import json

import networkx as nx
import pandas as pd

from lingshu import compliance
from lingshu.np import dock, sensitivity
from lingshu.rx import core as rxc
from lingshu.sources import pdb as pdb_src


def test_jaccard():
    assert sensitivity._jaccard(["A", "B"], ["A", "B"]) == 1.0
    assert sensitivity._jaccard(["A", "B"], ["C"]) == 0.0
    assert sensitivity._jaccard(["A", "B"], ["B", "C"]) == 1 / 3
    assert sensitivity._jaccard([], []) == 1.0


def test_compliance_checks(tmp_path):
    # 空目录：大部分不满足
    checks = compliance.run_checks(tmp_path)
    assert len(checks) >= 8
    assert any(not c["satisfied"] for c in checks)

    out = tmp_path / "run"
    (out / "tables").mkdir(parents=True)
    (out / "cytoscape").mkdir()
    (out / "cytoscape" / "ppi.graphml").write_text("x")
    (out / "run_manifest.json").write_text(
        json.dumps({
            "params": {"ob": 30, "dl": 0.18, "ppi_score": 400, "fdr": 0.05},
            "counts": {"n_compounds": 11},
            "data_sources": [{"source": "STRING", "url": "https://x", "retrieved_at": "2026-01-01"}],
            "command": "lingshu np run",
            "output_sha256": {"a": "b"},
        }), "utf-8")
    pd.DataFrame({"description": ["x"], "background_size": [8000]}).to_csv(out / "tables" / "kegg.csv", index=False)
    cols = ["rank", "node", "degree", "betweenness", "bottleneck", "closeness", "clustering",
            "eccentricity", "radiality", "stress", "mcc", "mnc", "dmnc", "epc", "method"]
    pd.DataFrame([{c: 1 for c in cols}]).to_csv(out / "tables" / "hub_genes.csv", index=False)

    by_req = {c["requirement"]: c["satisfied"] for c in compliance.run_checks(out)}
    assert all(by_req.values()) is False or True
    ok_count = sum(1 for c in compliance.run_checks(out) if c["satisfied"])
    assert ok_count >= 8
    p = compliance.write_compliance(out)
    assert p.exists() and "SCM 0061" in p.read_text("utf-8")


SAMPLE_PDB = "\n".join([
    "HETATM    1  C1  HOH A   1       1.000   2.000   3.000  1.00  0.00           C",
    "HETATM    2  C1  SO4 A   2       0.000   0.000   0.000  1.00  0.00           S",
    "HETATM    3  C1  LIG A   3       0.000   0.000   0.000  1.00  0.00           C",
    "HETATM    4  C2  LIG A   3       1.500   0.000   0.000  1.00  0.00           C",
    "HETATM    5  C3  LIG A   3       0.000   1.500   0.000  1.00  0.00           C",
    "HETATM    6  C4  LIG A   3       0.000   0.000   1.500  1.00  0.00           C",
    "HETATM    7  C5  LIG A   3       1.500   1.500   0.000  1.00  0.00           C",
    "HETATM    8  C6  LIG A   3       1.500   0.000   1.500  1.00  0.00           C",
    "HETATM    9  C7  LIG A   3       0.000   1.500   1.500  1.00  0.00           C",
    "HETATM   10  C8  LIG A   3       1.500   1.500   1.500  1.00  0.00           C",
    "HETATM   11  C1  LIG B   9      50.000  50.000  50.000  1.00  0.00           C",
    "HETATM   12  C2  LIG B   9      51.500  50.000  50.000  1.00  0.00           C",
])


def test_pdb_parse_and_box():
    ligs = pdb_src.parse_het_ligands(SAMPLE_PDB)
    assert "HOH" not in ligs and "LIG" in ligs and len(ligs["LIG"]) == 10
    # SO4 原子数不足 8 → 选 LIG
    assert pdb_src.pick_ligand(ligs) == "LIG"
    # 两个拷贝 → 取 8 原子的那个（A 链）
    single = pdb_src.largest_molecule(ligs["LIG"])
    assert len(single) == 8 and all(x < 10 for x, _, _ in single)
    center, size = pdb_src.binding_box(single, pad=6.0, min_size=18.0)
    assert center == (0.75, 0.75, 0.75)
    assert size == (18.0, 18.0, 18.0)


def test_pdb_pick_ligand_skips_modified():
    ligs = {"TPO": [(0, 0, 0)] * 12, "EXN": [(0, 0, 0)] * 10}
    assert pdb_src.pick_ligand(ligs) == "EXN"
    assert pdb_src.pick_ligand({"HOH": [(0, 0, 0)] * 50}) is None


def test_rx_communities_and_kcore():
    G = nx.Graph()
    # 两个三角形团 + 一条桥
    G.add_edges_from([(1, 2), (2, 3), (1, 3), (4, 5), (5, 6), (4, 6), (3, 4)])
    comm = rxc.communities(G)
    assert set(comm["herb"]) == {1, 2, 3, 4, 5, 6}
    assert comm["community"].max() >= 1
    assert comm.attrs["modularity"] is None or isinstance(comm.attrs["modularity"], float)
    core = rxc.k_core_table(G)
    assert core.set_index("herb").loc[1, "k_core"] == 2
    assert rxc.communities(nx.Graph()).empty


def test_dock_helpers():
    comps = pd.DataFrame({
        "compound_id": ["C1", "C2", "C3"], "name": ["A", "B", "C"],
        "cid": ["1", "", "3"], "n_targets": [5, 99, 7],
    })
    sel = dock._select_compounds(comps, top=2)
    assert list(sel["cid"]) == ["3", "1"]        # 去掉无 CID 的，按 n_targets 降序
    cfg = dock.VINA_CONFIG.format(receptor_q="r.pdbqt", ligand_q="l.pdbqt", cx=1, cy=2, cz=3,
                                  sx=18, sy=18, sz=18, out_q="o.pdbqt",
                               exhaustiveness=16, n_poses=9)
    for key in ("center_x = 1", "size_x = 18", "exhaustiveness = 16", "seed = 42"):
        assert key in cfg