"""查重自查（本地、可解释）：n-gram shingle 重合 + 最长连续匹配 + 文内自我重复。

口径说明（写进报告）：

- 中文默认 **连续 13 字** 相同即标记（对应知网/万方/维普公开描述中的"13 字标红"口径）；
  ``--shingle`` 可调；
- 只与用户**自己提供的比对语料**比对，语料不出本机、不上传；
- 归一化：去掉标点、空白与不可见字符，英文转小写，但**保留全部汉字、字母、数字**；
- 与商业查重系统不同：不覆盖其私有全文库，也不对其"语义改写"做判断——本工具给的是
  "与给定语料有多少连续重合"的可解释下界，而不是官方查重率。
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence, Tuple

from .text import char_count, sha256_text, split_sentences

_KEEP = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbfA-Za-z0-9]")


def normalize_with_map(text: str) -> Tuple[str, List[int]]:
    """返回 (归一化文本, 归一化位置→原文位置 的映射)。"""
    chars: List[str] = []
    idx: List[int] = []
    for i, ch in enumerate(text):
        if _KEEP.match(ch):
            chars.append(ch.lower() if ch.isascii() else ch)
            idx.append(i)
    return "".join(chars), idx


def _shingle_set(norm: str, n: int) -> set:
    if len(norm) < n:
        return set()
    return {norm[i:i + n] for i in range(len(norm) - n + 1)}


def check_similarity(text: str, corpus: Sequence[Dict[str, str]], shingle: int = 13,
                     top_spans: int = 30, min_span: Optional[int] = None) -> Dict:
    """与语料比对。corpus 每项 {"name":..., "text":...}。

    返回：重复率（覆盖字符比例）、匹配片段（含原文位置与长度）、最长匹配、按语料来源拆分。
    """
    n = max(3, int(shingle))
    min_span = min_span or n
    norm, idx_map = normalize_with_map(text)
    total = len(norm)

    # 语料索引：shingle → 来源文档名（多文档同现时取第一个，另记多源计数）
    index: Dict[str, str] = {}
    corpus_meta: List[Dict] = []
    for doc in corpus or []:
        ctext = str(doc.get("text") or "")
        cnorm, _ = normalize_with_map(ctext)
        corpus_meta.append({"name": doc.get("name", "未命名"),
                            "chars": char_count(ctext), "norm_chars": len(cnorm),
                            "sha256_16": sha256_text(ctext)})
        if len(cnorm) < n:
            continue
        for i in range(len(cnorm) - n + 1):
            s = cnorm[i:i + n]
            if s not in index:
                index[s] = doc.get("name", "未命名")

    covered = [False] * total
    src_at: List[Optional[str]] = [None] * total
    hit = 0
    for i in range(max(total - n + 1, 0)):
        s = norm[i:i + n]
        doc = index.get(s)
        if doc is None:
            continue
        hit += 1
        for j in range(i, i + n):
            covered[j] = True
            if src_at[j] is None:
                src_at[j] = doc

    matched = sum(covered)
    ratio = matched / total if total else 0.0

    # 合并成连续片段
    spans: List[Dict] = []
    i = 0
    while i < total:
        if not covered[i]:
            i += 1
            continue
        j = i
        while j < total and covered[j]:
            j += 1
        length = j - i
        if length >= min_span:
            o_start = idx_map[i]
            o_end = idx_map[j - 1] + 1
            # 片段来源：匹配起点 shingle 的来源优先
            src = src_at[i] or ""
            if not src and i <= total - n:
                src = index.get(norm[i:i + n], "")
            spans.append({"start": o_start, "end": o_end, "length": length,
                          "source": src, "snippet": text[o_start:min(o_end, o_start + 120)]})
        i = j

    spans.sort(key=lambda x: -x["length"])
    longest = spans[0] if spans else None

    by_source: Dict[str, int] = {}
    for sp in spans:
        by_source[sp["source"]] = by_source.get(sp["source"], 0) + sp["length"]

    return {
        "shingle": n,
        "total_norm_chars": total,
        "matched_chars": matched,
        "match_ratio": ratio,
        "n_spans": len(spans),
        "longest": ({"length": longest["length"], "source": longest["source"],
                     "snippet": longest["snippet"]} if longest else None),
        "spans": spans[:top_spans],
        "by_source": by_source,
        "corpus": corpus_meta,
        "has_corpus": bool(corpus),
        "note": ("未提供比对语料，仅做了文内重复检测；把往届论文/参考例文/自己的旧稿放进 --corpus 可比对"
                 if not corpus else
                 "查重自查只覆盖你提供的语料；商业系统的私有全文库不在此列，故此比例应理解为下界"),
    }


def internal_duplicates(text: str, min_chars: int = 12) -> Dict:
    """文内自我重复：完全相同的句子（归一化后 ≥ min_chars 字）出现 ≥ 2 次。"""
    sents = split_sentences(text)
    seen: Dict[str, List[int]] = {}
    for i, s in enumerate(sents):
        norm = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", s).lower()
        if len(norm) < min_chars:
            continue
        seen.setdefault(norm, []).append(i)
    dups = [{"sentence": sents[idxs[0]][:80], "count": len(idxs)}
            for norm, idxs in seen.items() if len(idxs) > 1]
    dups.sort(key=lambda x: -x["count"])
    total_chars = sum(len(s) for s in sents) or 1
    dup_chars = sum(len(d["sentence"]) * (d["count"] - 1) for d in dups)
    return {"n_duplicate_sentences": len(dups), "duplicate_list": dups[:30],
            "approx_dup_ratio": round(dup_chars / total_chars, 4)}
