"""标准化逐条科研证据记录测试（完全离线）。"""
from __future__ import annotations

import pandas as pd

from lingshu.evidence_records import (
    build_evidence_records,
    summarize_evidence_records,
    validate_evidence_records,
)


def _records():
    return pd.DataFrame([
        {
            "compound_id": "C001", "gene": "TP53", "source": "ChEMBL",
            "evidence": "pChEMBL=6.90 IC50", "chembl_activity_id": 101,
            "chembl_document_id": "CHEMBL_DOC1", "chembl_molecule": "CHEMBL_MOL1",
            "chembl_target": "CHEMBL_TARGET1", "assay_chembl_id": "CHEMBL_ASSAY1",
            "assay_type": "B", "assay_description": "Biochemical inhibition assay",
            "assay_organism": "Homo sapiens", "standard_type": "IC50",
            "standard_relation": "=", "standard_value": "100", "standard_units": "nM",
            "pchembl_value": 6.9, "score": 6.9,
        },
        {
            "compound_id": "C001", "gene": "TP53", "source": "ChEMBL",
            "evidence": "pChEMBL=6.20 Ki", "chembl_activity_id": 102,
            "chembl_document_id": "CHEMBL_DOC2", "chembl_molecule": "CHEMBL_MOL1",
            "chembl_target": "CHEMBL_TARGET1", "assay_chembl_id": "CHEMBL_ASSAY2",
            "assay_type": "B", "assay_description": "Binding assay",
            "assay_organism": "Homo sapiens", "standard_type": "Ki",
            "standard_relation": "=", "standard_value": "630", "standard_units": "nM",
            "pchembl_value": 6.2, "score": 6.2,
        },
        {
            "compound_id": "C002", "gene": "IL6", "source": "SymMap v2.0",
            "evidence": "database association; score=4.2",
        },
    ])


def test_build_evidence_records_preserves_each_source_record():
    records = build_evidence_records(
        _records(), retrieved_at="2027-01-02T00:00:00Z", data_version="chembl-api-v1"
    )
    chembl = records[records["source_database"] == "ChEMBL"]

    assert len(records) == 3
    assert len(chembl) == 2
    assert chembl["source_record_id"].tolist() == ["101", "102"]
    assert chembl["assay_id"].tolist() == ["CHEMBL_ASSAY1", "CHEMBL_ASSAY2"]
    assert chembl["endpoint"].tolist() == ["IC50", "Ki"]
    assert chembl["value"].tolist() == ["100", "630"]
    assert chembl["unit"].tolist() == ["nM", "nM"]
    assert chembl["source_document_id"].tolist() == ["CHEMBL_DOC1", "CHEMBL_DOC2"]
    assert chembl["evidence_grade"].eq("L1_实验实测").all()
    assert chembl["evidence_record_id"].is_unique
    assert records["record_schema_version"].eq("1.0").all()
    assert records["retrieved_at"].eq("2027-01-02T00:00:00Z").all()
    assert records["data_version"].eq("chembl-api-v1").all()


def test_evidence_record_ids_are_stable_across_row_order_and_retrieval_time():
    first = build_evidence_records(
        _records(), retrieved_at="2027-01-02T00:00:00Z", data_version="chembl-api-v1"
    )
    second = build_evidence_records(
        _records().iloc[::-1].reset_index(drop=True),
        retrieved_at="2027-01-03T00:00:00Z",
        data_version="chembl-api-v2",
    )
    a = set(first["evidence_record_id"])
    b = set(second["evidence_record_id"])
    assert a == b


def test_record_summary_counts_records_not_unique_target_pairs():
    records = build_evidence_records(_records())
    summary = summarize_evidence_records(records)
    measured = summary[summary["evidence_grade"] == "L1_实验实测"].iloc[0]
    database = summary[summary["evidence_grade"] == "L2_数据库关联"].iloc[0]

    assert measured["n_records"] == 2
    assert measured["n_compounds"] == 1
    assert measured["n_targets"] == 1
    assert database["n_records"] == 1


def test_record_validation_reports_missing_fields_without_fabrication():
    records = build_evidence_records(_records())
    assert validate_evidence_records(records) == []

    incomplete = records.copy()
    incomplete.loc[0, "source_database"] = ""
    issues = validate_evidence_records(incomplete)
    assert any(i["code"] == "EVIDENCE_FIELD_MISSING" and "source_database" in i["message"] for i in issues)


def test_validation_reports_missing_schema_columns_without_crashing():
    issues = validate_evidence_records(pd.DataFrame([{"compound_id": "C001"}]))
    assert any(i["code"] == "EVIDENCE_SCHEMA_COLUMNS_MISSING" for i in issues)
    assert any(i["code"] == "EVIDENCE_FIELD_MISSING" for i in issues)


def test_validation_reports_blank_and_duplicate_record_ids():
    records = pd.DataFrame([
        {"evidence_record_id": "LER-1", "compound_id": "C001", "gene_symbol": "TP53",
         "source_database": "ChEMBL", "evidence_grade": "L1_实验实测"},
        {"evidence_record_id": "LER-1", "compound_id": "C002", "gene_symbol": "IL6",
         "source_database": "ChEMBL", "evidence_grade": "L1_实验实测"},
        {"evidence_record_id": "", "compound_id": "C003", "gene_symbol": "TNF",
         "source_database": "ChEMBL", "evidence_grade": "L1_实验实测"},
    ])
    issues = validate_evidence_records(records)
    codes = {i["code"] for i in issues}
    assert "DUPLICATE_EVIDENCE_RECORD_ID" in codes
    assert "EVIDENCE_RECORD_ID_MISSING" in codes
