"""证据分级与分层溯源（v0.16）。

网络药理学里“成分-靶点”关系的证据强度差异很大：ChEMBL 的 pChEMBL 是实测活性，
TCMSP/SymMap 的靶点是数据库关联（很多本身来源于预测或文献挖掘），SwissTargetPrediction
一类是纯计算预测。把不同来源混在一个“共同靶点”数字里，审稿人通常会追问证据来源。

本模块不改变分析结果，只做两件事：
1. 为每条成分-靶点关系标注证据等级（L1 实验实测 / L2 数据库关联 / L3 计算预测 / L4 未标注）；
2. 汇总为 ``evidence_summary`` 表，并生成可直接写进 Methods 的中英文句子。

分级是**基于数据包中 source/evidence 文本的规则判定**，透明可审计；规则写在本文件
``classify_pair`` 与 docs/证据分级与分层溯源.md，论文中应如实引用。
"""

from __future__ import annotations

import re
from typing import Dict, List

import pandas as pd

LEVEL_L1 = "L1_实验实测"
LEVEL_L2 = "L2_数据库关联"
LEVEL_L3 = "L3_计算预测"
LEVEL_L4 = "L4_未标注来源"

LEVELS = [LEVEL_L1, LEVEL_L2, LEVEL_L3, LEVEL_L4]

LEVEL_CN = {
    LEVEL_L1: "实验实测（如 ChEMBL pChEMBL / IC50 / Ki / EC50 / Kd）",
    LEVEL_L2: "数据库关联（如 SymMap / TCMSP / HERB / ETCM / BATMAN 收录的成分-靶点关联）",
    LEVEL_L3: "计算预测（如 SwissTargetPrediction / STITCH / 相似性推断）",
    LEVEL_L4: "未标注来源（数据包未提供可判定证据）",
}

LEVEL_SHORT = {LEVEL_L1: "实验实测", LEVEL_L2: "数据库关联", LEVEL_L3: "计算预测", LEVEL_L4: "未标注"}

_MEASURED_VALUE = r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
_RE_L1 = re.compile(
    rf"\bpchembl(?:_value)?\s*[=:]\s*{_MEASURED_VALUE}"
    rf"|\b(?:ic50|ec50|ki|kd)\s*(?:\([^)]*\)\s*)?(?:[=:<>≤≥]\s*)?{_MEASURED_VALUE}",
    re.I,
)
_RE_L3 = re.compile(r"predict|swisstarget|\bstp\b|stitch|similarity|targetnet|\bsea\b|qtb|computed|in\s*silico", re.I)
_RE_L2 = re.compile(r"symmap|tcmsp|\bherb\b|etcm|batman|tcmbank|tcmid|databank|association|curated|literature", re.I)


def classify_pair(source: object, evidence: object = "") -> str:
    """按 source/evidence 文本判定单条成分-靶点关系的证据等级。

    判定顺序（先强后弱）：实验实测（L1）> 计算预测（L3）> 数据库关联（L2）> 未标注（L4）。
    注意：数据库名称、assay 类型描述（如 bioassay / in vitro）本身不等于测量结果。
    L1 必须在 evidence 字段中出现带数值的 pChEMBL、IC50、EC50、Ki 或 Kd 测量值；
    若同时写着 SymMap 与 "predicted"，归 L3。
    """
    # L1 只能由记录自身的实验/测量字段触发；source 数据库名称不能抬高证据等级。
    evidence_text = str(evidence or "")
    text = f"{source or ''} {evidence_text}"
    if _RE_L1.search(evidence_text):
        return LEVEL_L1
    if _RE_L3.search(text):
        return LEVEL_L3
    if _RE_L2.search(text):
        return LEVEL_L2
    return LEVEL_L4


def annotate_targets(ct: pd.DataFrame) -> pd.DataFrame:
    """返回带 evidence_level / evidence_level_cn 列的副本（不修改原表）。"""
    if ct is None or ct.empty:
        out = ct.copy() if ct is not None else pd.DataFrame()
        out["evidence_level"] = pd.Series(dtype=str)
        out["evidence_level_cn"] = pd.Series(dtype=str)
        return out
    out = ct.copy()
    src = out["source"] if "source" in out.columns else pd.Series("", index=out.index)
    evi = out["evidence"] if "evidence" in out.columns else pd.Series("", index=out.index)
    levels = [classify_pair(s, e) for s, e in zip(src.fillna("").astype(str), evi.fillna("").astype(str))]
    out["evidence_level"] = levels
    out["evidence_level_cn"] = [LEVEL_SHORT.get(x, x) for x in levels]
    return out


