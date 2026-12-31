"""ethnic_record / 药味 / 跨体系映射 数据契约与门禁。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from . import vocab

SYSTEM_REQUIRED = "SYSTEM_REQUIRED"
CONTROLLED_VOCAB_VIOLATION = "CONTROLLED_VOCAB_VIOLATION"
TERM_UNANCHORED = "TERM_UNANCHORED"
TERM_STANDARD_VERSION_REQUIRED = "TERM_STANDARD_VERSION_REQUIRED"
MAPPING_BASIS_REQUIRED = "MAPPING_BASIS_REQUIRED"
EQUIVALENCE_BASIS_REQUIRED = "EQUIVALENCE_BASIS_REQUIRED"
PARTIAL_DIFFERENCES_REQUIRED = "PARTIAL_DIFFERENCES_REQUIRED"
SOURCE_UNVERIFIED = "SOURCE_UNVERIFIED"
RECORD_FIELD_REQUIRED = "RECORD_FIELD_REQUIRED"
DUPLICATE_RECORD_ID = "DUPLICATE_RECORD_ID"
MAPPING_TYPE_INVALID = "MAPPING_TYPE_INVALID"
LOW_CONFIDENCE_MAPPING_FORBIDDEN = "LOW_CONFIDENCE_MAPPING_FORBIDDEN"

RECORD_COLUMNS = [
    "record_id", "system", "disease_name_native", "disease_name_translit", "disease_term_source",
    "syndrome_name_native", "syndrome_name_translit", "syndrome_term_source",
    "theoretical_framework", "formula_name_native", "formula_name_translit",
    "treatment_principle_native", "treatment_principle_source",
    "source_text", "recorder", "reviewer", "term_standard_version",
]
HERB_COLUMNS = ["record_id", "native_name", "translit", "tcm_name", "botanical_name",
                "mapping_status", "mapping_basis", "taxon_id"]
MAPPING_COLUMNS = ["source_system", "source_term", "target_system", "target_term", "mapping_type",
                   "mapping_basis", "confidence", "differences", "source_ref"]

_SHEETS = {"records": ["记录表", "records", "民族医记录", "ethnic_record"],
           "herbs": ["药味表", "herbs", "药味"],
           "mappings": ["映射表", "mappings", "跨体系映射"]}


def _s(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and pd.isna(v):
        return ""
    return str(v).strip()


def split_list(v: Any) -> List[str]:
    return [x.strip() for x in re.split(r"[|｜、;；]+", _s(v)) if x.strip()]


def read_ethnic(path: str | Path) -> Dict[str, Any]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"找不到民族医数据文件：{p}")
    suf = p.suffix.lower()
    if suf == ".json":
        import json
        d = json.loads(p.read_text(encoding="utf-8"))
        return {"records": [dict(r) for r in d.get("records", [])],
                "herbs": [dict(r) for r in d.get("herbs", [])],
                "mappings": [dict(r) for r in d.get("mappings", [])],
                "source": str(p)}
    if suf == ".csv":
        df = pd.read_csv(p, dtype=str).fillna("")
        return {"records": df.to_dict("records"), "herbs": [], "mappings": [], "source": str(p)}
    if suf in (".xlsx", ".xls"):
        xls = pd.ExcelFile(p)
        out: Dict[str, Any] = {"source": str(p), "sheets": list(xls.sheet_names)}
        for key, aliases in _SHEETS.items():
            sh = None
            for a in aliases:
                for s in xls.sheet_names:
                    if s.strip().lower() == a.lower() or a in s:
                        sh = s
                        break
                if sh:
                    break
            out[key] = pd.read_excel(xls, sheet_name=sh, dtype=str).fillna("").to_dict("records") if sh else []
        return out
    raise ValueError(f"不支持的文件类型：{suf}（支持 .xlsx / .xls / .csv / .json）")


@dataclass
class Issue:
    code: str
    message: str
    scope: str = "records"
    ref: str = ""
    severity: str = "block"

    def as_dict(self) -> Dict[str, str]:
        return {"code": self.code, "message": self.message, "scope": self.scope,
                "ref": self.ref, "severity": self.severity}


@dataclass
class Contract:
    records: List[Dict[str, str]] = field(default_factory=list)
    herbs: List[Dict[str, str]] = field(default_factory=list)
    mappings: List[Dict[str, str]] = field(default_factory=list)
    issues: List[Issue] = field(default_factory=list)
    source: str = ""

    @property
    def blocks(self) -> List[Issue]:
        return [i for i in self.issues if i.severity == "block"]

    @property
    def warnings(self) -> List[Issue]:
        return [i for i in self.issues if i.severity == "warn"]

    @property
    def ok(self) -> bool:
        return len(self.blocks) == 0


def validate(data: Dict[str, Any], framework_extra: Optional[Dict[str, List[str]]] = None) -> Contract:
    c = Contract(source=str(data.get("source", "")))
    seen: Dict[str, int] = {}

    for row in data.get("records", []):
        r = {k: _s(row.get(k)) for k in RECORD_COLUMNS if k in row or k in RECORD_COLUMNS}
        rid = _s(row.get("record_id"))
        r["record_id"] = rid
        sysname = _s(row.get("system")).lower()

        if not rid:
            c.issues.append(Issue(RECORD_FIELD_REQUIRED, "缺少 record_id", ref=""))
        elif rid in seen:
            c.issues.append(Issue(DUPLICATE_RECORD_ID, f"{rid}：record_id 重复", ref=rid))
        seen[rid] = seen.get(rid, 0) + 1

        if not sysname:
            c.issues.append(Issue(SYSTEM_REQUIRED, f"{rid or '?'}：system 为空（SYSTEM_REQUIRED）", ref=rid))
        elif sysname not in vocab.SYSTEMS:
            c.issues.append(Issue(CONTROLLED_VOCAB_VIOLATION,
                                  f"{rid}：system『{sysname}』不在支持列表（tibetan/mongolian/uyghur/dai/other）", ref=rid))
        else:
            r["system"] = sysname

        if not r.get("disease_term_source"):
            c.issues.append(Issue(TERM_UNANCHORED, f"{rid}：disease_term_source 为空（TERM_UNANCHORED）", ref=rid))
        if r.get("syndrome_name_native") and not r.get("syndrome_term_source"):
            c.issues.append(Issue(TERM_UNANCHORED, f"{rid}：有证候名但 syndrome_term_source 为空（TERM_UNANCHORED）", ref=rid))
        if not r.get("term_standard_version"):
            c.issues.append(Issue(TERM_STANDARD_VERSION_REQUIRED,
                                  f"{rid}：term_standard_version 为空（TERM_STANDARD_VERSION_REQUIRED）", ref=rid))

        # 理论框架（受控词表，系统专属）
        fw_raw = _s(row.get("theoretical_framework"))
        toks = vocab.normalize_framework(sysname, fw_raw) if sysname in vocab.SYSTEMS else []
        allowed = set(vocab.framework_terms(sysname, framework_extra)) | set(vocab.SYSTEMS.get(sysname, {}).get("aliases", {}).keys())  # type: ignore[union-attr]
        bad = [t for t in toks if t not in allowed] if sysname in vocab.SYSTEMS else []
        # 中医框架词直接判违规（E2）
        tcm_hits = [t for t in split_list(fw_raw) if t in vocab.TCM_FRAMEWORK_WORDS]
        if not fw_raw:
            c.issues.append(Issue(CONTROLLED_VOCAB_VIOLATION, f"{rid}：theoretical_framework 为空", ref=rid))
        elif bad or tcm_hits:
            c.issues.append(Issue(CONTROLLED_VOCAB_VIOLATION,
                                  f"{rid}：theoretical_framework『{fw_raw}』不在 {sysname} 受控词表"
                                  f"（违规：{'、'.join(bad + tcm_hits)}）", ref=rid))
        r["theoretical_framework"] = "|".join(toks) if toks else fw_raw

        # 典籍定位
        st = r.get("source_text", "")
        if not st or len(st) < 6:
            c.issues.append(Issue(SOURCE_UNVERIFIED,
                                  f"{rid}：source_text 缺失或无章节定位，标注 source_unverified（该记录不能用于下游映射）",
                                  ref=rid, severity="warn"))
            r["source_unverified"] = "1"
        else:
            r["source_unverified"] = "0"

        for f in ("recorder", "reviewer"):
            if not r.get(f):
                c.issues.append(Issue(RECORD_FIELD_REQUIRED, f"{rid}：缺少 {f}", ref=rid, severity="warn"))
        c.records.append(r)

    valid_ids = {r["record_id"] for r in c.records}
    for row in data.get("herbs", []):
        h = {k: _s(row.get(k)) for k in HERB_COLUMNS if k in row}
        h["mapping_status"] = (h.get("mapping_status") or "").lower()
        if not h.get("native_name"):
            c.issues.append(Issue(RECORD_FIELD_REQUIRED, f"药味缺少 native_name（record {h.get('record_id', '?')}）",
                                  scope="herbs", ref=h.get("record_id", "")))
        if h.get("record_id") and h["record_id"] not in valid_ids:
            c.issues.append(Issue(RECORD_FIELD_REQUIRED,
                                  f"药味 {h.get('native_name')} 的 record_id『{h['record_id']}』不存在",
                                  scope="herbs", ref=h.get("record_id", ""), severity="warn"))
        if h["mapping_status"] and h["mapping_status"] not in vocab.MAPPING_STATUS:
            c.issues.append(Issue(CONTROLLED_VOCAB_VIOLATION,
                                  f"药味 {h.get('native_name')}：mapping_status『{h['mapping_status']}』非法（mapped/partial/unmapped）",
                                  scope="herbs", ref=h.get("record_id", "")))
        if h["mapping_status"] == "mapped" and not h.get("mapping_basis"):
            c.issues.append(Issue(MAPPING_BASIS_REQUIRED,
                                  f"药味 {h.get('native_name')}：mapping_status=mapped 但 mapping_basis 为空（MAPPING_BASIS_REQUIRED）",
                                  scope="herbs", ref=h.get("record_id", "")))
        c.herbs.append(h)

    for row in data.get("mappings", []):
        m = {k: _s(row.get(k)) for k in MAPPING_COLUMNS if k in row}
        m["mapping_type"] = (m.get("mapping_type") or "").lower()
        m["confidence"] = (m.get("confidence") or "").lower()
        tag = f"{m.get('source_system')}:{m.get('source_term')}→{m.get('target_system')}:{m.get('target_term')}"
        mt = m["mapping_type"]
        if mt not in vocab.MAPPING_TYPES:
            c.issues.append(Issue(MAPPING_TYPE_INVALID,
                                  f"映射 {tag}：mapping_type『{mt or '空'}』非法（equivalent/partial/analogous/unmapped）",
                                  scope="mappings", ref=tag))
        if m["confidence"] and m["confidence"] not in vocab.CONFIDENCE:
            c.issues.append(Issue(CONTROLLED_VOCAB_VIOLATION,
                                  f"映射 {tag}：confidence『{m['confidence']}』非法（high/medium/low）",
                                  scope="mappings", ref=tag))
        basis = m.get("mapping_basis", "")
        if mt == "equivalent" and not basis:
            c.issues.append(Issue(EQUIVALENCE_BASIS_REQUIRED,
                                  f"映射 {tag}：mapping_type=equivalent 但 mapping_basis 为空（EQUIVALENCE_BASIS_REQUIRED）",
                                  scope="mappings", ref=tag))
        if mt in ("partial", "analogous") and not basis:
            c.issues.append(Issue(MAPPING_BASIS_REQUIRED,
                                  f"映射 {tag}：mapping_type={mt} 但 mapping_basis 为空（MAPPING_BASIS_REQUIRED）",
                                  scope="mappings", ref=tag))
        diffs = split_list(m.get("differences"))
        if mt in ("partial", "analogous") and not diffs:
            c.issues.append(Issue(PARTIAL_DIFFERENCES_REQUIRED,
                                  f"映射 {tag}：mapping_type={mt} 必须并列 differences（差异维度）",
                                  scope="mappings", ref=tag))
        m["differences_list"] = "|".join(diffs)
        # 派生：能否用于下游（不采信输入列，一律由规则推导）
        usable = (mt in ("equivalent", "partial") and m["confidence"] in ("high", "medium")
                  and bool(basis) and (mt != "equivalent" or bool(basis)))
        if mt == "unmapped":
            usable = False
        m["usable_for_downstream"] = "1" if usable else "0"
        m["confidence"] = m["confidence"] or "low"
        c.mappings.append(m)
    return c


def downstream_gate(compiled_mappings: List[Dict[str, Any]], requested_terms: Optional[List[str]] = None) -> Dict[str, Any]:
    """下游使用前的硬门禁（E6）：低置信度/analogous/unmapped 映射不得进入下游计算。"""
    bad = []
    for m in compiled_mappings:
        terms = {str(m.get("source_term", "")), str(m.get("target_term", ""))}
        if requested_terms and not (terms & set(requested_terms)):
            continue
        if not m.get("usable_for_downstream"):
            bad.append(m)
    if bad:
        return {"ok": False, "error_code": LOW_CONFIDENCE_MAPPING_FORBIDDEN,
                "message": "存在低置信度 / analogous / unmapped 映射被请求用于下游计算，拒绝（LOW_CONFIDENCE_MAPPING_FORBIDDEN）",
                "blocked": [{"source_term": m.get("source_term"), "target_term": m.get("target_term"),
                             "mapping_type": m.get("mapping_type"), "confidence": m.get("confidence")} for m in bad]}
    return {"ok": True, "blocked": []}
