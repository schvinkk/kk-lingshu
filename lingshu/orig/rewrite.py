"""改写建议与不改变事实的句法级改写。

硬规则（代码里强制，不靠自觉）：

1. **数字守恒**：改写前后，文本里的数字/百分数、英文词（基因、物种、软件名）、引文标记的多重集
   必须完全一致；任一句改写若破坏守恒，该句**回滚为原文**并记录原因；
2. **只动句法**：不改结论、不改方向词（升高/降低/显著）、不改统计量；
3. 输出改写稿时附带"人工逐条确认"提示——自动改写只作为初稿。
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Dict, List, Tuple

from .text import char_count, split_sentences

_NUM = re.compile(r"\d+(?:\.\d+)?%?")
_LATIN = re.compile(r"[A-Za-z][A-Za-z0-9_.\-]*")
_CITE = re.compile(r"\[\d+(?:[-,，]\d+)*\]")

# 句子级替换（"AI 腔" → 更朴素的写法；删除型用空串）
SUBSTITUTIONS: List[Tuple[str, str]] = [
    ("综上所述，", "总的来看，"), ("综上所述", "总的来看"),
    ("总而言之，", "整体上，"), ("总而言之", "整体上"),
    ("总的来说，", "整体来看，"),
    ("值得注意的是，", ""), ("值得注意的是", ""),
    ("需要指出的是，", ""), ("需要指出的是", ""),
    ("值得一提的是，", ""), ("值得一提的是", ""),
    ("不可忽视的是，", ""), ("不可忽视的是", ""),
    ("由此可见，", ""), ("由此可见", ""),
    ("与此同时，", ""), ("与此同时", ""),
    ("此外，", ""), ("此外", ""),
    ("另一方面，", ""), ("另一方面", ""), ("一方面，", ""),
    ("首先，", ""), ("其次，", ""), ("再次，", ""), ("再者，", ""), ("最后，", ""),
    ("另外，", ""),
    ("不仅如此，", ""),
    ("基于此，", ""), ("基于此", ""),
    ("在当今社会，", ""), ("在当今时代，", ""),
    ("随着研究的不断深入，", ""), ("随着研究的深入，", ""),
    ("具有重要的现实意义", "有现实价值"),
    ("具有重要的理论意义", "有理论价值"),
    ("具有深远的影响", "影响较深远"),
    ("起到了至关重要的作用", "起重要作用"), ("发挥着重要的作用", "有重要作用"),
    ("提供了重要的参考依据", "提供了参考"),
    ("在未来的研究中", "后续研究"),
]

_HEDGE = re.compile(r"(?:非常|极大地|极为|十分|极其|众所周知，?|显而易见，?|毋庸置疑，?|毫无疑问，?)")

_SPLIT_PAIRS = [("；", "。"), ("，其中", "。其中"), ("，而", "。而"), ("，但", "。但"),
                ("，同时", "。同时"), ("，此外", "。此外"), ("，另外", "。另外"),
                ("，因此", "。因此"), ("，并且", "。并且"), ("，从而", "。从而")]


def protected_tokens(text: str) -> Counter:
    """受保护 token 的多重集：数字、英文词、引文标记。"""
    c: Counter = Counter()
    c.update(_NUM.findall(text))
    c.update(_LATIN.findall(text))
    c.update(_CITE.findall(text))
    return c


def _rewrite_sentence(sent: str) -> Tuple[str, List[Dict]]:
    """对单句应用安全变换，返回 (新句, 变更列表)。调用方负责守恒校验。"""
    out = sent
    changes: List[Dict] = []
    for a, b in SUBSTITUTIONS:
        while a and a in out:
            out = out.replace(a, b, 1)
            changes.append({"type": "模板词", "before": a, "after": b or "（删除）"})
    new_out, n = _HEDGE.subn("", out)
    if n:
        changes.append({"type": "空泛修饰", "before": f"{n} 处", "after": "删除"})
        out = new_out
    # 长句拆分：仅当句子足够长
    L = char_count(out)
    if L >= 45:
        for a, b in _SPLIT_PAIRS:
            if a in out:
                parts = out.split(a)
                # 最多拆 2 处，避免把句子切碎
                rebuilt = parts[0]
                cnt = 0
                for p in parts[1:]:
                    if cnt < 2 and len(rebuilt) >= 18 and len(p) >= 8:
                        rebuilt += b + p
                        cnt += 1
                    else:
                        rebuilt += a + p
                if cnt:
                    changes.append({"type": "长句拆分", "before": f"{a}×{cnt}", "after": f"{b}×{cnt}"})
                    out = rebuilt
    out = re.sub(r"[，]{2,}", "，", out)
    out = re.sub(r"^[，、]", "", out)
    return out, changes


def rewrite_text(text: str, sentence_regex_only: bool = True) -> Dict:
    """逐句安全改写。返回改写稿、变更清单、守恒校验结果。"""
    before_tokens = protected_tokens(text)
    changes: List[Dict] = []
    reverted: List[Dict] = []

    sent_re = re.compile(r"[^。！？!?…\n]+[。！？!?…]+|[^。！？!?…\n]+$")

    def _proc(match: re.Match) -> str:
        s = match.group(0)
        if not s.strip():
            return s
        # 标题行（以 # 开头）不动
        if s.lstrip().startswith("#"):
            return s
        try:
            new_s, ch = _rewrite_sentence(s)
        except Exception:
            return s
        if not ch or new_s == s:
            return s
        # 守恒校验：该句改写前后受保护 token 多重集必须一致
        if protected_tokens(s) != protected_tokens(new_s):
            reverted.append({"sentence": s[:60], "reason": "改动后数字/英文/引文不守恒，已回滚"})
            return s
        changes.extend(ch)
        return new_s

    new_text = sent_re.sub(_proc, text)
    after_tokens = protected_tokens(new_text)
    preserved = before_tokens == after_tokens
    return {
        "text": new_text,
        "n_changes": len(changes),
        "changes": changes[:200],
        "reverted": reverted,
        "protected": {
            "n_numbers": sum(1 for t in before_tokens if re.match(r"\d", t)),
            "n_latin": sum(1 for t in before_tokens if re.match(r"[A-Za-z]", t)),
            "n_citations": sum(1 for t in before_tokens if t.startswith("[")),
            "preserved": preserved,
        },
        "chars_before": char_count(text),
        "chars_after": char_count(new_text),
        "note": "自动改写只调整句法与措辞；数字、英文词、引文已逐句守恒校验；请人工逐条确认后再使用。",
    }


def suggestions_for(style: Dict, sim: Dict | None = None, dup: Dict | None = None) -> List[str]:
    """把特征与查重结果转成可执行的修改清单（逐条可做）。"""
    out: List[str] = []
    feats = {f.key: f for f in style.get("features", [])}
    for key in ("template_density", "burstiness", "para_cv", "starter_repeat",
                "ngram_repeat", "bigram_ttr", "concrete_density", "hedge_density"):
        f = feats.get(key)
        if f is not None and f.risk >= 0.45:
            out.append(f"【{f.label}】{f.advice}（当前 {f.value}{f.unit}，风险贡献 {f.risk * f.weight:.2f}）")
    for p in style.get("risky_paragraphs", [])[:5]:
        out.append(f"【第 {p['index']} 段 · 风险 {p['risk']}】{'；'.join(p['reasons'])}。"
                   f"预览：{p['preview']}")
    if sim and sim.get("has_corpus"):
        for sp in sim.get("spans", [])[:5]:
            out.append(f"【查重重合 {sp['length']} 字 · 来源 {sp['source']}】{sp['snippet'][:60]}……"
                       "—— 请改写为自己的表述；若是标准方法/定义且必须沿用，请加引号并标注出处")
    if dup and dup.get("n_duplicate_sentences"):
        for d in dup.get("duplicate_list", [])[:3]:
            out.append(f"【文内重复 {d['count']} 次】{d['sentence'][:50]}…… —— 删去重复，或分别写成不同层次的内容")
    if not out:
        out.append("未发现明显的高风险项；建议再检查是否有具体数据（样本数、数值+单位）与文献引用支撑每段结论。")
    return out
