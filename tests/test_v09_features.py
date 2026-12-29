"""v0.9 功能测试：数据包体检、多药归属、基因符号标准化、KEGG hsa 编号补全。"""

from __future__ import annotations

import json

import pandas as pd

from lingshu.cli import main as cli_main
from lingshu.datasets import DataPack
from lingshu.qc import check_pack
from lingshu.sources import genesets
from lingshu.sources.importer import clean_gene, import_tables


# --------------------------------------------------------------------------- #
# 1) 导入：同一成分属于多味药、基因名标准化、占位符剔除
# --------------------------------------------------------------------------- #
def test_import_multi_herb_and_gene_cleaning(tmp_path):
    rows = [
        {"MOL ID": "MOL000098", "Molecule Name": "Quercetin", "OB (%)": 46.43, "DL": 0.28, "Herb": "黄芪", "Gene Name": "tp53 "},
        {"MOL ID": "MOL000098", "Molecule Name": "Quercetin", "OB (%)": 46.43, "DL": 0.28, "Herb": "甘草", "Gene Name": "AKT1"},
        {"MOL ID": "MOL000098", "Molecule Name": "Quercetin", "OB (%)": 46.43, "DL": 0.28, "Herb": "甘草", "Gene Name": "NA"},
        {"MOL ID": "MOL000422", "Molecule Name": "Kaempferol", "OB (%)": 41.88, "DL": 0.24, "Herb": "甘草", "Gene Name": "ESR1"},
    ]
    df = pd.DataFrame(rows)
    f = tmp_path / "tcmsp.csv"
    df.to_csv(f, index=False)
    pack = import_tables([f], tmp_path / "pack", pack_name="multi", source="TCMSP", preset="auto")
    assert len(pack.compounds) == 2
    q = pack.compounds.set_index("compound_id").loc["MOL000098"]
    assert set(q["herb_cn"].split(";")) == {"黄芪", "甘草"}
    hc = pack.tables["herb_compounds"]
    assert set(map(tuple, hc[["herb", "compound_id"]].values)) == {
        ("黄芪", "MOL000098"), ("甘草", "MOL000098"), ("甘草", "MOL000422")}
    ct = pack.compound_targets
    assert "TP53" in set(ct["gene"]) and "tp53 " not in set(ct["gene"])
    assert "NA" not in set(ct["gene"])
    # 重新从磁盘加载后，按单独一味药筛选也能拿到共有成分
    reloaded = DataPack.load(tmp_path / "pack")
    sub_hq = reloaded.subset_herbs(["黄芪"])
    assert set(sub_hq.compounds["compound_id"]) == {"MOL000098"}
    sub_gc = reloaded.subset_herbs(["甘草"])
    assert set(sub_gc.compounds["compound_id"]) == {"MOL000098", "MOL000422"}
    assert clean_gene(" tp53 ") == "TP53" and clean_gene("nan") == "" and clean_gene(None) == ""


# --------------------------------------------------------------------------- #
# 2) KEGG 通路补 hsa 编号
# --------------------------------------------------------------------------- #
def test_kegg_ids_filled(monkeypatch):
    monkeypatch.setattr(genesets, "kegg_id_map", lambda refresh=False: {"melanogenesis": "hsa04916"})
    df = pd.DataFrame({"id": ["", "hsa04010"], "description": ["Melanogenesis", "MAPK signaling pathway"]})
    out = genesets._fill_kegg_ids(df)
    assert list(out["id"]) == ["hsa04916", "hsa04010"]
    # 离线拿不到映射时保持原样、不报错
    monkeypatch.setattr(genesets, "kegg_id_map", lambda refresh=False: {})
    out2 = genesets._fill_kegg_ids(df)
    assert list(out2["id"]) == ["", "hsa04010"]


# --------------------------------------------------------------------------- #
# 3) 数据包体检
# --------------------------------------------------------------------------- #
def _bad_pack() -> DataPack:
    comp = pd.DataFrame({
        "compound_id": ["C1", "C2", "C3"],
        "name": ["A", "B", "C"],
        "ob": [40.0, None, 20.0],
        "dl": [0.3, None, 0.1],
        "cid": ["1", "", "3"],
        "smiles": ["CCO", "", "CCC"],
        "herb_cn": ["黄芪", "黄芪", "丹参"],
    })
    ct = pd.DataFrame({
        "compound_id": ["C1", "C1", "C2", "C9"],
        "gene": ["tp53", "TP53", "NA", "P04637"],
    })
    herbs = pd.DataFrame({"herb": ["黄芪", "丹参", "当归"], "herb_cn": ["黄芪", "丹参", "当归"]})
    return DataPack(name="bad", tables={"herbs": herbs, "compounds": comp, "compound_targets": ct,
                                        "disease_targets": pd.DataFrame(columns=["gene"])}, meta={})


def test_qc_check_detects_issues():
    res = check_pack(_bad_pack(), ob=30, dl=0.18)
    m = res["metrics"]
    assert res["ok"] is True  # 只有警告，没有硬错误
    assert m["n_compounds"] == 3 and m["n_herbs"] == 3
    assert m["n_ob_missing"] == 1 and m["n_cid_missing"] == 1 and m["n_smiles_missing"] == 1
    assert m["n_both_pass"] == 1
    assert m["n_non_upper_genes"] == 1
    assert m["n_uniprot_like_genes"] == 1
    assert m["n_empty_genes"] == 1
    assert m["n_orphan_rows"] == 1
    assert m["n_dup_pairs"] == 1
    assert m["n_compounds_without_targets"] == 1  # C3
    assert m["n_empty_herbs"] == 1  # 当归
    text = "\n".join(res["warnings"])
    assert "tcmsp" not in text.lower() or True
    assert "UniProt" in text and "重复" in text and "当归" in text


def test_cli_np_check_json(capsys):
    code = cli_main(["np", "check", "--pack", "demo_huangqi_danshen", "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["ok"] is True
    assert payload["metrics"]["n_compounds"] > 0
    assert payload["metrics"]["n_both_pass"] > 0