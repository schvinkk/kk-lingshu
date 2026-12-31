"""tcm_case 数据契约：读表 + 门禁校验（硬阻断 / 警告）。"""

from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from . import vocab

# 错误码（与策划书一致）
DEIDENTIFICATION_REQUIRED = "DEIDENTIFICATION_REQUIRED"
ETHICS_APPROVAL_REQUIRED = "ETHICS_APPROVAL_REQUIRED"
SYNDROME_TERM_UNANCHORED = "SYNDROME_TERM_UNANCHORED"
CONTROLLED_VOCAB_VIOLATION = "CONTROLLED_VOCAB_VIOLATION"
TERM_LIBRARY_VERSION_REQUIRED = "TERM_LIBRARY_VERSION_REQUIRED"
PATHOGENESIS_CHAIN_MISSING = "PATHOGENESIS_CHAIN_MISSING"
SYMPTOMS_MISSING = "SYMPTOMS_MISSING"
DEVICE_UNRECORDED = "DEVICE_UNRECORDED"
CONSTITUTION_MISSING = "CONSTITUTION_MISSING"
OUTCOME_MISSING = "OUTCOME_MISSING"
HERB_UNMAPPED = "HERB_UNMAPPED"
DUPLICATE_CASE_ID = "DUPLICATE_CASE_ID"

HARD_CODES = {DEIDENTIFICATION_REQUIRED, ETHICS_APPROVAL_REQUIRED, SYNDROME_TERM_UNANCHORED,
              CONTROLLED_VOCAB_VIOLATION, TERM_LIBRARY_VERSION_REQUIRED, DUPLICATE_CASE_ID}

CASE_COLUMNS = [
    "case_id", "project_id", "source_type", "collection_date", "collector", "deidentified",
    "ethics_approval", "syndrome_raw", "syndrome_standard", "syndrome_mapping_basis",
    "syndrome_mapping_reviewer", "pathogenesis_completeness", "tongue_body", "tongue_coating",
    "pulse_position", "pulse_rate", "pulse_strength", "pulse_shape", "tongue_pulse_device",
    "constitution_type", "constitution_scale_version", "formula_name", "formula_herbs",
    "syndrome_score_scale", "mcid",
]

SHEET_ALIASES = {
    "cases": ["病例表", "cases", "病例", "tcm_case"],
    "symptoms": ["症状表", "symptoms", "症状"],
    "outcomes": ["疗效表", "outcomes", "疗效"],
    "constitution": ["体质得分表", "constitution_scores", "体质得分"],
}

_TRUE = {"是", "1", "true", "y", "yes", "已脱敏", "t"}
_FALSE = {"否", "0", "false", "n", "no", "未脱敏", "f", ""}


