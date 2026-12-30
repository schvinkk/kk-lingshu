"""成分可信度复核标记（curated review flags）。

为什么需要这一层
----------------
公开数据库（如 SymMap）把多首复方、多味药材的成分-药材关系聚合成一张表，难免出现
两类问题：

1. **初级代谢物 / 溶剂 / 加工产物混入**：氨基酸、糖、有机酸、甘油、5-HMF 等
   普遍存在于任何植物，把它们当作"活性成分"写进论文会被审稿人质疑；
2. **跨药材错配**：某成分被记在并不含它的药材名下（例如把黄芩苷记在丹参上、
   把氯霉素记在植物药上），这类条目会凭空放大网络规模。

本模块不改动原始数据，只在筛选表上追加两列：
``review_flag``（是否建议人工复核）与 ``review_reason``（原因）。
是否删除由使用者决定（CLI：``--drop-review``）。标记清单为人工维护，
位于 ``lingshu/data/compound_review_cn.csv``，可自行增删。
"""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data" / "compound_review_cn.csv"


@lru_cache(maxsize=1)
def _rules() -> List[Dict[str, str]]:
    if not DATA.exists():
        return []
    out = []
    with DATA.open(encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            pat = (row.get("pattern") or "").strip().lower()
            if not pat:
                continue
            expect = [h.strip() for h in (row.get("expect_herbs") or "").split("|") if h.strip()]
            try:
                rx = re.compile(r"\b" + re.escape(pat) + r"\b")
            except re.error:
                rx = re.compile(re.escape(pat))
            out.append(
                {
                    "pattern": pat,
                    "regex": rx,
                    "category": (row.get("category") or "").strip(),
                    "note": (row.get("note") or "").strip(),
                    "expect": expect,
                }
            )
    return out


def check_name(name: str, herb_cn: Optional[str] = None) -> Optional[str]:
    """返回复核原因；无需复核时返回 None。"""
    low = (name or "").strip().lower()
    if not low:
        return None
    herb = (herb_cn or "").strip()
    for r in _rules():
        if not r["regex"].search(low):
            continue
        if r["expect"] and herb and herb in r["expect"]:
            continue  # 该药材本来就有这个成分，不算错配
        return f"{r['category']}：{r['note']}"
    return None


def flag_review(df: pd.DataFrame, name_col: str = "name", herb_col: str = "herb_cn") -> pd.DataFrame:
    """给成分表追加 ``review_flag`` / ``review_reason`` 两列（幂等）。"""
    out = df.copy()
    if out.empty:
        out["review_flag"] = []
        out["review_reason"] = []
        return out
    reasons = []
    for _, row in out.iterrows():
        herb = row.get(herb_col) if herb_col in out.columns else None
        reasons.append(check_name(str(row.get(name_col, "")), None if pd.isna(herb) else str(herb)))
    out["review_flag"] = [r is not None for r in reasons]
    out["review_reason"] = reasons
    return out
