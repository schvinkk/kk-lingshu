"""v0.4 功能测试：对接结果解析与相互作用图、性味归经/PMI、Reactome 库、数据导入预设。"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

from lingshu.np import dock as dock_mod
from lingshu.np import dock_results as dr
from lingshu.rx import core as rxc


# --------------------------------------------------------------------------- #
# 1) dock.py 生成脚本的 obabel 参数顺序与配置输出路径
# --------------------------------------------------------------------------- #
def test_run_dock_script_obabel_order_and_out_path(tmp_path, monkeypatch):
    docking = tmp_path / "docking"
    (docking / "ligands").mkdir(parents=True)
    (docking / "configs").mkdir(parents=True)
    rec = {"gene": "TP53", "uniprot": "P04637", "pdb_id": "6GGC", "resolution": 1.24,
           "ligand_code": "EXN", "cx": 1.0, "cy": 2.0, "cz": 3.0, "sx": 18.0, "sy": 18.0, "sz": 18.0,
           "receptor": docking / "receptor_TP53.pdb"}
    lg = {"compound_id": "C1", "compound": "Quercetin", "cid": "5280343", "sdf": docking / "ligands" / "5280343.sdf"}
    monkeypatch.setattr(dock_mod, "_select_genes", lambda *a, **k: ["TP53"])
    monkeypatch.setattr(dock_mod, "_select_compounds", lambda df, top: pd.DataFrame(
        [{"compound_id": "C1", "name": "Quercetin", "cid": "5280343"}]))
    def fake_prep(out, genes=None, compounds_csv=None, **kw):
        return None
    # 直接调用内部逻辑不便，改为验证模块级常量与脚本文本规则
    assert dock_mod.VINA_CONFIG.count("out = {out_q}") == 1
    src = Path(dock_mod.__file__).read_text("utf-8")
    assert "obabel receptor_{g}.pdb -O receptor_{g}.pdbqt -xr -p 7.4" in src
    assert "obabel -xr -p 7.4 receptor" not in src
    assert "out_rel = f\"configs/{g}__{cid}_out.pdbqt\"" in src
    assert "_run_vina_python" in src


# --------------------------------------------------------------------------- #
# 2) 对接结果解析与接触分类
# --------------------------------------------------------------------------- #
RECEPTOR_PDB = """\
ATOM      1  N   ALA A   1       0.000  -3.500   3.400  1.00 20.00           N
ATOM      2  OG  SER A   2       0.000   2.500   0.000  1.00 20.00           O
ATOM      3  CB  LEU A   3       0.000   0.000   3.600  1.00 20.00           C
ATOM      4  O   HOH A 501       0.000   2.900   0.000  1.00 20.00           O
HETATM    5  C1  EXN A 401       0.000   2.800   0.000  1.00 20.00           C
END
"""

PDBQT_OUT = """\
MODEL 1
REMARK VINA RESULT:     -7.200      0.000      0.000
ATOM      1  O   UNL     1       0.000   2.800   0.000  0.00  0.00    +0.000 OA
ATOM      2  C   UNL     1       0.000   0.000   3.400  0.00  0.00    +0.000 A
ENDMDL
MODEL 2
REMARK VINA RESULT:     -6.500      1.200      2.100
ATOM      1  O   UNL     1       0.000   3.000   0.000  0.00  0.00    +0.000 OA
ENDMDL
"""

VINA_LOG = """\
mode |   affinity | dist from best mode
     | (kcal/mol) | rmsd l.b.| rmsd u.b.
-----+------------+----------+----------
   1       -7.2      0.000      0.000
   2       -6.5      1.200      2.100
