"""疾病名别名层：中文病名 / 英文缩写 / 旧称 → Open Targets（EFO / MONDO）条目。

为什么需要这一层：
    Open Targets 的 search 接口只认数据库里的英文正式名，输入 ``MAFLD``、
    ``脂肪肝``、``代谢相关脂肪性肝病`` 都会直接返回空——这几乎是所有中文
    网络药理学作者第一次用在线接口时踩的坑。灵素在这里维护一张**逐条人工核对
    过条目 ID 的别名表**（``data/disease_aliases_cn.csv``），命中即用，
    未命中再回落到 Open Targets 检索，并在失败时给出可用名称建议。

严谨性约定：
    1. 别名表只做"名称 → 条目 ID"的映射，不改动任何靶点数据；
    2. 每个条目都记录 ``note``，说明映射口径（例如 MAFLD 沿用 non-alcoholic
       fatty liver 条目），论文方法学中应如实写出所使用的 EFO/MONDO ID；
    3. 无法确定对应条目的病名（如"围绝经期综合征"）**不硬凑**，直接提示改用
       自备基因列表。
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

_TABLE = Path(__file__).resolve().parent.parent / "data" / "disease_aliases_cn.csv"

_PUNCT = re.compile(r"[（(].*?[)）]")
_SPACE = re.compile(r"\s+")


def normalize(name: str) -> str:
    """统一大小写、全半角、连字符与多余空格，便于别名比对。"""
    s = unicodedata.normalize("NFKC", str(name or ""))
    s = s.strip().lower()
    s = s.replace("–", "-").replace("—", "-").replace("－", "-")
    s = s.replace("-", " ")
    s = _PUNCT.sub(" ", s)
    s = re.sub(r"[，,；;、/]+", " ", s)
    s = _SPACE.sub(" ", s).strip()
    return s


@lru_cache(maxsize=1)
def load_table() -> List[Dict[str, str]]:
    """读取别名表（只读一次，进程内缓存）。"""
    import csv

    if not _TABLE.exists():
        return []
    with _TABLE.open(encoding="utf-8-sig", newline="") as fh:
        rows = [dict(r) for r in csv.DictReader(fh)]
    for r in rows:
        r["alias"] = (r.get("alias") or "").strip()
        r["efo_id"] = (r.get("efo_id") or "").strip()
        r["_norm_alias"] = normalize(r["alias"])
        r["_norm_en"] = normalize(r.get("name_en") or "")
    return [r for r in rows if r["alias"] and r["efo_id"]]


def lookup(query: str) -> Optional[Dict]:
    """把中文/缩写/旧称解析成 Open Targets 条目。

    返回 ``{id, name, matched, name_cn, note, exact}``，未命中返回 ``None``。
    """
    q = normalize(query)
    if not q:
        return None
    rows = load_table()

    # 1) 别名精确命中
    for r in rows:
        if r["_norm_alias"] == q:
            return _hit(r, query, exact=True)

    # 2) 英文正式名命中（MAFLD 之类缩写写全时也能落到同一条目）
    for r in rows:
        if r["_norm_en"] and r["_norm_en"] == q:
            return _hit(r, query, exact=False)

    # 3) 包含关系（"中药治疗代谢相关脂肪性肝病" 这类带修饰语的输入）
    if len(q) >= 4:
        cands = [r for r in rows if len(r["_norm_alias"]) >= 4 and r["_norm_alias"] in q]
        if cands:
            cands.sort(key=lambda r: len(r["_norm_alias"]), reverse=True)
            return _hit(cands[0], query, exact=False)
    return None


def _hit(row: Dict[str, str], query: str, exact: bool) -> Dict:
    return {
        "id": row["efo_id"],
        "name": row.get("name_en") or row["alias"],
        "name_cn": row.get("name_cn") or row["alias"],
        "matched": row["alias"],
        "note": row.get("note", ""),
        "exact": exact,
        "source": "灵素疾病别名表（data/disease_aliases_cn.csv）",
        "query": str(query),
    }


def _bigrams(s: str) -> set:
    t = s.replace(" ", "")
    return {t[i:i + 2] for i in range(len(t) - 1)} if len(t) >= 2 else set()


def suggestions(query: str, limit: int = 6) -> List[str]:
    """给失败输入找几个"看起来像"的可选病名，用于错误提示。

    中文病名没有空格，按词切分不可行，这里用二元字组（bigram）重合度兜底，
    避免"围绝经期综合征"这类未收录病名连候选都提示不出来。
    """
    q = normalize(query)
    rows = load_table()
    qb = _bigrams(q)
    scored: List[tuple] = []
    tokens = [t for t in q.split() if len(t) >= 2]
    for r in rows:
        a = r["_norm_alias"]
        score = 0.0
        if q and (q in a or a in q):
            score += 10
        for t in tokens:
            if t in a or t in r["_norm_en"]:
                score += 3
        if qb:
            ab = _bigrams(a)
            if ab:
                score += 6 * len(qb & ab) / len(qb | ab)
        if score >= 2.0:
            scored.append((score, r["alias"], r.get("name_cn") or "", r["efo_id"]))
    scored.sort(key=lambda x: (-x[0], len(x[1])))
    out: List[str] = []
    seen = set()
    for _, alias, cn, eid in scored:
        key = (alias, eid)
        if key in seen:
            continue
        seen.add(key)
        out.append(f"{alias}（{cn}，{eid}）" if cn and cn != alias else f"{alias}（{eid}）")
        if len(out) >= limit:
            break
    return out


def all_entries() -> List[Dict[str, str]]:
    """全部可用病名（去重后按中文名排序），供文档/界面展示。"""
    rows = load_table()
    uniq: Dict[tuple, Dict[str, str]] = {}
    for r in rows:
        uniq.setdefault((r["alias"], r["efo_id"]), r)
    return sorted(uniq.values(), key=lambda r: r["alias"])
