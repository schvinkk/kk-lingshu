"""逐条科研证据记录（Evidence Record）。

目标：将成分—靶点关系背后的来源记录、实验测量、文献、assay 与数据版本
保存为独立、可追溯的记录。证据分级只描述当前可见的来源字段，不替代原始文献审查。
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional

import pandas as pd

from .evidence import LEVEL_L1, LEVEL_L2, LEVEL_L3, LEVEL_L4, classify_pair

SCHEMA_VERSION = "1.0"

EVIDENCE_TYPES = {
    LEVEL_L1: "measured_activity",
    LEVEL_L2: "database_association",
    LEVEL_L3: "computational_prediction",
    LEVEL_L4: "unclassified",
}

LIMITATIONS = {
    LEVEL_L1: "记录包含实验/测量字段；不单独证明体内机制、临床疗效或因果关系。",
    LEVEL_L2: "数据库关联不等于实验验证；应进一步追溯上游文献和数据库证据类型。",
    LEVEL_L3: "计算预测不等于实验结果；需独立实验或其他证据验证。",
    LEVEL_L4: "来源或证据字段不足；不得据此作高可信度机制结论。",
}

COLUMNS = [
    "record_schema_version",
    "evidence_record_id",
    "compound_id",
    "gene_symbol",
    "evidence_grade",
    "evidence_type",
    "source_database",
    "source_record_id",
    "source_document_id",
    "source_doi",
    "compound_source_id",
    "target_source_id",
    "assay_id",
    "assay_type",
    "assay_description",
    "organism",
    "endpoint",
    "relation",
    "value",
    "unit",
    "pchembl_value",
    "source_score",
    "raw_evidence",
    "source_url",
    "retrieved_at",
    "data_version",
    "limitations",
]


def _text(value: Any) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _number(value: Any) -> Optional[float]:
    try:
        if value is None or pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _pick(row: Dict[str, Any], *names: str) -> str:
    for name in names:
        value = _text(row.get(name))
        if value:
            return value
    return ""


def _pick_identifier(row: Dict[str, Any], *names: str) -> str:
    """规范化数值型外部 ID：101.0 → 101；不改变测量值精度。"""
    for name in names:
        raw = row.get(name)
        value = _text(raw)
        if not value:
            continue
        if not isinstance(raw, str):
            try:
                numeric = float(raw)
                if pd.notna(numeric) and numeric.is_integer():
                    return str(int(numeric))
            except (TypeError, ValueError, OverflowError):
                pass
        return value
    return ""


def _record_id(record: Dict[str, Any]) -> str:
    """稳定 ID：优先锚定来源记录身份，不让检索时间或软件运行环境改变 ID。"""
    source_id = _text(record.get("source_record_id"))
    identity_keys = (
        "source_database", "compound_id", "gene_symbol", "source_record_id",
        "source_document_id", "source_doi", "compound_source_id", "target_source_id",
        "assay_id", "assay_type", "endpoint", "relation", "value", "unit",
        "pchembl_value", "raw_evidence",
    )
    identity = {key: record.get(key) for key in identity_keys}
    # 若有明确数据库记录 ID，以上游记录身份 + 化合物/靶点/assay 作为稳定锚点；
    # 无记录 ID 时才回退到可见证据内容的规范化摘要。
    if not source_id:
        identity["assay_description"] = record.get("assay_description")
        identity["organism"] = record.get("organism")
        identity["source_score"] = record.get("source_score")
    payload = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "LER-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def build_evidence_records(
    rows: Optional[pd.DataFrame],
    *,
    retrieved_at: str = "",
    data_version: str = "",
) -> pd.DataFrame:
    """将原始成分—靶点关系转换为逐条证据记录，不折叠不同 assay / activity。

    输入列可以来自 ChEMBL，也可以来自用户导入的数据包。缺少的可选字段留空，
    不自动补造 DOI、实验条件、数据库版本或原始文献位置。
    """
    if rows is None or rows.empty:
        return pd.DataFrame(columns=COLUMNS)

    records: List[Dict[str, Any]] = []
    for row in rows.to_dict("records"):
        source = _pick(row, "source", "source_database")
        raw_evidence = _pick(row, "evidence", "evidence_text")
        grade = classify_pair(source, raw_evidence)

        record: Dict[str, Any] = {
            "record_schema_version": SCHEMA_VERSION,
            "compound_id": _pick(row, "compound_id"),
            "gene_symbol": _pick(row, "gene", "gene_symbol").upper(),
            "evidence_grade": grade,
            "evidence_type": EVIDENCE_TYPES.get(grade, "unclassified"),
            "source_database": source,
            "source_record_id": _pick_identifier(row, "chembl_activity_id", "activity_id", "source_record_id", "record_id"),
            "source_document_id": _pick(row, "chembl_document_id", "document_chembl_id", "source_document_id"),
            "source_doi": _pick(row, "doi", "document_doi", "source_doi"),
            "compound_source_id": _pick(row, "chembl_molecule", "chembl_id", "pubchem_cid", "cid"),
            "target_source_id": _pick(row, "chembl_target", "target_chembl_id", "uniprot_id", "target_id"),
            "assay_id": _pick(row, "assay_chembl_id", "assay_id"),
            "assay_type": _pick(row, "assay_type"),
            "assay_description": _pick(row, "assay_description"),
            "organism": _pick(row, "assay_organism", "target_organism", "organism"),
            "endpoint": _pick(row, "standard_type", "endpoint", "measurement_type"),
            "relation": _pick(row, "standard_relation", "relation"),
            "value": _pick(row, "standard_value", "value", "measurement_value"),
            "unit": _pick(row, "standard_units", "unit", "measurement_unit"),
            "pchembl_value": _number(row.get("pchembl_value")),
            "source_score": _number(row.get("score")),
            "raw_evidence": raw_evidence,
            "source_url": _pick(row, "source_url", "url"),
            "retrieved_at": _pick(row, "retrieved_at") or str(retrieved_at or ""),
            "data_version": _pick(row, "data_version", "source_version") or str(data_version or ""),
            "limitations": LIMITATIONS.get(grade, LIMITATIONS[LEVEL_L4]),
        }
        record["evidence_record_id"] = _record_id(record)
        records.append(record)

    result = pd.DataFrame(records, columns=COLUMNS)
    if not result.empty:
        result = result.drop_duplicates(subset=["evidence_record_id"], keep="first")
        result = result.sort_values(
            ["evidence_grade", "source_database", "compound_id", "gene_symbol", "source_record_id", "assay_id", "evidence_record_id"],
            kind="mergesort",
        ).reset_index(drop=True)
    return result


def summarize_evidence_records(records: Optional[pd.DataFrame]) -> pd.DataFrame:
    """按证据等级汇总原始证据记录数；与去重后的成分—靶点关系数分开统计。"""
    columns = ["evidence_grade", "evidence_type", "n_records", "n_compounds", "n_targets", "sources"]
    if records is None or records.empty:
        return pd.DataFrame(columns=columns)

    rows: List[Dict[str, Any]] = []
    for grade in (LEVEL_L1, LEVEL_L2, LEVEL_L3, LEVEL_L4):
        subset = records[records["evidence_grade"] == grade]
        if subset.empty:
            continue
        rows.append({
            "evidence_grade": grade,
            "evidence_type": EVIDENCE_TYPES[grade],
            "n_records": int(len(subset)),
            "n_compounds": int(subset["compound_id"].astype(str).nunique()),
            "n_targets": int(subset["gene_symbol"].astype(str).nunique()),
            "sources": "; ".join(sorted(x for x in subset["source_database"].astype(str).unique() if x)),
        })
    return pd.DataFrame(rows, columns=columns)


def validate_evidence_records(records: Optional[pd.DataFrame]) -> List[Dict[str, str]]:
    """返回可审计的数据质量问题；只报告，不自动补写或改判。"""
    if records is None or records.empty:
        return [{"code": "EVIDENCE_RECORDS_EMPTY", "severity": "warning",
                 "message": "没有可检查的逐条证据记录。"}]

    issues: List[Dict[str, str]] = []
    required_columns = ("evidence_record_id", "compound_id", "gene_symbol", "source_database", "evidence_grade")
    missing_columns = [column for column in required_columns if column not in records.columns]
    if missing_columns:
        issues.append({
            "code": "EVIDENCE_SCHEMA_COLUMNS_MISSING",
            "severity": "error",
            "message": "缺少必需字段列：" + ", ".join(missing_columns),
        })
    if "evidence_record_id" in records.columns:
        ids = records["evidence_record_id"].fillna("").astype(str).str.strip()
        if ids.eq("").any():
            issues.append({"code": "EVIDENCE_RECORD_ID_MISSING", "severity": "error",
                           "message": f"证据记录 ID 缺失 {int(ids.eq('').sum())} 条。"})
        if ids[ids.ne("")].duplicated().any():
            issues.append({"code": "DUPLICATE_EVIDENCE_RECORD_ID", "severity": "error",
                           "message": "证据记录 ID 重复。"})
    for column in ("compound_id", "gene_symbol", "source_database", "evidence_grade"):
        if column in records.columns:
            missing = int(records[column].fillna("").astype(str).str.strip().eq("").sum())
            if missing:
                issues.append({"code": "EVIDENCE_FIELD_MISSING", "severity": "warning",
                               "message": f"{column} 缺失 {missing} 条记录。"})
    invalid = []
    if "evidence_grade" in records.columns:
        invalid = sorted(set(records["evidence_grade"].dropna().astype(str)) - {
            LEVEL_L1, LEVEL_L2, LEVEL_L3, LEVEL_L4
        })
    if invalid:
        issues.append({"code": "EVIDENCE_GRADE_INVALID", "severity": "error",
                       "message": "存在未知证据等级：" + ", ".join(invalid)})
    return issues
