"""物种正名归一（flora 的第一道门禁）。

规则（与策划书一致）：

- 中文名/别名只能映射到内置或用户提供的参考表，**不做任何"猜物种"**；
- 拉丁名按 `属名 种加词` 规范化，命名人（Bunge、L. 等）一律剥离并保留原文；
- 归一结果带 `basis`（依据）与 `confidence`（high / medium / low / none），
  低置信度结果在报告中必须回显，要求人工确认后回写。
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Tuple

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
BUILTIN = DATA_DIR / "flora_species_cn.csv"

_LATIN_RE = re.compile(r"^[A-Z][a-z]{2,}\s+[a-z]{2,}")
_AUTHOR_STOP = {"l", "dc", "bunge", "thunb", "oliv", "fisch", "mey", "georgi", "pall",
                "maxim", "miq", "burm", "f", "koch", "hort", "ex", "et", "al", "var"}


def _norm_cn(s: str) -> str:
    s = str(s).strip()
    s = re.sub(r"[（(][^）)]*[）)]", "", s)          # 去括号补充说明
    s = s.replace(" ", "").replace("　", "")
    return s


def _clean_latin(s: str) -> str:
    tokens = [t for t in re.split(r"[\s,;，；]+", str(s).strip()) if t]
    if not tokens:
        return ""
    genus = tokens[0].capitalize()
    epithet = ""
    if len(tokens) > 1:
        cand = tokens[1].lower()
        if cand not in _AUTHOR_STOP and re.fullmatch(r"[a-z]{2,}", cand):
            epithet = cand
    return f"{genus} {epithet}".strip()


@lru_cache(maxsize=1)
def _tables() -> Tuple[Dict[str, dict], Dict[str, dict]]:
    """返回 (正名索引, 别名索引)。"""
    by_name: Dict[str, dict] = {}
    by_alias: Dict[str, dict] = {}
    if BUILTIN.exists():
        df = pd.read_csv(BUILTIN)
        for _, r in df.iterrows():
            rec = {"cn": str(r["species_cn"]).strip(), "latin": str(r["latin"]).strip(),
                   "family": str(r.get("family", "") or "").strip(),
                   "aliases": [a.strip() for a in str(r.get("aliases", "") or "").split(";") if a.strip()],
                   "source": "内置参考表（lingshu/data/flora_species_cn.csv）"}
            by_name[rec["cn"]] = rec
            by_name.setdefault(rec["latin"].lower(), rec)
            for a in rec["aliases"]:
                by_alias[a] = rec
    return by_name, by_alias


def load_user_reference(path: str | Path) -> int:
    """加载用户自带参考表（列：species_cn, latin, aliases, family），返回条数。"""
    p = Path(path)
    if not p.exists():
        return 0
    df = pd.read_csv(p)
    by_name, by_alias = _tables()
    n = 0
    for _, r in df.iterrows():
        rec = {"cn": str(r.get("species_cn", "")).strip(), "latin": str(r.get("latin", "")).strip(),
               "family": str(r.get("family", "") or "").strip(),
               "aliases": [a.strip() for a in str(r.get("aliases", "") or "").split(";") if a.strip()],
               "source": f"用户参考表（{p}）"}
        if rec["cn"]:
            by_name[rec["cn"]] = rec
        if rec["latin"]:
            by_name[rec["latin"].lower()] = rec
        for a in rec["aliases"]:
            by_alias[a] = rec
        n += 1
    return n


def normalize_species(name: str) -> Tuple[str, str, str]:
    """归一单个物种名，返回 (标准拉丁名, 依据, 置信度)。"""
    raw = str(name).strip()
    if not raw or raw.lower() in ("nan", "none", "na"):
        return "", "空值", "none"

    by_name, by_alias = _tables()

    # 1) 已经是拉丁名
    if _LATIN_RE.match(raw) or (raw[:1].isupper() and " " in raw and raw.isascii()):
        latin = _clean_latin(raw)
        hit = by_name.get(latin.lower())
        if hit:
            return hit["latin"], f"拉丁名精确匹配：{hit['source']}", "high"
        return latin, "用户给定的拉丁名（未在参考库命中，需核对命名人/异名）", "medium"

    # 2) 中文正名
    cn = _norm_cn(raw)
    hit = by_name.get(cn)
    if hit:
        return hit["latin"], f"中文正名匹配：{hit['source']}", "high"

    # 3) 别名
    hit = by_alias.get(cn)
    if hit:
        return hit["latin"], f"别名「{cn}」→ 正名「{hit['cn']}」：{hit['source']}", "medium"

    # 4) 尾部包含（如「云南三七」「二年生三七」）
    for cand, rec in by_name.items():
        if rec["cn"] and cand != rec["latin"].lower() and cn.endswith(cand) and len(cn) > len(cand):
            return rec["latin"], f"尾部匹配「{cn}」→ 正名「{rec['cn']}」（低置信，需人工确认）", "low"

    return "", "参考表未收录", "none"


def species_card(latin: str) -> Dict[str, str]:
    """返回物种卡片（中文名、科、来源），供报告与表格使用。"""
    by_name, _ = _tables()
    hit = by_name.get(str(latin).strip().lower())
    if hit:
        return {"cn": hit["cn"], "latin": hit["latin"], "family": hit["family"], "source": hit["source"]}
    return {"cn": "", "latin": str(latin), "family": "", "source": "参考表未收录"}


def list_species() -> List[dict]:
    by_name, _ = _tables()
    seen, out = set(), []
    for rec in by_name.values():
        if rec["latin"] in seen:
            continue
        seen.add(rec["latin"])
        out.append(rec)
    return sorted(out, key=lambda r: r["cn"])
