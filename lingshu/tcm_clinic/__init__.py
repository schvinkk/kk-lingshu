"""tcm_clinic：中医诊疗逻辑分析（证候审计 / 方证术语匹配 / 体质—证候关联 / 疗效统计审计）。"""

from .analyses import (constitution_syndrome_assoc, formula_syndrome_match, outcome_audit,
                       syndrome_audit, DEFAULT_THRESHOLDS, THRESHOLD_BASIS)
from .contract import read_cases, validate, ContractResult, CaseRecord, Issue
from .guard import guard as guard_text, require_clean, write_audit_log
from .libraries import load_herb_library, load_syndrome_library
from .pipeline import run_clinic
from .report import save_all

__all__ = ["syndrome_audit", "formula_syndrome_match", "constitution_syndrome_assoc", "outcome_audit",
           "DEFAULT_THRESHOLDS", "THRESHOLD_BASIS", "read_cases", "validate", "ContractResult", "CaseRecord",
           "Issue", "guard_text", "require_clean", "write_audit_log", "load_herb_library", "load_syndrome_library",
           "run_clinic", "save_all"]
