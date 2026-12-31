"""flora 数据契约：药用植物与中药资源研究样本（flora_sample）的字段定义与门禁校验。

设计原则（对应《灵素 flora 策划书》）：

1. **所有类型共有的字段先校验**，再按 study-type 追加要求；
2. **能阻断的一律阻断**，只用 warning 处理"不致命但必须写进 limitations"的问题；
3. 每个问题都带错误码，报告与 manifest 原样记录，便于审计与复现。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from .species import normalize_species

# 错误码 → 中文说明（文档、报告、manifest 共用一套）
ERRORS: Dict[str, str] = {
    "SAMPLE_ID_MISSING": "样本缺少 sample_id",
    "SPECIES_NAME_UNRESOLVED": "物种名无法归一（需提供 species_name_raw → species_name 映射）",
    "SPECIES_NAME_UNCONFIRMED": "物种正名由自动归一得出，需人工确认后回写",
    "SPATIAL_UNVERIFIED": "缺产地坐标，不得进入 ecology / cultivation 分析",
    "ENV_LAYER_PROVENANCE_REQUIRED": "环境图层缺来源/版本/分辨率",
    "GROUP_FIELD_MISSING": "缺少分组或处理字段，无法做处理效应统计",
    "VARIABLE_FIELD_MISSING": "缺少可分析的指标字段",
    "UNDER_POWERED": "重复数不足（每组 < 3），只报告描述统计，不输出显著性结论",
    "LOW_SAMPLE_WARNING": "样本量偏少，模型类结果需谨慎解读",
    "SYNTHETIC_ISOLATION_VIOLATION": "合成/测试数据不得进入科研结果库",
    "PROVENANCE_LOST": "跨层导出时 provenance 字段缺失",
    "REFERENCE_VERSION_REQUIRED": "参考库/数据库版本缺失（条形码库、分类库、基因组版本等）",
    "MULTIPLE_TESTING_CORRECTION_REQUIRED": "未做多重比较校正，不得输出显著性结论",
    "METHOD_UNRECORDED": "测定方法/仪器未记录",
    "TAXON_ID_MISSING": "缺物种分类号（NCBI Taxonomy ID / 中国植物志 ID），跨库检索不稳定",
    "LOW_CONFIDENCE": "结果置信度低，不得作为单一确定结论输出",
    "AI_BOUNDARY_VIOLATION": "触碰 AI 边界（本工具不产生 AI 结论，仅做确定性计算）",
}

# 共有的必填字段
COMMON_REQUIRED = ["sample_id", "project_id", "species_name", "sample_part"]

# 各研究类型的追加要求与阻断项
TYPE_REQUIRED: Dict[str, List[str]] = {
    "taxonomy": ["identification_method"],
    "physiology": ["group"],
    "ecology": ["latitude", "longitude", "env_source", "env_version", "env_resolution"],
    "cultivation": ["treatment"],
    "metabolism": [],
    "microbiome": [],
    "breeding": ["genotype_group"],
    "conservation": ["latitude", "longitude"],
    "postharvest": ["treatment"],
    "biotech": ["treatment"],
    "ethnobotany": ["local_name"],
    "general": [],
}

# 需要坐标才能进入的类型
SPATIAL_TYPES = {"ecology", "cultivation", "conservation"}


@dataclass
class Issue:
    code: str
    severity: str      # block / warn / info
    message: str
    row: Optional[int] = None
    field: str = ""

    def as_dict(self) -> dict:
        d = {"code": self.code, "severity": self.severity,
             "message": self.message, "field": self.field}
        if self.row is not None:
            d["row"] = int(self.row)
        return d


@dataclass
class ContractResult:
    ok: bool
    df: pd.DataFrame
    issues: List[Issue] = field(default_factory=list)
    normalization: Dict[str, Dict] = field(default_factory=dict)
    n_samples: int = 0

    @property
    def blocks(self) -> List[Issue]:
        return [i for i in self.issues if i.severity == "block"]

    @property
    def warnings(self) -> List[Issue]:
        return [i for i in self.issues if i.severity == "warn"]


def _blank(series: pd.Series) -> pd.Series:
    return series.isna() | series.astype(str).str.strip().isin(["", "nan", "None", "NA", "—", "-"])


def validate(df: pd.DataFrame, study_type: str = "general",
             allow_synthetic: bool = False) -> ContractResult:
    """校验 flora_sample 表，返回清洗后的表与问题清单。

    - block 级问题 → ``ok=False``，调用方必须停止并打印错误码；
    - warn 级问题 → 继续运行，但写入 limitations 与报告首页。
    """
    st = (study_type or "general").lower()
    issues: List[Issue] = []
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]

    # —— 1. 共有必填 ——
    for col in COMMON_REQUIRED:
        if col not in df.columns:
            issues.append(Issue("SAMPLE_ID_MISSING" if col == "sample_id" else "VARIABLE_FIELD_MISSING",
                                "block", f"缺必填列 `{col}`", field=col))
    if "sample_id" in df.columns:
        dup = df["sample_id"].astype(str).duplicated()
        if dup.any():
            issues.append(Issue("SAMPLE_ID_MISSING", "block",
                                f"sample_id 重复 {int(dup.sum())} 行", field="sample_id"))
    if "sample_id" not in df.columns:
        return ContractResult(False, df, issues, {}, len(df))

    # —— 2. 物种正名归一 ——
    norm: Dict[str, Dict] = {}
    if "species_name" in df.columns:
        raw_col = df["species_name_raw"] if "species_name_raw" in df.columns else df["species_name"]
        new_names: List[str] = []
        for i, (raw, cur) in enumerate(zip(raw_col, df["species_name"])):
            raw_s = str(raw).strip()
            cur_s = str(cur).strip()
            if cur_s and not _blank(pd.Series([cur_s])).iloc[0]:
                latin, src, conf = normalize_species(cur_s)
                if latin and latin != cur_s:
                    new_names.append(latin)
                    norm[cur_s] = {"raw": raw_s, "standard": latin, "basis": src, "confidence": conf}
                else:
                    new_names.append(cur_s)
            else:
                latin, src, conf = normalize_species(raw_s)
                if not latin:
                    issues.append(Issue("SPECIES_NAME_UNRESOLVED", "block",
                                        f"第 {i + 2} 行物种名「{raw_s}」无法归一，需人工给定拉丁名",
                                        row=i + 2, field="species_name"))
                    new_names.append("")
                else:
                    new_names.append(latin)
                    norm[raw_s] = {"raw": raw_s, "standard": latin, "basis": src, "confidence": conf}
                    issues.append(Issue("SPECIES_NAME_UNCONFIRMED", "warn",
                                        f"第 {i + 2} 行「{raw_s}」自动归一为「{latin}」，请人工确认",
                                        row=i + 2, field="species_name"))
        df["species_name"] = new_names

    # —— 3. 研究类型追加字段 ——
    for col in TYPE_REQUIRED.get(st, []):
        if col not in df.columns or _blank(df[col]).all():
            code = "SPATIAL_UNVERIFIED" if col in ("latitude", "longitude") else \
                   "ENV_LAYER_PROVENANCE_REQUIRED" if col.startswith("env_") else \
                   "GROUP_FIELD_MISSING"
            issues.append(Issue(code, "block", f"{st} 类型要求字段 `{col}`，当前缺失或全空", field=col))

    # —— 4. 空间门禁（有坐标要求以外的类型也提示）——
    if "latitude" in df.columns and "longitude" in df.columns:
        noxy = _blank(df["latitude"]) | _blank(df["longitude"])
        if noxy.any() and st in SPATIAL_TYPES:
            issues.append(Issue("SPATIAL_UNVERIFIED", "block",
                                f"{int(noxy.sum())} 个样本缺坐标，不得进入 {st}", field="latitude"))
        elif noxy.any():
            issues.append(Issue("SPATIAL_UNVERIFIED", "warn",
                                f"{int(noxy.sum())} 个样本缺坐标，空间相关解读受限", field="latitude"))

    # —— 5. 合成数据隔离 ——
    if "synthetic" in df.columns:
        syn = df["synthetic"].astype(str).str.lower().isin(["1", "true", "yes", "是"])
        if syn.any() and not allow_synthetic:
            issues.append(Issue("SYNTHETIC_ISOLATION_VIOLATION", "block",
                                f"{int(syn.sum())} 条合成数据；科研结果库不接受合成数据（如需演示请用 --allow-synthetic）",
                                field="synthetic"))

    # —— 6. 方法学未记录 ——
    if "method" in df.columns and _blank(df["method"]).any():
        issues.append(Issue("METHOD_UNRECORDED", "warn",
                            f"{int(_blank(df['method']).sum())} 行未记录测定方法", field="method"))

    # —— 7. 分类号 ——
    if "taxon_id" in df.columns:
        miss = int(_blank(df["taxon_id"]).sum())
        if miss:
            issues.append(Issue("TAXON_ID_MISSING", "warn", f"{miss} 行缺 taxon_id，跨库检索不稳定",
                                field="taxon_id"))

    ok = not any(i.severity == "block" for i in issues)
    return ContractResult(ok, df, issues, norm, len(df))


def provenance_columns(df: pd.DataFrame) -> List[str]:
    """导出时需要保留的 provenance 字段。"""
    keep = ["sample_id", "project_id", "species_name", "species_name_raw", "taxon_id",
            "sample_part", "locality", "latitude", "longitude", "altitude", "habitat",
            "collection_date", "voucher_specimen_id", "identification_method",
            "env_source", "env_version", "env_resolution", "batch_hash"]
    return [c for c in keep if c in df.columns]


def check_provenance(df: pd.DataFrame) -> List[Issue]:
    """跨层导出前检查 provenance 是否丢失。"""
    issues: List[Issue] = []
    for col in ("sample_id", "species_name"):
        if col not in df.columns:
            issues.append(Issue("PROVENANCE_LOST", "block", f"导出表缺 `{col}`", field=col))
    return issues


def read_samples(path: str | Path, sheet: Optional[str] = None) -> pd.DataFrame:
    """读样本表。Excel 默认自动挑「样本表」或含 sample_id 的 sheet，避免误读说明页。"""
    p = Path(path)
    if not p.exists():
        raise SystemExit(f"样本表不存在：{p}")
    if p.suffix.lower() in (".xlsx", ".xls"):
        xl = pd.ExcelFile(p)
        names = xl.sheet_names
        if sheet and sheet in names:
            return xl.parse(sheet)
        if "样本表" in names:
            return xl.parse("样本表")
        best, best_score = None, -1
        for n in names:
            d = xl.parse(n)
            score = (1 if "sample_id" in d.columns else 0) * 100 + d.shape[1]
            if score > best_score:
                best, best_score = d, score
        if best is None:
            raise SystemExit(f"无法读取样本表：{p}")
        return best
    df = None
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        for sep in (",", "\t"):
            try:
                cand = pd.read_csv(p, encoding=enc, sep=sep)
                if cand.shape[1] >= 2:
                    df = cand
                    break
            except Exception:
                continue
        if df is not None:
            break
    if df is None:
        raise SystemExit(f"无法读取样本表：{p}")
    return df