def _s(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and pd.isna(v):
        return ""
    return str(v).strip()


def parse_bool(v: Any) -> Optional[bool]:
    s = _s(v).lower()
    if s in _TRUE:
        return True
    if s in _FALSE:
        return False if s else None
    return None


def _find_sheet(xls: pd.ExcelFile, key: str) -> Optional[str]:
    for cand in SHEET_ALIASES[key]:
        for sh in xls.sheet_names:
            if sh.strip().lower() == cand.lower() or cand in sh:
                return sh
    return None


def read_cases(path: str | Path) -> Dict[str, Any]:
    """读取病例数据。

    支持：
    - .xlsx/.xls：多 sheet（病例表 / 症状表 / 疗效表 / 体质得分表，名称可含关键字）
    - .csv：单表病例表（无症状/疗效数据）
    - .json：{"cases":[...], "symptoms":[...], "outcomes":[...], "constitution_scores":[...]}
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"找不到病例文件：{p}")
    suffix = p.suffix.lower()
    if suffix == ".json":
        import json
        data = json.loads(p.read_text(encoding="utf-8"))
        return {
            "cases": [dict(r) for r in data.get("cases", [])],
            "symptoms": [dict(r) for r in data.get("symptoms", [])],
            "outcomes": [dict(r) for r in data.get("outcomes", [])],
            "constitution": [dict(r) for r in data.get("constitution_scores", []) or data.get("constitution", [])],
            "sheets": ["json"], "source": str(p),
        }
    if suffix == ".csv":
        df = pd.read_csv(p, dtype=str).fillna("")
        return {"cases": df.to_dict("records"), "symptoms": [], "outcomes": [],
                "constitution": [], "sheets": ["csv"], "source": str(p)}
    if suffix in (".xlsx", ".xls"):
        xls = pd.ExcelFile(p)
        out: Dict[str, Any] = {"sheets": list(xls.sheet_names), "source": str(p)}
        for key in ("cases", "symptoms", "outcomes", "constitution"):
            sh = _find_sheet(xls, key)
            if sh is None:
                out[key] = []
            else:
                df = pd.read_excel(xls, sheet_name=sh, dtype=str).fillna("")
                out[key] = df.to_dict("records")
        return out
    raise ValueError(f"不支持的病例文件类型：{suffix}（支持 .xlsx / .xls / .csv / .json）")


@dataclass
class Issue:
    code: str
    message: str
    case_id: str = ""
    severity: str = "block"   # block / warn
    scope: str = "pipeline"   # pipeline / formula_match

    def as_dict(self) -> Dict[str, str]:
        return {"code": self.code, "message": self.message, "case_id": self.case_id,
                "severity": self.severity, "scope": self.scope}


@dataclass
class CaseRecord:
    case_id: str
    raw: Dict[str, Any]
    symptoms: List[Dict[str, str]] = field(default_factory=list)
    blocked: bool = False

    def get(self, key: str, default: str = "") -> str:
        return _s(self.raw.get(key, default))


@dataclass
class ContractResult:
    records: List[CaseRecord] = field(default_factory=list)
    issues: List[Issue] = field(default_factory=list)
    n_input: int = 0
    source: str = ""

    @property
    def blocks(self) -> List[Issue]:
        return [i for i in self.issues if i.severity == "block"]

    @property
    def warnings(self) -> List[Issue]:
        return [i for i in self.issues if i.severity == "warn"]

    @property
    def usable(self) -> List[CaseRecord]:
        return [r for r in self.records if not r.blocked]

    @property
    def ok(self) -> bool:
        return len(self.blocks) == 0


def _default_syndrome_index(syndrome_lib: Optional[Dict[str, Any]]) -> Dict[str, str]:
    if not syndrome_lib:
        return {}
    return syndrome_lib.get("index", {})


def validate(data: Dict[str, Any], syndrome_lib: Optional[Dict[str, Any]] = None,
             today: Optional[str] = None) -> ContractResult:
    """按 1.1 节字段规则逐条校验，返回契约结果（不修改输入）。"""
    res = ContractResult(n_input=len(data.get("cases", [])), source=str(data.get("source", "")))
    idx = _default_syndrome_index(syndrome_lib)
    if syndrome_lib is not None and not syndrome_lib.get("version"):
        res.issues.append(Issue(TERM_LIBRARY_VERSION_REQUIRED,
                                "证候标准术语库缺少版本号，无法确认判定依据的版本（TERM_LIBRARY_VERSION_REQUIRED）"))

    # 症状按 case_id 归组
    sym_by_case: Dict[str, List[Dict[str, str]]] = {}
    for row in data.get("symptoms", []):
        cid = _s(row.get("case_id"))
        term = _s(row.get("term") or row.get("症状") or row.get("symptom"))
        if not cid or not term:
            continue
        sym_by_case.setdefault(cid, []).append({
            "term": term, "severity": _s(row.get("severity")), "frequency": _s(row.get("frequency")),
            "duration": _s(row.get("duration")), "onset": _s(row.get("onset")),
        })

    seen: Dict[str, int] = {}
    for row in data.get("cases", []):
        cid = _s(row.get("case_id"))
        rec = CaseRecord(case_id=cid, raw=dict(row), symptoms=sym_by_case.get(cid, []))
        res.records.append(rec)
        if not cid:
            res.issues.append(Issue(DEIDENTIFICATION_REQUIRED, "缺少 case_id，无法进入流水线"))
            rec.blocked = True
            continue
        seen[cid] = seen.get(cid, 0) + 1
        if seen[cid] > 1:
            res.issues.append(Issue(DUPLICATE_CASE_ID, f"{cid}：case_id 重复", cid))
            rec.blocked = True
            continue

        # 必填标识字段
        for f in ("project_id", "source_type", "collection_date", "collector"):
            if not rec.get(f):
                res.issues.append(Issue("FIELD_REQUIRED", f"{cid}：必填字段缺失 {f}", cid))
                rec.blocked = True
        st = rec.get("source_type").lower()
        if st and st not in ("clinical", "literature", "teaching", "other"):
            res.issues.append(Issue("FIELD_REQUIRED", f"{cid}：source_type 取值非法：{st}", cid))
            rec.blocked = True
        cd = rec.get("collection_date")
        if cd and not re.match(r"^\d{4}-\d{2}-\d{2}", cd):
            res.issues.append(Issue("FIELD_REQUIRED", f"{cid}：collection_date 不是 ISO 8601（YYYY-MM-DD）", cid))
            rec.blocked = True

        # 脱敏（硬阻断）
        deid = parse_bool(row.get("deidentified"))
        if deid is not True:
            res.issues.append(Issue(DEIDENTIFICATION_REQUIRED,
                                    f"{cid}：deidentified 非 true，病例不得进入分析流水线", cid))
            rec.blocked = True

        # 伦理（临床来源硬阻断）
        if st == "clinical" and not rec.get("ethics_approval"):
            res.issues.append(Issue(ETHICS_APPROVAL_REQUIRED,
                                    f"{cid}：source_type=clinical 但 ethics_approval 为空，阻断", cid))
            rec.blocked = True

        # 证候锚定（硬阻断）
        syn = rec.get("syndrome_standard")
        if not syn or (idx and syn not in idx):
            res.issues.append(Issue(SYNDROME_TERM_UNANCHORED,
                                    f"{cid}：syndrome_standard『{syn or '空'}』未锚定到证候标准术语库", cid))
            rec.blocked = True
        else:
            if not rec.get("syndrome_mapping_basis"):
                res.issues.append(Issue("MAPPING_BASIS_MISSING",
                                        f"{cid}：syndrome_mapping_trace.mapping_basis 为空（映射依据须可追溯）", cid,
                                        severity="warn"))

        # 舌脉受控词表（硬阻断）
        ok_t, bad_t = vocab.check_tongue(rec.get("tongue_body"), rec.get("tongue_coating"))
        ok_p, bad_p = vocab.check_pulse(rec.get("pulse_position"), rec.get("pulse_rate"),
                                        rec.get("pulse_strength"), rec.get("pulse_shape"))
        if not ok_t or not ok_p:
            res.issues.append(Issue(CONTROLLED_VOCAB_VIOLATION,
                                    f"{cid}：舌脉字段值不在受控词表：{'、'.join(bad_t + bad_p)}", cid))
            rec.blocked = True

        # 症状
        if not rec.symptoms:
            res.issues.append(Issue(SYMPTOMS_MISSING, f"{cid}：症状表无该病例的结构化症状记录", cid,
                                    severity="warn"))

        # 设备
        if (rec.get("tongue_body") or rec.get("tongue_coating") or rec.get("pulse_shape")) \
                and not rec.get("tongue_pulse_device"):
            res.issues.append(Issue(DEVICE_UNRECORDED,
                                    f"{cid}：舌脉记录未登记采集方式/设备（已标注 device_unrecorded）", cid,
                                    severity="warn"))

        # 病机链
        pc = rec.get("pathogenesis_completeness").lower()
        if not pc:
            res.issues.append(Issue(PATHOGENESIS_CHAIN_MISSING,
                                    f"{cid}：pathogenesis_completeness 为空（不得进入方证匹配）", cid,
                                    severity="warn", scope="formula_match"))
        elif pc == "missing":
            res.issues.append(Issue(PATHOGENESIS_CHAIN_MISSING,
                                    f"{cid}：pathogenesis_completeness=missing，阻断方证匹配", cid,
                                    severity="warn", scope="formula_match"))
        elif pc not in ("complete", "partial"):
            res.issues.append(Issue("FIELD_REQUIRED", f"{cid}：pathogenesis_completeness 取值非法：{pc}", cid))

        # 体质（条件必填）
        if rec.get("constitution_type") and not rec.get("constitution_scale_version"):
            res.issues.append(Issue("CONSTITUTION_SCALE_VERSION_REQUIRED",
                                    f"{cid}：有体质判定但未记录 constitution_scale_version", cid,
                                    severity="warn"))

    # 全局：无病例
    if res.n_input == 0:
        res.issues.append(Issue("FIELD_REQUIRED", "病例表为空，无任何病例记录"))
    return res


def has_formula_block(rec: CaseRecord) -> bool:
    """该病例是否被阻断进入方证匹配（病机链缺失/不完整）。"""
    pc = rec.get("pathogenesis_completeness").lower()
    return pc != "complete"