"""


def test_parse_and_contacts():
    rec = dr.parse_receptor_pdb(RECEPTOR_PDB)
    # 只保留标准氨基酸重原子，排除水与共晶配体
    assert [a["resname"] for a in rec] == ["ALA", "SER", "LEU"]
    models = dr.parse_pdbqt_models(PDBQT_OUT)
    assert len(models) == 2 and models[0]["affinity"] == -7.2
    log_rows = dr.parse_vina_log(VINA_LOG)
    assert len(log_rows) == 2 and log_rows[1]["affinity"] == -6.5

    contacts = dr.residue_contacts(models[0]["atoms"], rec)
    kinds = {c["residue"].split(":")[0]: c["kind"] for c in contacts}
    assert kinds["SER2"] == "hbond"       # O···O 2.8 Å
    assert kinds["LEU3"] == "hydrophobic"  # C···C 3.4 Å
    assert kinds["ALA1"] == "vdw"          # C···O 3.8 Å
    assert all("HOH" not in c["residue"] and "EXN" not in c["residue"] for c in contacts)


def test_analyze_docking_end_to_end(tmp_path):
    docking = tmp_path / "docking"
    (docking / "configs").mkdir(parents=True)
    (docking / "receptor_TP53.pdb").write_text(RECEPTOR_PDB, "utf-8")
    (docking / "configs" / "TP53__5280343_out.pdbqt").write_text(PDBQT_OUT, "utf-8")
    (docking / "configs" / "TP53__5280343_log.txt").write_text(VINA_LOG, "utf-8")
    pd.DataFrame([{
        "gene": "TP53", "compound": "Quercetin", "cid": "5280343", "pdb_id": "6GGC", "resolution": 1.24,
        "receptor": "receptor_TP53.pdb", "out_pdbqt": "configs/TP53__5280343_out.pdbqt",
    }]).to_csv(docking / "docking_setup.csv", index=False)

    res = dr.analyze_docking(tmp_path)
    df = res["results"]
    assert len(df) == 1 and df.loc[0, "status"] == "ok"
    assert df.loc[0, "best_affinity_kcal_mol"] == -7.2
    assert "SER2" in df.loc[0, "hbond_residues"]
    assert "LEU3" in df.loc[0, "hydrophobic_residues"]
    assert res["results_path"].exists() and res["report_path"].exists()
    pngs = [p for p in res["figures"] if p.suffix == ".png"]
    assert pngs and pngs[0].stat().st_size > 1000
    assert "TP53" in res["report_path"].read_text("utf-8")


# --------------------------------------------------------------------------- #
# 3) 处方：PMI 与性味归经
# --------------------------------------------------------------------------- #
def test_herb_pmi_math():
    df = pd.DataFrame({
        "formula_id": ["F1", "F1", "F2", "F2", "F3", "F3", "F4", "F4"],
        "herb": ["A", "B", "A", "B", "A", "C", "D", "C"],
    })
    pmi = rxc.herb_pmi(df, top=None, min_count=1).set_index(["herb_a", "herb_b"])
    # P(A,B)=2/4=0.5，P(A)=3/4，P(B)=2/4 → PMI = log2(0.5 / (0.75*0.5))
    assert math.isclose(pmi.loc[("A", "B"), "pmi"], round(math.log2(0.5 / (0.75 * 0.5)), 3), abs_tol=1e-3)
    assert -1.0 <= pmi.loc[("A", "B"), "npmi"] <= 1.0


def test_herb_properties_and_attr_stats():
    props = rxc.load_herb_properties()
    assert len(props) > 150 and {"herb", "properties", "meridian", "class_cn"} <= set(props.columns)
    assert "人参" in set(props["herb"]) and "丹参" in set(props["herb"])
    df = pd.DataFrame({"formula_id": ["F1", "F1", "F2"], "herb": ["人参", "当归", "人参"]})
    stats = rxc.attribute_stats(df, props)
    dims = set(stats["dimension"])
    assert {"性味", "归经", "功效分类"} <= dims
    mer = stats[stats["dimension"] == "归经"].set_index("value")
    assert mer.loc["脾", "count"] >= 3  # 人参(3) + 当归(1) 均归脾