def summarize(ct: pd.DataFrame) -> pd.DataFrame:
    """按证据等级汇总（每个等级一行，包含关系数、占比、基因数、成分数、来源）。"""
    cols = ["evidence_level", "evidence_label", "description", "n_pairs", "pct_pairs",
            "n_genes", "n_compounds", "sources"]
    if ct is None or ct.empty:
        return pd.DataFrame(columns=cols)
    df = ct if "evidence_level" in ct.columns else annotate_targets(ct)
    n = len(df)
    rows: List[Dict] = []
    for lv in LEVELS:
        sub = df[df["evidence_level"] == lv]
        if sub.empty:
            continue
        srcs = []
        if "source" in sub.columns:
            srcs = sorted({str(x) for x in sub["source"].dropna().astype(str) if str(x).strip()})
        rows.append({
            "evidence_level": lv,
            "evidence_label": LEVEL_SHORT.get(lv, lv),
            "description": LEVEL_CN.get(lv, lv),
            "n_pairs": int(len(sub)),
            "pct_pairs": round(len(sub) / n, 4) if n else 0.0,
            "n_genes": int(sub["gene"].astype(str).str.upper().nunique()) if "gene" in sub.columns else 0,
            "n_compounds": int(sub["compound_id"].astype(str).nunique()) if "compound_id" in sub.columns else 0,
            "sources": "; ".join(srcs),
        })
    return pd.DataFrame(rows, columns=cols)


def note_zh(summary: pd.DataFrame) -> str:
    """Methods 用中文证据分级句子（无数据时返回空串）。"""
    if summary is None or summary.empty:
        return ""
    def _tag(level: str, label: str) -> str:
        # evidence_level 有的数据源已带中文标签（如「L2_数据库关联」），
        # 此时只把下划线换空格，避免重复括注成「L2_数据库关联（数据库关联）」
        level, label = str(level), str(label)
        return level.replace("_", " ") if label in level else f"{level}（{label}）"

    parts = [f"{_tag(r['evidence_level'], r['evidence_label'])} {int(r['n_pairs'])} 条（{float(r['pct_pairs']) * 100:.1f}%）"
             for _, r in summary.iterrows()]
    return ("成分-靶点关系的证据等级按数据包 source/evidence 字段自动分级（"
            + "；".join(parts)
            + "）；等级反映数据来源性质，不等同于疾病机制证据，推断时须结合具体实验证据。")


def note_en(summary: pd.DataFrame) -> str:
    """Methods 用英文证据分级句子。"""
    if summary is None or summary.empty:
        return ""
    en_label = {LEVEL_L1: "experimental measurements", LEVEL_L2: "curated database associations",
                LEVEL_L3: "computational predictions", LEVEL_L4: "unannotated sources"}
    parts = [f"{en_label.get(r['evidence_level'], r['evidence_level'])}: {int(r['n_pairs'])} "
             f"({float(r['pct_pairs']) * 100:.1f}%)"
             for _, r in summary.iterrows()]
    return ("Compound-target evidence levels were assigned from the data pack source/evidence fields ("
            + "; ".join(parts)
            + "). Evidence level reflects data provenance, not causal validation, and must be interpreted with experimental evidence.")


# 分层溯源：每条结果附“来源/证据等级/可复现命令”的标准引用块
def citation_block(ctx: dict, summary: pd.DataFrame | None = None) -> str:
    """生成一段可直接贴进论文/报告的“分层溯源”说明（Markdown）。"""
    lines = ["### 分层溯源", ""]
    lines.append(f"- 数据包：`{ctx.get('pack_name', '-')}`；来源：{ctx.get('pack_source', '-')}"
                 + (f"；文献：{ctx.get('pack_citation')}" if ctx.get("pack_citation") else ""))
    if ctx.get("pack_url"):
        lines.append(f"- 数据源地址：{ctx.get('pack_url')}（构建/检索时间：{ctx.get('pack_retrieved_at') or ctx.get('retrieved_date', '-')}）")
    lines.append(f"- 疾病靶点：{ctx.get('disease_source', 'Open Targets Platform')}（检索日期 {ctx.get('retrieved_date', '-')}）")
    lines.append(f"- 运行命令：`{ctx.get('command', '-')}`")
    lines.append(f"- 参数：OB ≥ {ctx.get('params', {}).get('ob')}，DL ≥ {ctx.get('params', {}).get('dl')}，"
                 f"PPI 置信度 {ctx.get('params', {}).get('ppi_score')}，FDR {ctx.get('params', {}).get('fdr')}")
    if summary is not None and not summary.empty:
        lines += ["", "| 证据等级 | 含义 | 关系数 | 占比 | 基因数 | 成分数 | 来源 |", "| --- | --- | --- | --- | --- | --- | --- |"]
        for _, r in summary.iterrows():
            lines.append(f"| {r['evidence_level']} | {r['evidence_label']} | {int(r['n_pairs'])} | "
                         f"{float(r['pct_pairs']) * 100:.1f}% | {int(r['n_genes'])} | {int(r['n_compounds'])} | {r['sources']} |")
        lines += ["", note_zh(summary)]
    return "\n".join(lines)
