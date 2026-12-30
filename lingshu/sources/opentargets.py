"""Open Targets Platform：疾病 → 靶点关联（开放、免密钥、带证据评分）。"""

from __future__ import annotations

from typing import Dict, List, Optional

import pandas as pd

from . import disease_alias
from ..cache import fetch

API = "https://api.platform.opentargets.org/api/v4/graphql"

_SEARCH = """
query($q:String!){
  search(queryString:$q, entityNames:["disease"], page:{index:0,size:8}){
    hits{ id name entity }
  }
}
"""

_TARGETS = """
query($id:String!, $index:Int!, $size:Int!){
  disease(efoId:$id){
    name
    associatedTargets(page:{index:$index,size:$size}){
      count
      rows{
        score
        target{ id approvedSymbol approvedName }
        datatypeScores{ id score }
      }
    }
  }
}
"""


def _gql(query: str, variables: Dict) -> dict:
    import json

    text = fetch(
        API,
        source="Open Targets",
        method="POST",
        json_body={"query": query, "variables": variables},
    )
    payload = json.loads(text)
    if payload.get("errors"):
        raise RuntimeError(f"Open Targets 返回错误：{payload['errors'][:1]}")
    return payload.get("data", {})


def resolve_disease(query: str) -> Optional[Dict]:
    """把自由文本疾病名解析成 EFO/MONDO id。

    解析顺序（v0.19.6 起）：
        1. 先查**灵素疾病别名表**（中文名 / MAFLD 等缩写 / 旧称），命中即返回；
        2. 未命中再走 Open Targets 官方全文检索；
        3. 官方检索失败时，用归一化后的写法（去连字符、括号）再试一次，
           避免 ``metabolic dysfunction-associated fatty liver disease``
           这类带连字符的长名称被接口判为无结果。

    返回值额外带 ``resolution`` 字段，说明这一步是怎么命中的，便于在论文
    方法学部分如实交代（例如"MAFLD 映射至 EFO_1001248"）。
    """
    alias_hit = disease_alias.lookup(query)
    if alias_hit:
        return {
            "id": alias_hit["id"],
            "name": alias_hit["name"],
            "candidates": [{"id": alias_hit["id"], "name": alias_hit["name"]}],
            "resolution": {
                "method": "灵素疾病别名表",
                "query": str(query),
                "matched_alias": alias_hit["matched"],
                "name_cn": alias_hit.get("name_cn"),
                "note": alias_hit.get("note", ""),
            },
        }

    for probe in (str(query), disease_alias.normalize(query)):
        if not probe:
            continue
        hits = _gql(_SEARCH, {"q": probe}).get("search", {}).get("hits", [])
        if hits:
            best = hits[0]
            return {
                "id": best["id"],
                "name": best["name"],
                "candidates": hits,
                "resolution": {
                    "method": "Open Targets 全文检索",
                    "query": str(query),
                    "probe": probe,
                    "note": "",
                },
            }
    return None


def disease_error_message(query: str) -> str:
    """Open Targets 完全无法解析时的可执行提示（含候选名与退路）。"""
    hints = disease_alias.suggestions(query)
    msg = f"Open Targets 无法解析疾病名：{query}"
    if hints:
        msg += "\n  可能是以下病名之一：" + "；".join(hints)
    msg += (
        "\n  三种改法：①改用英文正式名（如 metabolic dysfunction-associated "
        "fatty liver disease）；②改用中文病名（灵素内置常见病别名表，如 脂肪肝、"
        "2型糖尿病、痛风）；③用 --disease-genes 直接给 GeneCards/OMIM/DisGeNET "
        "导出的基因列表（最贴近中文论文的常规做法）。"
    )
    return msg


def disease_targets(
    efo_id: str,
    size: int = 1000,
    min_score: float = 0.0,
    max_targets: int = 500,
    page_size: int = 500,
) -> pd.DataFrame:
    """取疾病关联靶点（按综合评分降序）。

    注意：Open Targets 的 ``page.index`` 是**页码**而非偏移量，
    因此这里按页递增，每页 ``page_size`` 条，直到取够 ``size`` 条。
    """
    rows: List[dict] = []
    page = 0
    while len(rows) < size:
        data = _gql(_TARGETS, {"id": efo_id, "index": page, "size": page_size})
        disease = data.get("disease") or {}
        block = disease.get("associatedTargets") or {}
        got = block.get("rows") or []
        if not got:
            break
        rows.extend(got)
        total = block.get("count", 0)
        page += 1
        if len(rows) >= total:
            break

    df = pd.DataFrame(
        [
            {
                "gene": r["target"]["approvedSymbol"],
                "ensembl": r["target"]["id"],
                "target_name": r["target"]["approvedName"],
                "score": float(r.get("score") or 0.0),
                "source": "Open Targets",
            }
            for r in rows
            if r.get("target", {}).get("approvedSymbol")
        ]
    )
    if df.empty:
        return df
    df = df[df["score"] >= min_score]
    df = df.sort_values("score", ascending=False).drop_duplicates("gene")
    if max_targets:
        df = df.head(max_targets)
    return df.reset_index(drop=True)


def search_disease_table(query: str, limit: int = 5) -> pd.DataFrame:
    info = resolve_disease(query)
    if not info:
        return pd.DataFrame(columns=["id", "name"])
    return pd.DataFrame(info["candidates"][:limit])[["id", "name"]]
