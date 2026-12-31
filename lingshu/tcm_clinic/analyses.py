"""tcm_clinic 四条确定性分析链路（不含 AI、不含疗效判定）。

A. syndrome_audit            证候判定依据审计（病例 vs 标准条目，覆盖率 + 额外项）
B. formula_syndrome_match    方证术语匹配（药物功用标签 vs 标准治则治法，只做术语匹配）
C. constitution_syndrome_assoc  体质—证候统计关联（列联 + 卡方/Fisher + Cramér's V + OR + BH）
D. outcome_audit             疗效评价统计审计（配对 t / Wilcoxon + 正态性检验 + 效应量 + 95%CI + MCID 分区）
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

from . import vocab
from .contract import CaseRecord, has_formula_block

EVIDENCE_TYPE = "computed_association"


def _rp(p: Optional[float]) -> Optional[float]:
    """p/Q 值展示：极小的 p 保留科学计数，避免被四舍五入成 0。"""
    if p is None or p != p:
        return None
    if p == 0:
        return 0.0
    if p < 1e-4:
        return float(f"{p:.3g}")
    return round(p, 6)
DEFAULT_THRESHOLDS = {"full_coverage": 0.80, "full_extra": 0.20, "partial_coverage": 0.50}
THRESHOLD_BASIS = ("默认阈值（full：覆盖≥0.80 且额外≤0.20；partial：覆盖≥0.50）为本项目设定的经验值，"
                   "未见统一标准规定【待核实】；可在配置中修改，修改后须在报告中记录")


def _norm_term(s: str) -> str:
    t = re.sub(r"[\s，,。；;、]+", "", str(s or ""))
    for p in ("舌质", "舌苔", "舌", "苔"):
        if t.startswith(p) and len(t) > len(p):
            t = t[len(p):]
    return t


def _match_item(std: str, case_val: str) -> Optional[str]:
    a, b = _norm_term(std), _norm_term(case_val)
    if not a or not b:
        return None
    if a == b:
        return "exact"
    if a in b or b in a:
        return "contains"
    return None


# ----------------------------------------------------------------- 链路 A
def syndrome_audit(rec: CaseRecord, syn_lib: Dict[str, Any],
                   thresholds: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    th = dict(DEFAULT_THRESHOLDS)
    if thresholds:
        th.update({k: float(v) for k, v in thresholds.items() if k in th})
    std_name = rec.get("syndrome_standard")
    entry = syn_lib["entries"].get(std_name)
    srcdoc = {"name": "tcm_syndrome_library", "version": syn_lib.get("version", ""),
              "entry_id": entry.get("entry_id", "") if entry else "",
              "entry_source": entry.get("source", "") if entry else "",
              "source_status": entry.get("source_status", "") if entry else ""}
    if not entry:
        return {"case_id": rec.case_id, "syndrome_standard": std_name, "standard_source": srcdoc,
                "match_level": "insufficient_evidence",
                "error": "SYNDROME_TERM_UNANCHORED", "evidence_type": EVIDENCE_TYPE,
                "requires_human_review": True,
                "limitations": ["证候名未在术语库中锚定，无法审计"]}

    matched: List[Dict[str, str]] = []
    unmatched: List[Dict[str, str]] = []
    extra: List[Dict[str, str]] = []

    case_syms = [s["term"] for s in rec.symptoms]
    std_syms = entry["symptoms"]
    used_case = set()
    for s in std_syms:
        hit = None
        for i, c in enumerate(case_syms):
            if i in used_case:
                continue
            mt = _match_item(s, c)
            if mt:
                hit = (i, c, mt)
                break
        if hit:
            used_case.add(hit[0])
            matched.append({"item": s, "kind": "symptom", "case_value": hit[1], "standard_value": s,
                            "match_type": hit[2]})
        else:
            unmatched.append({"item": s, "kind": "symptom", "standard_value": s})
    for i, c in enumerate(case_syms):
        if i not in used_case:
            extra.append({"item": c, "kind": "symptom", "case_value": c})

    # 舌象：标准条目里含『舌…』与『苔…』的 token
    case_tongue = vocab.split_terms(rec.get("tongue_body")) + vocab.split_terms(rec.get("tongue_coating"))
    case_tongue_norm = [(_clean(x), x) for x in case_tongue]
    used_t = set()
    for s in entry["tongue"]:
        hit = None
        for i, (cn, raw) in enumerate(case_tongue_norm):
            if i in used_t:
                continue
            mt = _match_item(s, cn)
            if mt:
                hit = (i, raw, mt)
                break
        if hit:
            used_t.add(hit[0])
            matched.append({"item": s, "kind": "tongue", "case_value": hit[1], "standard_value": s,
                            "match_type": hit[2]})
        else:
            unmatched.append({"item": s, "kind": "tongue", "standard_value": s})
    for i, (cn, raw) in enumerate(case_tongue_norm):
        if i not in used_t:
            extra.append({"item": raw, "kind": "tongue", "case_value": raw})

    # 脉象：脉位/脉率/脉势是结构字段，只作为可匹配项（标准条目若列了 沉/迟/弱 可命中），
    # 但『额外项』只统计脉形（shape）中标准条目未列的词，避免把 中/平/实 这类结构字段误记为额外。
    case_pulse = vocab.pulse_tokens(rec.get("pulse_position"), rec.get("pulse_rate"),
                                    rec.get("pulse_strength"), rec.get("pulse_shape"))
    shape_tokens = set(vocab.split_terms(rec.get("pulse_shape")))
    used_p = set()
    for s in entry["pulse"]:
        hit = None
        for i, c in enumerate(case_pulse):
            if i in used_p:
                continue
            mt = _match_item(s, c)
            if mt:
                hit = (i, c, mt)
                break
        if hit:
            used_p.add(hit[0])
            matched.append({"item": s, "kind": "pulse", "case_value": hit[1], "standard_value": s,
                            "match_type": hit[2]})
        else:
            unmatched.append({"item": s, "kind": "pulse", "standard_value": s})
    for i, c in enumerate(case_pulse):
        if i not in used_p and c in shape_tokens:
            extra.append({"item": c, "kind": "pulse", "case_value": c})

    denom = len(matched) + len(unmatched)
    coverage = len(matched) / denom if denom else 0.0
    edenom = len(matched) + len(extra)
    extra_ratio = len(extra) / edenom if edenom else 0.0
    if denom == 0:
        level = "insufficient_evidence"
    elif coverage >= th["full_coverage"] and extra_ratio <= th["full_extra"]:
        level = "full_match"
    elif coverage >= th["partial_coverage"]:
        level = "partial_match"
    else:
        level = "insufficient_evidence"

    lim: List[str] = []
    if entry.get("source_status") == "待核实":
        lim.append("术语库条目 source_status=待核实：症状/舌脉要素为教学整理，未逐条对齐 GB/T 16751.2 原文，发表前须核对替换")
    lim.append("未纳入条目权重（权重来源未记录时不赋权），coverage 为等权计数比")
    lim.append("舌脉仅做词表字符串匹配，未纳入图像/信号采集特征；未记录的舌脉计为未命中")
    if not rec.symptoms:
        lim.append("该病例无结构化症状记录，coverage 仅来自舌脉")

    return {
        "case_id": rec.case_id, "syndrome_standard": std_name, "standard_source": srcdoc,
        "matched_items": matched, "unmatched_items": unmatched, "extra_items": extra,
        "n_matched": len(matched), "n_unmatched": len(unmatched), "n_extra": len(extra),
        "coverage_ratio": round(coverage, 4), "extra_ratio": round(extra_ratio, 4),
        "match_level": level, "thresholds": th, "threshold_basis": THRESHOLD_BASIS,
        "evidence_type": EVIDENCE_TYPE, "limitations": lim, "requires_human_review": True,
    }


def _clean(tok: str) -> str:
    t = str(tok).strip()
    for p in ("舌质", "舌苔", "舌", "苔"):
        if t.startswith(p) and len(t) > len(p):
            t = t[len(p):]
    return t


# ----------------------------------------------------------------- 链路 B
_HERB_RE = re.compile(r"^\s*([\u4e00-\u9fff]+)")


def parse_herbs(formula_herbs: str) -> List[str]:
    out: List[str] = []
    for part in re.split(r"[|｜、,，;；]+", str(formula_herbs or "")):
        m = _HERB_RE.match(part)
        if m:
            out.append(m.group(1))
    return out


def formula_syndrome_match(rec: CaseRecord, syn_lib: Dict[str, Any],
                           herb_lib: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"case_id": rec.case_id, "formula_name": rec.get("formula_name"),
                           "syndrome_standard": rec.get("syndrome_standard"),
                           "evidence_type": EVIDENCE_TYPE,
                           "limitations": ["术语匹配不等于疗效判定", "未纳入剂量与配伍关系",
                                           "匹配仅基于药物功用标签与治则治法的字面/近义关系，未评估方剂整体功效"],
                           "requires_human_review": True}
    if has_formula_block(rec):
        out.update({"blocked": True, "error_code": "PATHOGENESIS_CHAIN_INCOMPLETE",
                    "message": "pathogenesis_completeness≠complete，阻断方证匹配（PATHOGENESIS_CHAIN_INCOMPLETE）"})
        return out
    entry = syn_lib["entries"].get(rec.get("syndrome_standard"))
    if not entry or not entry.get("treatment_principle") or not entry.get("source"):
        out.update({"blocked": True, "error_code": "TREATMENT_PRINCIPLE_SOURCE_REQUIRED",
                    "message": "证候标准条目缺少治则治法或其来源（TREATMENT_PRINCIPLE_SOURCE_REQUIRED）"})
        return out
    principles = entry["treatment_principle"]

    herbs = parse_herbs(rec.get("formula_herbs"))
    herb_sources: List[Dict[str, str]] = []
    herb_matches: List[Dict[str, Any]] = []
    unmapped: List[str] = []
    missing_source: List[str] = []
    for h in herbs:
        hd = herb_lib["herbs"].get(h)
        if not hd:
            unmapped.append(h)
            continue
        if not hd.get("source"):
            missing_source.append(h)
            continue
        herb_sources.append({"herb": h, "function": "、".join(hd["functions"]), "source": hd["source"],
                             "source_status": hd.get("source_status", "")})
        rels = []
        for p in principles:
            best, basis = "none", ""
            for fn in hd["functions"]:
                r, b = vocab.term_related(fn, p)
                if r == "direct":
                    best, basis = "direct", b
                    break
                if r == "partial" and best == "none":
                    best, basis = "partial", b
            rels.append({"principle": p, "relation": best, "basis": basis})
        herb_matches.append({"herb": h, "functions": hd["functions"], "relations": rels})
    if missing_source:
        out.update({"blocked": True, "error_code": "HERB_FUNCTION_SOURCE_REQUIRED",
                    "herbs": missing_source,
                    "message": f"药物功用标签来源缺失：{'、'.join(missing_source)}（HERB_FUNCTION_SOURCE_REQUIRED）"})
        return out

    matched_dims: List[Dict[str, Any]] = []
    unmatched_dims: List[str] = []
    score_sum = 0.0
    for p in principles:
        best = "none"
        who: List[str] = []
        for hm in herb_matches:
            for r in hm["relations"]:
                if r["principle"] == p:
                    if r["relation"] == "direct":
                        best = "direct"
                    elif r["relation"] == "partial" and best != "direct":
                        best = "partial"
                    if r["relation"] != "none":
                        who.append(hm["herb"])
        if best == "direct":
            matched_dims.append({"dimension": p, "relation": "direct", "value": 1.0, "herbs": sorted(set(who))})
            score_sum += 1.0
        elif best == "partial":
            matched_dims.append({"dimension": p, "relation": "partial", "value": 0.5, "herbs": sorted(set(who))})
            score_sum += 0.5
        else:
            unmatched_dims.append(p)

    score = score_sum / len(principles) if principles else 0.0
    out.update({
        "herb_function_sources": herb_sources,
        "syndrome_treatment_principle": {"term": "；".join(principles), "source": entry["source"],
                                         "source_status": entry.get("source_status", ""),
                                         "entry_id": entry.get("entry_id", "")},
        "matched_dimensions": matched_dims, "unmatched_dimensions": unmatched_dims,
        "unmapped_herbs": unmapped,
        "match_score": round(score, 4),
        "match_score_method": "unweighted_count：每个治则维度取全方最佳关系（direct=1.0 / partial=0.5），求和 ÷ 治则维度数；权重来源：无（等权）",
        "evidence_type": EVIDENCE_TYPE,
    })
    if unmapped:
        out["limitations"].append(f"有 {len(unmapped)} 味药未在功用库中（{'、'.join(unmapped)}），未参与匹配")
    if entry.get("source_status") == "待核实":
        out["limitations"].append("治法术语与功用标签为教学整理（待核实），发表前须核对《中药学》/《中国药典》")
    return out


# ----------------------------------------------------------------- 链路 C
def _bh(pvals: List[float]) -> List[float]:
    """Benjamini-Hochberg 校正。"""
    m = len(pvals)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: pvals[i])
    q = [0.0] * m
    prev = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        val = pvals[i] * m / rank
        prev = min(prev, val)
        q[i] = min(1.0, prev)
    return q


def constitution_syndrome_assoc(records: List[CaseRecord], correction: str = "bh",
                                min_n: int = 30) -> Dict[str, Any]:
    from scipy import stats as _st

    if str(correction).lower() not in ("bh", "fdr", "benjamini_hochberg"):
        return {"error_code": "MULTIPLE_TESTING_CORRECTION_REQUIRED",
                "message": "未做多重比较校正（需 BH/FDR），阻断（MULTIPLE_TESTING_CORRECTION_REQUIRED）",
                "evidence_type": EVIDENCE_TYPE, "requires_human_review": True}
    pairs = [(r.get("constitution_type"), r.get("syndrome_standard")) for r in records
             if r.get("constitution_type") and r.get("syndrome_standard")]
    n = len(pairs)
    cons = sorted({c for c, _ in pairs})
    syns = sorted({s for _, s in pairs})
    base = {"sample_size": n, "constitution_types": cons, "syndromes": syns,
            "evidence_type": EVIDENCE_TYPE, "requires_human_review": True}
    if n == 0 or len(cons) < 2 or len(syns) < 2:
        base.update({"contingency_table": None, "test_method": "none",
                     "note": "可用样本不足（需要体质类型 ≥2 类且证候类型 ≥2 类），不做列联表检验",
                     "limitations": ["观察性关联，不构成因果"]})
        return base

    table = [[sum(1 for c, s in pairs if c == ct and s == sy) for sy in syns] for ct in cons]
    import numpy as _np
    chi2, p_chi, dof, expected = _st.chi2_contingency(_np.array(table), correction=False)
    min_exp = float(expected.min())
    method = "chi_square"
    stat, p = float(chi2), float(p_chi)
    underpowered = n < min_n
    if min_exp < 5:
        if len(cons) == 2 and len(syns) == 2:
            orr, p_f = _st.fisher_exact(table)
            method, stat, p = "fisher_exact", float("nan"), float(p_f)
        else:
            underpowered = True
            method = "chi_square(expected<5)"
    k = min(len(cons), len(syns)) - 1
    cramers_v = math.sqrt(chi2 / (n * k)) if n and k > 0 else 0.0

    # 每个证候的 2×2 优势比（该体质 vs 其他体质）——Bonferroni-free BH 校正
    or_rows: List[Dict[str, Any]] = []
    pvals: List[float] = []
    for ct in cons:
        for sy in syns:
            a = sum(1 for c, s in pairs if c == ct and s == sy)
            b = sum(1 for c, s in pairs if c == ct and s != sy)
            c_ = sum(1 for c, s in pairs if c != ct and s == sy)
            d = sum(1 for c, s in pairs if c != ct and s != sy)
            if a + b + c_ + d == 0:
                continue
            add = 0.5 if min(a, b, c_, d) == 0 else 0.0
            orv = ((a + add) * (d + add)) / ((b + add) * (c_ + add))
            se = math.sqrt(1 / (a + add) + 1 / (b + add) + 1 / (c_ + add) + 1 / (d + add))
            lo, hi = math.exp(math.log(orv) - 1.96 * se), math.exp(math.log(orv) + 1.96 * se)
            try:
                _, p_or = _st.fisher_exact([[a, b], [c_, d]])
            except Exception:
                p_or = float("nan")
            or_rows.append({"constitution": ct, "syndrome": sy, "a": a, "b": b, "c": c_, "d": d,
                            "odds_ratio": round(orv, 3), "ci95_low": round(lo, 3), "ci95_high": round(hi, 3),
                            "haldane_corrected": bool(add), "p_value": float(p_or)})
            pvals.append(float(p_or))
    qvals = _bh(pvals)
    for row, q in zip(or_rows, qvals):
        row["q_value"] = float(f"{q:.3g}") if q < 1e-4 else round(q, 5)
    q_global = min(1.0, p) if method != "fisher_exact" or True else p

    lim = ["观察性关联，不构成因果"]
    if underpowered:
        lim.append("样本量不足或期望频数<5，标注 underpowered，不得据此下显著性结论")
    lim.append("体质与证候均为采集者判定，未校正判定者间一致性")
    lim.append("OR 的 95%CI 为 Woolf 对数近似（零格时 Haldane +0.5 校正），小样本下区间偏窄")
    return {**base, "contingency_table": {"index": cons, "columns": syns, "data": table},
            "test_method": method, "statistic": None if math.isnan(stat) else round(stat, 4),
            "p_value": _rp(p), "q_value": _rp(q_global),
            "effect_size": {"type": "cramers_v", "value": round(cramers_v, 4)},
            "odds_ratios": or_rows, "min_expected": round(min_exp, 3),
            "underpowered": bool(underpowered), "multiple_testing_correction": "BH (FDR)",
            "limitations": lim}


# ----------------------------------------------------------------- 链路 D
_PRE = {"治疗前", "基线", "baseline", "pre", "before", "0"}
_POST = {"治疗后", "post", "after", "终点", "结束时", "after_treatment"}


def _tp_kind(tp: str) -> Optional[str]:
    t = str(tp or "").strip().lower()
    if not t:
        return None
    if t in _PRE or t.startswith("治疗前") or "基线" in t or t.startswith("baseline") or t.startswith("pre"):
        return "pre"
    if t in _POST or t.startswith("治疗后") or "终点" in t or t.startswith("post") or t.startswith("after"):
        return "post"
    return None


def outcome_audit(outcome_rows: List[Dict[str, Any]], mcid: Optional[float] = None) -> Dict[str, Any]:
    """按 measure_name 分组做配对检验。mcid 可为 {measure: value} 或单一数值。"""
    from scipy import stats as _st

    groups: Dict[str, List[Dict[str, Any]]] = {}
    for row in outcome_rows:
        mn = str(row.get("measure_name") or row.get("指标") or "").strip()
        if mn:
            groups.setdefault(mn, []).append(row)

    results: List[Dict[str, Any]] = []
    for mn, rows in groups.items():
        tool_version = str(rows[0].get("tool_version") or "").strip()
        unit = str(rows[0].get("unit") or "").strip()
        pre: Dict[str, float] = {}
        post: Dict[str, float] = {}
        for r in rows:
            cid = str(r.get("case_id") or "").strip()
            kind = _tp_kind(r.get("timepoint"))
            try:
                v = float(r.get("value"))
            except (TypeError, ValueError):
                continue
            if not cid or kind is None:
                continue
            if kind == "pre":
                pre.setdefault(cid, v)
            else:
                post[cid] = v  # 多个治疗后时间点取最后一个
        ids = sorted(set(pre) & set(post))
        n = len(ids)
        base = {"measure_name": mn, "tool_version": tool_version, "unit": unit, "n_pairs": n,
                "evidence_type": EVIDENCE_TYPE, "requires_human_review": True}
        if n < 2:
            base.update({"test_method": "none", "note": "配对样本 < 2，无法做统计检验",
                         "limitations": ["统计显著不等于临床意义", "mcid_missing 时不得输出临床意义判定"]})
            results.append(base)
            continue
        diffs = [post[i] - pre[i] for i in ids]
        mean_d = sum(diffs) / n
        sd_d = math.sqrt(sum((d - mean_d) ** 2 for d in diffs) / (n - 1)) if n > 1 else 0.0

        norm_p: Optional[float] = None
        norm_method = "shapiro_wilk"
        if 3 <= n <= 5000:
            try:
                norm_p = float(_st.shapiro(diffs).pvalue)
            except Exception:
                norm_p = None
        normal = (norm_p is not None and norm_p >= 0.05)

        lim = ["统计显著不等于临床意义", "mcid_missing 时不得输出临床意义判定"]
        if n < 10:
            lim.append("配对样本量 < 10，标注 underpowered，p 值与效应量不稳定")
        if norm_p is None:
            lim.append("n<3 或 n>5000，无法做 Shapiro-Wilk，按非正态处理（Wilcoxon）")

        if normal:
            tstat, pval = _st.ttest_rel([post[i] for i in ids], [pre[i] for i in ids])
            d = mean_d / sd_d if sd_d > 0 else float("nan")
            se_d = math.sqrt(1 / n + (d * d) / (2 * n)) if sd_d > 0 else float("nan")
            eff = {"type": "cohens_d", "subtype": "d_z (paired)", "value": None if math.isnan(d) else round(d, 4),
                   "ci95": [None if math.isnan(d) else round(d - 1.96 * se_d, 4),
                            None if math.isnan(d) else round(d + 1.96 * se_d, 4)]}
            test_method, stat = "paired_t", float(tstat)
        else:
            try:
                w = _st.wilcoxon([post[i] for i in ids], [pre[i] for i in ids], zero_method="wilcox")
                wstat, pval = float(w.statistic), float(w.pvalue)
            except Exception:
                wstat, pval = float("nan"), float("nan")
            denom = math.sqrt(n * (n + 1) * (2 * n + 1) / 24)
            z = (wstat - n * (n + 1) / 4) / denom if denom else 0.0
            r = abs(z) / math.sqrt(n) if n else 0.0
            r = min(1.0, r)
            zr = math.atanh(min(0.999999, r)) if r < 1 else 3.0
            se = 1 / math.sqrt(max(n - 3, 1))
            eff = {"type": "r", "subtype": "wilcoxon_r=|Z|/sqrt(n)", "value": round(r, 4),
                   "ci95": [round(math.tanh(zr - 1.96 * se), 4), round(math.tanh(zr + 1.96 * se), 4)]}
            test_method, stat = "wilcoxon", None if math.isnan(wstat) else wstat

        mcid_v: Optional[float] = None
        if isinstance(mcid, dict):
            mcid_v = mcid.get(mn)
        elif mcid is not None:
            mcid_v = mcid
        try:
            mcid_v = float(mcid_v) if mcid_v not in (None, "") else None
        except (TypeError, ValueError):
            mcid_v = None
        if mcid_v is None:
            clin = "not_assessable"
        else:
            clin = "mcid_reached" if abs(mean_d) >= mcid_v else "mcid_not_reached"

        results.append({**base, "normality_test": {"method": norm_method,
                                                   "p_value": round(norm_p, 6) if norm_p is not None else None},
                        "test_method": test_method,
                        "statistic": None if stat is None or math.isnan(stat) else round(stat, 4),
                        "p_value": _rp(pval),
                        "effect_size": eff, "mean_change": round(mean_d, 4),
                        "sd_change": round(sd_d, 4), "mcid": mcid_v,
                        "clinical_significance": clin,
                        "underpowered": n < 10,
                        "statistical_significant": bool(pval == pval and pval < 0.05),
                        "limitations": lim})
    return {"measures": results, "n_measures": len(results),
            "note": "统计检验结果与临床意义判定分列：mcid 缺失时 clinical_significance=not_assessable，不得据此写『有效』"}
