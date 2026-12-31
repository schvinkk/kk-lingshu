"""英文论文的确定性自洽规则（v0.38.0 起，v0.39.0 扩至 7 类）。

只收录“英文表述明确、可用表内数字复算”的模式，宁缺毋滥；全部给出算式与原文证据。
覆盖：PPI 平均度自洽、阈值前后矛盾、增长率复算、关联规则支持度对称、表格 Total 行合计。
"""
from __future__ import annotations

import re
from typing import Dict, List, Tuple

from .checks import F, _num
from .reader import PaperDoc, Table


def _en_sentences(text: str) -> List[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", text or "") if s.strip()]


# ------------------------------------------------------------------ E1 网络拓扑
def check_en_network_topology(doc: PaperDoc) -> List[dict]:
    out: List[dict] = []
    seen = {}
    for sent in _en_sentences(doc.text):
        low = sent.lower()
        if "node" not in low or "edge" not in low or "average" not in low or "degree" not in low:
            continue
        mn = re.search(r"(\d+)\s+nodes?\b", sent, re.I)
        me = re.search(r"(\d+)\s+(?:[\w-]+\s+){0,2}edges?\b", sent, re.I)
        ma = re.search(r"average\s+(?:node\s+)?degree\s*(?:of|was|is|=|:)?\s*(?:is\s+)?(\d+(?:\.\d+)?)", sent, re.I)
        if not (mn and me and ma):
            continue
        v, e, stated = int(mn.group(1)), int(me.group(1)), float(ma.group(1))
        if v <= 1 or e <= 0:
            continue
        calc = 2 * e / v
        if abs(calc - stated) > max(0.05, 0.01 * calc):
            key = (v, e, stated)
            if key in seen:
                seen[key]["evidence"] += " | " + sent[:100]
            else:
                seen[key] = F("网络拓扑自洽", "高", "PPI average degree inconsistent with node/edge counts",
                              f"With V={v} nodes and E={e} edges, average degree = 2E/V = {calc:.4f}, but the text states {stated:g}.",
                              sent[:220], "Network topology paragraph",
                              f"Change to {calc:.2f}, or check whether node/edge counts were mis-entered.")
                out.append(seen[key])
    return out


# ------------------------------------------------------------------ E2 阈值前后矛盾
_EN_THRESH = re.compile(
    r"\b(probability|confidence|matching score|enrichment score|degree)\s*(?:≥|>=|>|of at least|above|greater than)\s*(\d+(?:\.\d+)?)",
    re.I)


def check_en_threshold_conflict(doc: PaperDoc) -> List[dict]:
    groups: Dict[str, List[Tuple[float, str]]] = {}
    for m in _EN_THRESH.finditer(doc.text):
        key = m.group(1).lower()
        val = float(m.group(2))
        a, b = max(0, m.start() - 30), min(len(doc.text), m.end() + 30)
        ctx = re.sub(r"\s+", " ", doc.text[a:b])
        groups.setdefault(key, []).append((val, ctx))
    out: List[dict] = []
    for key, vals in groups.items():
        uniq = sorted({v for v, _ in vals})
        if len(uniq) < 2:
            continue
        if key == "degree":
            if uniq[-1] - uniq[0] < 2:
                continue
        else:
            if uniq[-1] > 1.0 or uniq[0] < 0 or (uniq[-1] - uniq[0]) < 0.05:
                continue
        ev = "; ".join(f"{v:g} (...{ctx}...)" for v, ctx in vals[:6])
        out.append(F("阈值前后矛盾", "高", f"Threshold for '{key}' differs across the text",
                     f"The text uses {len(uniq)} different cut-offs for '{key}': {', '.join(f'{x:g}' for x in uniq)}; "
                     f"methods and results must use one definition.", ev[:400], "Methods/Results",
                     "Use a single cut-off and define it once in Methods."))
    return out


# ------------------------------------------------------------------ E3 增长率复算
_EN_GROWTH = re.compile(
    r"(?:increased|increase|rose|rise|grew|grow|improved|improve|elevated|raised|decreased|decrease|reduced|reduce|declined)\s+"
    r"from\s+(-?\d+(?:\.\d+)?)\s*(?:[%°μA-Za-z/]+)?\s*to\s+(-?\d+(?:\.\d+)?)\s*"
    r"(?:[%°μA-Za-z/]+)?[^.]{0,25}?\b(?:by|of)\s+(\d+(?:\.\d+)?)\s*%",
    re.I)


def check_en_growth_rate(doc: PaperDoc) -> List[dict]:
    out: List[dict] = []
    for sent in _en_sentences(doc.text):
        for m in _EN_GROWTH.finditer(sent):
            a, b, stated = float(m.group(1)), float(m.group(2)), float(m.group(3))
            if a == 0:
                continue
            if 1900 <= a <= 2100 and 1900 <= b <= 2100:
                continue  # 看起来是年份，不是数值
            calc = abs(b - a) / abs(a) * 100
            tol = max(0.5, 0.01 * stated)
            if abs(calc - stated) <= tol:
                continue
            out.append(F("增长率/改善率复算", "高", "Reported change percentage does not match the numbers",
                         f"From {a:g} to {b:g}, the change is |{b:g}−{a:g}|/{abs(a):g}×100% = {calc:.2f}%, "
                         f"but the text states {stated:g}%.",
                         sent[:220], "Results text",
                         f"Correct to {calc:.2f}% or re-check the baseline/final values."))
    return out


# ------------------------------------------------------------------ E4/E5 表级规则
def _fraction(v: str) -> float | None:
    if v is None:
        return None
    s = str(v).strip().replace(",", "")
    if not s:
        return None
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*(%?)", s)
    if not m:
        return None
    x = float(m.group(1))
    if m.group(2) == "%":
        x = x / 100.0
    return x


def _en_tables(doc: PaperDoc) -> List[Table]:
    return [t for t in (doc.tables or []) if t.rows]


def check_en_assoc_rules(doc: PaperDoc) -> List[dict]:
    out: List[dict] = []
    for t in _en_tables(doc):
        header = [str(h or "").strip().lower() for h in t.rows[0]]
        if not any("support" in h for h in header) or not any("confidence" in h for h in header):
            continue
        si = next((i for i, h in enumerate(header) if "support" in h and "antecedent" not in h), None)
        ci = next((i for i, h in enumerate(header) if "confidence" in h), None)
        if si is None:
            continue
        rules: Dict[Tuple[str, str], Tuple[float, int]] = {}
        for ri, row in enumerate(t.rows[1:], start=2):
            if len(row) <= si:
                continue
            label = str(row[0] or "").strip()
            m = re.split(r"\s*(?:→|->|=>|⇒)\s*", label)
            if len(m) != 2:
                continue
            sup = _fraction(row[si])
            if sup is None:
                continue
            if sup > 1.0 + 1e-9:
                out.append(F("关联规则自洽", "中", "Support exceeds 100%",
                             f"Table {t.index} row {ri}: support = {row[si]} > 1 (or 100%).", str(row)[:160],
                             f"Table {t.index}", "Support is a proportion of all transactions; it cannot exceed 1/100%."))
            rules[(m[0].strip().lower(), m[1].strip().lower())] = (sup, ri)
        for (a, b), (sup, ri) in rules.items():
            if a > b:
                continue  # 对称对只报一次（按字母序取 (a,b) 与 (b,a) 中较小者）
            rev = rules.get((b, a))
            if rev and abs(rev[0] - sup) > 0.005:
                out.append(F("关联规则自洽", "高",
                             f"Symmetric rules '{a} → {b}' and '{b} → {a}' have different support",
                             f"Support(A→B) = {sup:.4g} (row {ri}) but Support(B→A) = {rev[0]:.4g} (row {rev[1]}); "
                             f"support is symmetric and must be equal.",
                             f"{a}→{b}: {sup:.4g} vs {b}→{a}: {rev[0]:.4g}", f"Table {t.index}",
                             "Recompute support from the transaction table, or remove the duplicated/symmetric rows."))
    return out


_TOTAL_WORDS = {"total", "sum", "all"}


def check_en_table_totals(doc: PaperDoc) -> List[dict]:
    out: List[dict] = []
    for t in _en_tables(doc):
        if len(t.rows) < 3:
            continue
        total_rows = [i for i, r in enumerate(t.rows) if str(r[0] or "").strip().lower() in _TOTAL_WORDS]
        if len(total_rows) != 1:
            continue
        ti = total_rows[0]
        trow = t.rows[ti]
        data_rows = [r for i, r in enumerate(t.rows) if i not in (0, ti)]
        width = len(trow)
        for ci in range(1, width):
            tv = _num(trow[ci]) if ci < len(trow) else None
            if tv is None:
                continue
            vals = []
            for r in data_rows:
                if ci < len(r):
                    v = _num(r[ci]) if str(r[ci]).strip() != "" else None
                    if v is not None:
                        vals.append(v)
            if len(vals) < 2:
                continue
            s = sum(vals)
            if abs(s - tv) > max(0.05, 0.001 * max(abs(tv), 1)):
                out.append(F("表格合计行自洽", "中", "Table 'Total' row does not equal the sum of its column",
                             f"Table {t.index} column {ci + 1}: sum of rows = {s:g}, but the Total row states {tv:g}.",
                             f"col {ci + 1}: sum={s:g} vs total={tv:g}", f"Table {t.index} total row",
                             "Recompute the Total row, or check whether rows were omitted/duplicated."))
    return out


# ------------------------------------------------------------------ E6 样本量口径
_EN_TOTAL = re.compile(
    r"(?:a\s+total\s+of|total\s+of|in\s+total[,\s]+)\s*(\d+)\s+(patients|participants|subjects|volunteers|samples|mice|rats|plants)\b", re.I)
_EN_ENROLLED = re.compile(
    r"(\d+)\s+(patients|participants|subjects|volunteers|samples|mice|rats|plants)\s+(?:were\s+|was\s+)?"
    r"(?:enrolled|recruited|included|randomi[sz]ed|selected|collected)\b", re.I)
_EN_SKIP_CTX = re.compile(r"\b(each|per|respectively|subgroup|sub-group|arms?|groups?)\b", re.I)


def check_en_sample_size(doc: PaperDoc) -> List[dict]:
    """英文样本量口径：只收 “a total of N patients / N patients were enrolled” 这类总数表述。"""
    hits: Dict[str, List[Tuple[int, str]]] = {}
    for sent in _en_sentences(doc.text):
        if _EN_SKIP_CTX.search(sent):
            continue
        for pat in (_EN_TOTAL, _EN_ENROLLED):
            for m in pat.finditer(sent):
                n, unit = int(m.group(1)), m.group(2).lower()
                hits.setdefault(unit, []).append((n, sent[:160]))
    out: List[dict] = []
    for unit, vals in hits.items():
        nums = sorted({n for n, _ in vals})
        if len(nums) < 2:
            continue
        # 仅当处于同一数量级（比值 ≤ 1.5）才判为口径矛盾，避免“亚组 vs 总数”误伤
        for i in range(len(nums) - 1):
            a, b = nums[i], nums[i + 1]
            if a > 0 and b / a <= 1.5 and b - a >= 3:
                ev = "; ".join(f"{n} {unit} (...{s}...)" for n, s in vals[:4])
                out.append(F("样本量口径矛盾", "高", f"Sample size for '{unit}' is reported inconsistently",
                             f"The text reports {a} vs {b} {unit} in the same order of magnitude; the total sample size must be one number.",
                             ev[:400], "Methods/Results", "Use one consistent total N (and label subgroups explicitly)."))
                break
    return out


# ------------------------------------------------------------------ E7 方差分析缺 F 值
_EN_ANOVA = re.compile(r"\b(?:one[-\s]way|two[-\s]way|repeated[-\s]measures)?\s*ANOVA\b", re.I)
_EN_PVAL = re.compile(r"\b[Pp]\s*(?:<|≤|<=|=)\s*0?\.\d+")
_EN_FSTAT = re.compile(r"\bF\s*(?:=|\(|value|statistic|ratio|‐|-|\s*:|：)", re.I)


def check_en_anova_no_f(doc: PaperDoc) -> List[dict]:
    text = doc.text or ""
    if not _EN_ANOVA.search(text):
        return []
    if _EN_FSTAT.search(text) or re.search(r"\bdf\s*=", text, re.I):
        return []
    m = _EN_PVAL.search(text)
    if not m:
        return []
    a, b = max(0, m.start() - 80), min(len(text), m.end() + 80)
    ctx = re.sub(r"\s+", " ", text[a:b])
    return [F("统计量完整性", "中", "ANOVA is reported with a P value but no F statistic / df",
              "The text mentions ANOVA and a P value, but never reports the F statistic or degrees of freedom; reviewers usually request F(df1, df2).",
              ctx[:220], "Statistical analysis / Results",
              "Report F(df1, df2) = ..., P = ... for every ANOVA result, or state which post-hoc test produced the P value.")]


# ------------------------------------------------------------------ E8 P = 0.000
_EN_PZERO = re.compile(r"\b[Pp]\s*(?:=|<|≤|<=)\s*0?\.0{3,}\b")


def check_en_p_zero(doc: PaperDoc) -> List[dict]:
    """英文统计报告：P = 0.000（或 P < 0.000）在统计软件里是精度舍入，规范写法应为 P < 0.001。"""
    out: List[dict] = []
    text = doc.text or ""
    for m in _EN_PZERO.finditer(text):
        a, b = max(0, m.start() - 60), min(len(text), m.end() + 60)
        ctx = re.sub(r"\s+", " ", text[a:b])
        out.append(F("统计报告规范", "高", "P value reported as 0.000",
                     "P = 0.000 / P < 0.000 is a rounding artefact; journals require 'P < 0.001'.",
                     ctx[:200], "Statistical reporting",
                     "Replace with P < 0.001 (or report the exact value if > 0.001)."))
    return out


# ------------------------------------------------------------------ E9 95% CI 上下限倒置
_EN_CI = re.compile(r"95\s*%\s*(?:CI|confidence\s+interval)\s*[:：,]?\s*(-?\d+(?:\.\d+)?)\s*(?:%|–|—|-|to|,|，)\s*(-?\d+(?:\.\d+)?)", re.I)


def check_en_ci_order(doc: PaperDoc) -> List[dict]:
    """英文论文 95% CI 下限不得大于上限（如 95% CI: 3.2–1.1 属笔误）。"""
    out: List[dict] = []
    text = doc.text or ""
    for m in _EN_CI.finditer(text):
        lo, hi = float(m.group(1)), float(m.group(2))
        if lo > hi:
            a, b = max(0, m.start() - 40), min(len(text), m.end() + 40)
            ctx = re.sub(r"\s+", " ", text[a:b])
            out.append(F("置信区间自洽", "高", "95% CI lower bound exceeds upper bound",
                         f"Reported CI is {lo:g} to {hi:g}; the lower limit must not exceed the upper limit.",
                         ctx[:200], "Results",
                         "Check the CI values / dash formatting; re-extract from the statistics output."))
    return out
