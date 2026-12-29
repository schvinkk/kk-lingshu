"""Open Targets Platform：疾病 → 靶点关联（开放、免密钥、带证据评分）。"""

from __future__ import annotations

from typing import Dict, List, Optional

import pandas as pd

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
    """把自由文本疾病名解析成 EFO/MONDO id。"""
    hits = _gql(_SEARCH, {"q": query}).get("search", {}).get("hits", [])
    if not hits:
        return None
    best = hits[0]
    return {"id": best["id"], "name": best["name"], "candidates": hits}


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
