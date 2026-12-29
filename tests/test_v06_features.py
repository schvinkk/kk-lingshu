"""v0.6 测试：方剂相似度/类方聚类、对接亲和力热图、网页界面新入口。"""

from __future__ import annotations

import pandas as pd

from lingshu.np import dock_results as dr
from lingshu.rx import core as rxc
from lingshu import ui


def test_formula_similarity_and_clusters():
    df = pd.DataFrame({
        "formula_id": ["A", "A", "A", "B", "B", "B", "C", "C"],
        "formula_name": ["方甲", "方甲", "方甲", "方甲加味", "方甲加味", "方甲加味", "方丙", "方丙"],
        "herb": ["人参", "白术", "茯苓", "人参", "白术", "茯苓", "黄芪", "当归"],
    })
    res = rxc.formula_similarity(df)
    # 改名后测试 cluster: B 与 A 完全相同的药 (Jaccard=1)
    # 实际上 A 与 B herb 集相同 → 1.0
    mat = res["matrix"]
    assert mat.loc["A", "B"] == 1.0
    assert mat.loc["A", "C"] == 0.0
    cl = res["clusters"].set_index("formula_id")["cluster"]
    assert cl["A"] == cl["B"] and cl["C"] != cl["A"]
    pairs = res["pairs"].set_index(["formula_a", "formula_b"])
    assert pairs.loc[("方甲", "方甲加味"), "jaccard"] == 1.0
    # 相同簇内最近相似方
    row = res["clusters"].set_index("formula_id").loc["A"]
    assert row["nearest_formula"] == "方甲加味" and row["nearest_similarity"] == 1.0


def test_formula_similarity_jaccard_value():
    df = pd.DataFrame({
        "formula_id": ["A", "A", "A", "B", "B"],
        "formula_name": ["x", "x", "x", "y", "y"],
        "herb": ["a", "b", "c", "a", "b"],
    })
    res = rxc.formula_similarity(df)
    # Jaccard = 2 / 3
    assert abs(res["matrix"].loc["A", "B"] - 2 / 3) < 1e-6


def test_affinity_heatmap_generated(tmp_path):
    rec = "ATOM      1  CA  ALA A   1       0.000  -3.500   3.400  1.00 20.00           C\n"
    dock = tmp_path / "docking"
    (dock / "configs").mkdir(parents=True)
    for g, score in (("TP53", -7.2), ("AKT1", -5.1)):
        (dock / f"receptor_{g}.pdb").write_text(rec, "utf-8")
        pdbqt = (
            "MODEL 1\n"
            f"REMARK VINA RESULT:     {score:.3f}      0.000      0.000\n"
            "ATOM      1  O   UNL     1       0.000   2.800   0.000  0.00  0.00    +0.000 OA\n"
            "ENDMDL\n"
        )
        (dock / "configs" / f"{g}__111_out.pdbqt").write_text(pdbqt, "utf-8")
    pd.DataFrame([
        {"gene": "TP53", "compound": "C1", "cid": "111", "receptor": "receptor_TP53.pdb",
         "out_pdbqt": "configs/TP53__111_out.pdbqt"},
        {"gene": "AKT1", "compound": "C1", "cid": "111", "receptor": "receptor_AKT1.pdb",
         "out_pdbqt": "configs/AKT1__111_out.pdbqt"},
    ]).to_csv(dock / "docking_setup.csv", index=False)
    res = dr.analyze_docking(tmp_path)
    assert (tmp_path / "docking" / "analysis" / "affinity_heatmap.png").exists()
    assert any(p.name == "affinity_heatmap.png" for p in res["figures"])
    assert "affinity_heatmap" in res["report_path"].read_text("utf-8")


def test_ui_page_has_new_entries():
    page = ui._PAGE
    assert "对接结果解析" in page and "/api/dock-analyze" in page
    assert "npLib" in page and "Reactome" in page
    assert "rxNorm" in page and "file_base64" in page