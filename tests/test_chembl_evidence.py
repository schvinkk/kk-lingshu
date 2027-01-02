"""ChEMBL 证据来源字段保留测试（完全离线）。"""
from __future__ import annotations

import pandas as pd

from lingshu.sources import chembl


def test_molecule_targets_retains_activity_and_assay_metadata(monkeypatch):
    payload = {
        "activities": [
            {
                "activity_id": 101,
                "document_chembl_id": "CHEMBL_DOC1",
                "target_chembl_id": "CHEMBL_TARGET1",
                "target_pref_name": "Tumor protein p53",
                "pchembl_value": "6.9",
                "standard_type": "IC50",
                "standard_relation": "=",
                "standard_value": "100",
                "standard_units": "nM",
                "assay_chembl_id": "CHEMBL_ASSAY1",
                "assay_description": "Biochemical inhibition assay",
                "assay_type": "B",
                "assay_organism": "Homo sapiens",
                "target_organism": "Homo sapiens",
                "assay_tax_id": 9606,
                "target_tax_id": 9606,
                "bao_label": "BAO_0000219",
                "data_validity_comment": None,
                "potential_duplicate": False,
            },
            {
                "activity_id": 102,
                "document_chembl_id": "CHEMBL_DOC2",
                "target_chembl_id": "CHEMBL_TARGET1",
                "target_pref_name": "Tumor protein p53",
                "pchembl_value": "6.2",
                "standard_type": "Ki",
                "standard_relation": "=",
                "standard_value": "630",
                "standard_units": "nM",
                "assay_chembl_id": "CHEMBL_ASSAY2",
                "assay_description": "Binding assay",
                "assay_type": "B",
                "assay_organism": "Homo sapiens",
                "target_organism": "Homo sapiens",
                "assay_tax_id": 9606,
                "target_tax_id": 9606,
                "bao_label": "BAO_0000219",
                "data_validity_comment": None,
                "potential_duplicate": False,
            },
        ]
    }
    monkeypatch.setattr(chembl, "fetch_json", lambda *args, **kwargs: payload)

    result = chembl.molecule_targets("CHEMBL_MOL1", pchembl_cutoff=5.0)

    assert len(result) == 2  # 同一靶点的不同 activity / assay 记录均保留
    row = result.iloc[0]
    assert result.iloc[0]["activity_id"] == 101
    assert result.iloc[1]["activity_id"] == 102
    assert row["activity_id"] == 101
    assert row["document_chembl_id"] == "CHEMBL_DOC1"
    assert row["assay_chembl_id"] == "CHEMBL_ASSAY1"
    assert row["standard_type"] == "IC50"
    assert row["standard_value"] == "100"
    assert row["standard_units"] == "nM"
    assert row["assay_description"] == "Biochemical inhibition assay"


def test_compound_target_pairs_propagates_evidence_provenance(monkeypatch):
    compounds = pd.DataFrame(
        [{"compound_id": "C001", "name": "Example compound", "smiles": "CCO"}]
    )
    activity = pd.DataFrame(
        [{
            "activity_id": 101,
            "document_chembl_id": "CHEMBL_DOC1",
            "target_chembl_id": "CHEMBL_TARGET1",
            "target_pref_name": "Tumor protein p53",
            "pchembl_value": 6.9,
            "standard_type": "IC50",
            "standard_relation": "=",
            "standard_value": "100",
            "standard_units": "nM",
            "assay_chembl_id": "CHEMBL_ASSAY1",
            "assay_description": "Biochemical inhibition assay",
            "assay_type": "B",
            "assay_organism": "Homo sapiens",
            "target_organism": "Homo sapiens",
            "assay_tax_id": 9606,
            "target_tax_id": 9606,
            "bao_label": "BAO_0000219",
            "data_validity_comment": None,
            "potential_duplicate": False,
        }, {
            "activity_id": 102,
            "document_chembl_id": "CHEMBL_DOC2",
            "target_chembl_id": "CHEMBL_TARGET1",
            "target_pref_name": "Tumor protein p53",
            "pchembl_value": 6.2,
            "standard_type": "Ki",
            "standard_relation": "=",
            "standard_value": "630",
            "standard_units": "nM",
            "assay_chembl_id": "CHEMBL_ASSAY2",
            "assay_description": "Binding assay",
            "assay_type": "B",
            "assay_organism": "Homo sapiens",
            "target_organism": "Homo sapiens",
            "assay_tax_id": 9606,
            "target_tax_id": 9606,
            "bao_label": "BAO_0000219",
            "data_validity_comment": None,
            "potential_duplicate": False,
        }]
    )
    monkeypatch.setattr(chembl, "molecule_by_smiles", lambda smiles: {"chembl_id": "CHEMBL_MOL1"})
    monkeypatch.setattr(chembl, "molecule_targets", lambda *args, **kwargs: activity.copy())
    monkeypatch.setattr(chembl, "target_genes", lambda target_id: ["TP53"])

    result = chembl.compound_target_pairs(compounds)

    assert len(result) == 2  # 同一靶点的两条活性测量分别保存
    row = result.iloc[0]
    assert row["gene"] == "TP53"
    assert result["chembl_activity_id"].tolist() == [101, 102]
    assert row["chembl_document_id"] == "CHEMBL_DOC1"
    assert result.iloc[1]["chembl_document_id"] == "CHEMBL_DOC2"
    assert row["assay_chembl_id"] == "CHEMBL_ASSAY1"
    assert row["standard_type"] == "IC50"
    assert row["standard_value"] == "100"
    assert row["standard_units"] == "nM"
    assert row["evidence"] == "pChEMBL=6.90 IC50"
