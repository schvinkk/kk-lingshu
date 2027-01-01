"""疾病名规范层：把“缩写/中文名/英文名”统一成规范全称，并要求首次出现给出全称。

背景：
  - 中文期刊与 SCI 稿件均要求缩写首次出现时给出全称（中文全称 + 英文全称 + 缩写），
    之后才能单用缩写；开题报告/摘要的“疾病靶点筛选”段落尤其不能只写 MAFLD、T2DM 这类缩写。
  - 本模块只做“命名规范化”，不改动任何检索结果或数据口径；表里没有的疾病名原样返回。

数据：`lingshu/data/disease_abbr.csv`（abbr, name_cn, name_en, note）。
"""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

_TABLE = Path(__file__).resolve().parent / "data" / "disease_abbr.csv"

_BRACKET = re.compile(r"[（(]([^（）()]{0,300}?)[）)]")
_EN_PREV = re.compile(r"[A-Za-z0-9)\]]$")


@lru_cache(maxsize=1)
def load_abbr_table() -> List[Dict[str, str]]:
    if not _TABLE.exists():
        return []
    with _TABLE.open(encoding="utf-8-sig", newline="") as fh:
        rows = [dict(r) for r in csv.DictReader(fh)]
    for r in rows:
        r["abbr"] = (r.get("abbr") or "").strip()
        r["name_cn"] = (r.get("name_cn") or "").strip()
        r["name_en"] = (r.get("name_en") or "").strip()
    return [r for r in rows if r["abbr"] and r["name_cn"] and r["name_en"]]


def _norm(s: str) -> str:
    return re.sub(r"[\s\u3000]+", " ", (s or "").strip()).lower()


def lookup(query: str) -> Optional[Dict[str, str]]:
    """按缩写 / 中文全称 / 英文全称查表（忽略大小写与多余空格）。"""
    q = _norm(query)
    if not q:
        return None
    rows = load_abbr_table()
    for r in rows:
        if q == _norm(r["abbr"]):
            return r
    for r in rows:
        if q == _norm(r["name_cn"]) or q == _norm(r["name_en"]):
            return r
    return None


def full_display(name: str) -> str:
    """返回“中文全称（English full name，ABBR）”；查不到缩写表时退回别名表或原名。"""
    raw = str(name or "").strip()
    if not raw:
        return raw
    r = lookup(raw)
    if r:
        return f"{r['name_cn']}（{r['name_en']}，{r['abbr']}）"
    # 若输入本身已经是“中文全称（English full name，ABBR）”形式，原样返回
    if "（" in raw and "）" in raw:
        return raw
    try:
        from .sources.disease_alias import lookup as alias_lookup
        a = alias_lookup(raw)
        if a and a.get("name_cn"):
            en = a.get("name") or ""
            if en and _norm(en) != _norm(a["name_cn"]):
                return f"{a['name_cn']}（{en}）"
            return str(a["name_cn"])
    except Exception:  # noqa: BLE001
        pass
    return raw


def _bracket_spans(text: str) -> List[tuple]:
    return [(m.start(), m.end(), m.group(1)) for m in _BRACKET.finditer(text)]


def _classify_occurrence(text: str, idx: int, abbr: str, spans: List[tuple]) -> str:
    """判断某次缩写出现的写法：full（括号内含全称或英文括号紧跟全称）/ cn_only（仅中文名后括号）/ bare。"""
    end = idx + len(abbr)
    for s, e, inner in spans:
        if s < idx < e:
            rest = re.sub(r"\s", "", inner).replace(abbr, "")
            # 括号里除缩写外还有英文全称（≥6 个字符且含 ASCII 字母）
            if len(rest) >= 6 and re.search(r"[A-Za-z]", rest):
                return "full"
            if not rest:
                # 括号里只有缩写：英文写法 disease (ABBR) 视为已给全称；中文名（ABBR）记为缺英文全称
                j = s - 1
                while j >= 0 and text[j] in " \t\u3000":
                    j -= 1
                if j >= 0 and _EN_PREV.search(text[j]):
                    return "full"
            return "cn_only"
    # 英文写法：... disease (MAFLD)
    if idx - 1 >= 0 and text[idx - 1] == "(" and end < len(text) and text[end] == ")" and idx - 2 >= 0 and _EN_PREV.search(text[idx - 2]):
        return "full"
    if idx - 1 >= 0 and text[idx - 1] == "（" and end < len(text) and text[end] == "）" and idx - 2 >= 0 and _EN_PREV.search(text[idx - 2]):
        return "cn_only"
    return "bare"


def abbrev_issues(text: str) -> List[Dict[str, object]]:
    """检查全文：已知疾病缩写是否在首次出现处给出全称。

    返回条目：{abbr, level(中/低), kind(bare/cn_only), snippet, suggestion}
      - bare：首次出现前/处都没给全称 → 中
      - cn_only：只在中文名后用括号写缩写（缺英文全称）→ 低（写作建议）
    """
    text = text or ""
    spans = _bracket_spans(text)
    out: List[Dict[str, object]] = []
    for r in load_abbr_table():
        abbr = r["abbr"]
        pat = re.compile(rf"(?<![A-Za-z0-9]){re.escape(abbr)}(?![A-Za-z0-9])")
        occ = [m.start() for m in pat.finditer(text)]
        if not occ:
            continue
        kinds = [_classify_occurrence(text, i, abbr, spans) for i in occ]
        first_full = next((i for i, k in zip(occ, kinds) if k == "full"), None)
        first_kind = kinds[0]
        if first_full is not None and first_full == occ[0]:
            continue  # 首次出现即完整定义，OK
        if first_full is None:
            idx = occ[0]
            if first_kind == "cn_only":
                level, kind = "低", "cn_only"
                detail = f"仅在中文名后用括号写缩写 {abbr}，未给英文全称"
            else:
                level, kind = "中", "bare"
                detail = f"首次出现（第 {idx + 1} 字符）直接使用缩写 {abbr}，此前未给出全称"
        else:
            idx = occ[0]
            level, kind = "中", "bare"
            detail = f"首次出现（第 {idx + 1} 字符）早于全称定义（第 {first_full + 1} 字符）"
        a, b = max(0, idx - 30), min(len(text), idx + len(abbr) + 30)
        snippet = re.sub(r"\s+", " ", text[a:b]).strip()
        out.append({
            "abbr": abbr, "level": level, "kind": kind, "detail": detail, "snippet": snippet,
            "suggestion": f"首次出现改为：{r['name_cn']}（{r['name_en']}，{abbr}），后文再用缩写 {abbr}。",
        })
    return out


def known_abbrs() -> List[str]:
    return [r["abbr"] for r in load_abbr_table()]
