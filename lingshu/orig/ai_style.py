"""AI 写作风格自检（可解释风格学特征）。

**重要声明（写进每一份报告）**

- 知网 AIGC / 维普 / Turnitin 等是未公开的专有模型，本模块**不能**复现它们的百分比；
- 本模块做的是可解释、可复核的**风格特征自检**：把"读起来是否像模板生成"拆成 8 项可数特征，
  每项给出原始值、换算方式、权重与建议，供作者判断"哪一段最像模板文、该怎么改"；
- 特征方向的依据来自公开研究（句长 burstiness、困惑度/熵、n-gram 重复、词汇多样性等，
  见 docs/原创性自检.md），但**任何单一特征都不能证明一篇文章是 AI 写的**，所以总分只作"风格提示"。
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, asdict
from typing import Dict, List, Tuple

from .text import char_count, split_paragraphs, split_sentences

# 模板化连接词 / 空泛句式（中文论文里"AI 腔"的主要来源）
TEMPLATE_PHRASES: List[str] = [
    "综上所述", "总而言之", "总的来说", "总括而言", "总体而言",
    "值得注意的是", "需要指出的是", "值得一提的是", "需要注意的是", "不可忽视的是",
    "由此可见", "基于此", "不仅仅", "不仅如此", "与此同时", "此外", "另外",
    "首先", "其次", "最后", "再次", "再者", "另一方面", "一方面",
    "随着……的发展", "随着科学技术的发展", "随着现代科技的", "在当今社会", "在当今时代",
    "在……的背景下", "随着研究的不断深入", "随着研究的深入", "越来越多的人",
    "具有重要的现实意义", "具有重要的理论意义", "具有深远的影响", "具有重要的意义",
    "发挥着重要的作用", "起到了至关重要的作用", "为……提供了新的思路", "提供了重要的参考依据",
    "在未来的研究中", "未来可期", "综上所述可以看出",
]

# 空泛修饰（不增加信息量的程度副词）
HEDGE_WORDS: List[str] = [
    "非常", "极大地", "极为", "十分", "极其", "十分显著地", "有效地", "显著地",
    "在一定程度上", "某种意义上", "可以说", "众所周知", "显而易见", "毋庸置疑",
    "不可否认", "毫无疑问", "进一步地", "更加地",
]

_NUM_RE = re.compile(r"\d+(?:\.\d+)?%?")
_LATIN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.\-]*")
_CITE_RE = re.compile(r"\[\d+(?:[-,，]\d+)*\]|（[^（）]{0,20}?[12]\d{3}）|\([^()]{0,20}?[12]\d{3}\)")
_CONCRETE_UNITS = {"mg", "g", "kg", "ml", "μl", "ul", "mm", "cm", "m", "km", "h", "min", "d",
                   "℃", "°c", "k", "nmol", "μmol", "umol", "rpm", "p", "r2", "r²"}
_CN_NUM = re.compile(r"[一二三四五六七八九十百千万]+(?:个|种|例|份|次|项|株|段|批)")


def _clip01(v: float) -> float:
    return max(0.0, min(1.0, v))


def _risk_linear(v: float, at_zero: float, at_one: float) -> float:
    """把原始值线性映射到 0–1 风险：v==at_zero → 0，v==at_one → 1（可双向）。"""
    if at_zero == at_one:
        return 0.0
    return _clip01((v - at_zero) / (at_one - at_zero))


@dataclass
class Feature:
    key: str
    label: str
    value: float
    risk: float
    weight: float
    unit: str
    at_zero: float
    at_one: float
    advice: str

    def as_dict(self) -> dict:
        return asdict(self)


_MD_HEADING = re.compile(r"(?m)^\s{0,3}#{1,6}\s.*$")
_MD_TABLE_SEP = re.compile(r"(?m)^\s*\|?[\s:|\-]+\|?\s*$")


def _prose(text: str) -> str:
    """去掉 Markdown 标记行（标题、表格分隔线），表格竖线视作逗号——只统计正文散文。"""
    t = _MD_HEADING.sub("", text)
    t = _MD_TABLE_SEP.sub("", t)
    t = re.sub(r"[ \t]*\|[ \t]*", "，", t)
    return t


def _text_stats(text: str) -> Dict[str, float]:
    text = _prose(text)
    sents = split_sentences(text)
    paras = split_paragraphs(text)
    chars = max(char_count(text), 1)
    s_len = [char_count(s) for s in sents if char_count(s) > 0]
    p_len = [char_count(p) for p in paras if char_count(p) > 0]

    mean_s = sum(s_len) / len(s_len) if s_len else 0.0
    sd_s = math.sqrt(sum((x - mean_s) ** 2 for x in s_len) / len(s_len)) if s_len else 0.0
    burstiness = sd_s / mean_s if mean_s else 0.0

    mean_p = sum(p_len) / len(p_len) if p_len else 0.0
    sd_p = math.sqrt(sum((x - mean_p) ** 2 for x in p_len) / len(p_len)) if p_len else 0.0
    para_cv = sd_p / mean_p if mean_p else 0.0

    # 模板词密度（每千字）
    tpl_hits: List[str] = []
    for ph in TEMPLATE_PHRASES:
        if "……" in ph:
            a, _, b = ph.partition("……")
            if a and b:
                tpl_hits.extend(re.findall(re.escape(a) + r"[^，。；]{0,12}" + re.escape(b), text))
        else:
            tpl_hits.extend(re.findall(re.escape(ph), text))
    template_density = len(tpl_hits) / chars * 1000

    # 句首重复率（取句首 2 字）
    starters = [re.sub(r"\s+", "", s)[:2] for s in sents if len(s) >= 2]
    if starters:
        from collections import Counter
        c = Counter(starters)
        starter_repeat = 1 - len(c) / len(starters)
        top_starter, top_n = c.most_common(1)[0]
        starter_top_share = top_n / len(starters)
    else:
        starter_repeat, top_starter, starter_top_share = 0.0, "", 0.0

    # 重复 4-gram 比例（去标点、去空白）
    norm = re.sub(rf"[^\u4e00-\u9fffA-Za-z0-9]", "", text)
    grams = [norm[i:i + 4] for i in range(max(len(norm) - 3, 0))]
    if grams:
        uniq = len(set(grams))
        ngram_repeat = 1 - uniq / len(grams)
    else:
        ngram_repeat = 0.0

    # 字符二元组多样性（TTR）
    bi = [norm[i:i + 2] for i in range(max(len(norm) - 1, 0))]
    bigram_ttr = len(set(bi)) / len(bi) if bi else 0.0

    # 具体信息密度：数字 + 单位 + 拉丁词（基因/药材学名/软件） + 引文标记（每千字）
    concrete = len(_NUM_RE.findall(text)) + len(_LATIN_RE.findall(text)) + len(_CITE_RE.findall(text)) \
        + len(_CN_NUM.findall(text))
    concrete_density = concrete / chars * 1000

    # 空泛修饰密度（每千字）
    hedge_density = sum(text.count(w) for w in HEDGE_WORDS) / chars * 1000

    return {
        "chars": chars, "n_sentences": len(s_len), "n_paragraphs": len(p_len),
        "mean_sentence_len": mean_s, "burstiness": burstiness,
        "para_cv": para_cv, "template_hits": len(tpl_hits),
        "template_examples": "、".join(dict.fromkeys(tpl_hits))[:120],
        "template_density": template_density,
        "starter_repeat": starter_repeat, "top_starter": top_starter,
        "starter_top_share": starter_top_share,
        "ngram_repeat": ngram_repeat, "bigram_ttr": bigram_ttr,
        "concrete_density": concrete_density, "hedge_density": hedge_density,
    }


def _features_from_stats(s: Dict) -> List[Feature]:
    """特征 → 风险。at_zero=像人写的端点值，at_one=像模板生成的端点值。

    端点是经验参考区间（写进 docs/原创性自检.md，可查可改），不是"官方阈值"。
    样本不足（段落 < 2、句 < 3）时该特征风险记 0（不可判定），避免"只有一段/一句就判高分"。
    """
    few_para = s["n_paragraphs"] < 2
    few_sent = s["n_sentences"] < 3

    def _rz(v, a0, a1, insufficient=False):
        return 0.0 if insufficient else _risk_linear(v, a0, a1)

    return [
        Feature("burstiness", "句长波动（burstiness = 句长标准差/均值）", round(s["burstiness"], 3),
                _rz(s["burstiness"], 0.55, 0.22, few_sent), 1.5, "比值", 0.55, 0.22,
                "句长太整齐像模板：把长句拆开、长短句交错，或把并列句改成因果/转折句"),
        Feature("para_cv", "段落长度变异系数（各段字数 CV）", round(s["para_cv"], 3),
                _rz(s["para_cv"], 0.55, 0.18, few_para), 1.0, "比值", 0.55, 0.18,
                "每段字数几乎一样 → 像按模板平铺：把最核心的结果段写厚、过渡段写薄"),
        Feature("template_density", "模板化连接词密度（每千字）", round(s["template_density"], 2),
                _risk_linear(s["template_density"], 1.5, 9.0), 1.5, "次/千字", 1.5, 9.0,
                "删掉『综上所述 / 值得注意的是 / 由此可见』这类连接词，直接陈述结论与数据"),
        Feature("starter_repeat", "句首重复率（句首 2 字去重比例）", round(s["starter_repeat"], 3),
                _rz(s["starter_repeat"], 0.18, 0.55, few_sent), 0.8, "比例", 0.18, 0.55,
                f"句首多为同一开头（最高频：『{s['top_starter']}』占 {s['starter_top_share']:.0%}）："
                "换用主语开头（『本研究发现……』『三七皂苷 Rg1 在……』）"),
        Feature("ngram_repeat", "4 字片段重复率（去标点后）", round(s["ngram_repeat"], 4),
                _risk_linear(s["ngram_repeat"], 0.015, 0.07), 1.0, "比例", 0.015, 0.07,
                "同一串表达反复出现：换说法或直接删去重复表述"),
        Feature("bigram_ttr", "二元组多样性（TTR，越高越丰富）", round(s["bigram_ttr"], 3),
                _risk_linear(s["bigram_ttr"], 0.85, 0.66), 0.5, "比值", 0.85, 0.66,
                "用词丰富度偏低：把『进行分析/进行研究/进行探讨』换成具体动作（测定、比较、回归）"),
        Feature("concrete_density", "具体信息密度（数字/拉丁词/引文/计量词，每千字）", round(s["concrete_density"], 1),
                _risk_linear(s["concrete_density"], 28.0, 6.0), 1.3, "个/千字", 28.0, 6.0,
                "空话多、实据少：补入你的样本数、测得的数值（带单位）、物种拉丁名与文献引用"),
        Feature("hedge_density", "空泛修饰密度（非常/极大地/众所周知…，每千字）", round(s["hedge_density"], 2),
                _risk_linear(s["hedge_density"], 0.8, 6.0), 0.8, "次/千字", 0.8, 6.0,
                "删掉『非常/极大地/众所周知』，用数值或效应量说话"),
    ]


def features_table(feats: List[Feature]) -> List[Dict]:
    return [f.as_dict() for f in feats]


def _band(score: float) -> Tuple[str, str]:
    if score < 30:
        return "低", "风格特征接近个人手写，注意保持具体数据与引文即可"
    if score < 50:
        return "中偏低", "有少量模板化痕迹，按建议改 3–5 处即可"
    if score < 65:
        return "中偏高", "模板化特征比较明显，建议按高风险段落逐条改写并补入实测数据"
    return "高", "多数字段像模板铺陈：优先做『补数据 + 删连接词 + 拆长句』三件事，再复检"


def score_text(text: str, min_chars: int = 200) -> Dict:
    """对整篇文本打分。返回 score（0–100，越高越像模板生成）与全部特征。"""
    s = _text_stats(text)
    feats = _features_from_stats(s)
    wsum = sum(f.weight for f in feats)
    score = sum(f.risk * f.weight for f in feats) / wsum * 100 if wsum else 0.0
    band, band_advice = _band(score)
    confidence = "sufficient" if s["chars"] >= min_chars else "low"
    if confidence == "low":
        band_advice = (f"文本仅 {int(s['chars'])} 字（< {min_chars}），分数不稳定，仅供参考；" + band_advice)
    return {
        "score": round(score, 1), "band": band, "band_advice": band_advice,
        "confidence": confidence,
        "stats": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in s.items()},
        "features": feats,
        "disclaimer": "本分数是可解释风格学自检（0–100，越高越像模板生成），不能替代知网/维普/Turnitin 等专有检测器的百分比。",
    }


def _paragraph_risk(text: str) -> float:
    """段落级风险：只用段落内部能稳定计算的 3 个特征（模板词、句长波动、重复 n-gram）。"""
    s = _text_stats(text)
    feats = {f.key: f for f in _features_from_stats(s)}
    if s["n_sentences"] < 3:
        parts = [(feats["template_density"].risk, 1.0)]
    else:
        parts = [(feats["template_density"].risk, 0.45), (feats["burstiness"].risk, 0.35),
                 (feats["ngram_repeat"].risk, 0.20)]
    return round(sum(r * w for r, w in parts) * 100, 1)


def analyze_style(text: str) -> Dict:
    """整篇打分 + 高风险段落定位（≥ 60 字且段落风险 ≥ 55）。"""
    overall = score_text(text)
    paras = [p for p in split_paragraphs(text) if char_count(p) >= 60]
    risky: List[Dict] = []
    for i, p in enumerate(paras):
        r = _paragraph_risk(p)
        if r >= 55:
            st = _text_stats(p)
            reasons: List[str] = []
            if st["template_hits"]:
                reasons.append(f"模板词 {st['template_hits']} 处" + (f"（{st['template_examples']}）" if st["template_examples"] else ""))
            if st["burstiness"] < 0.30:
                reasons.append(f"句长过均匀（burstiness={st['burstiness']:.2f}）")
            if st["ngram_repeat"] > 0.05:
                reasons.append(f"重复 4-gram 占 {st['ngram_repeat']:.1%}")
            risky.append({"index": i + 1, "risk": r, "chars": char_count(p),
                          "preview": p[:60] + ("…" if len(p) > 60 else ""),
                          "reasons": reasons})
    risky.sort(key=lambda x: -x["risk"])
    overall["risky_paragraphs"] = risky[:12]
    overall["n_paragraphs_checked"] = len(paras)
    return overall
