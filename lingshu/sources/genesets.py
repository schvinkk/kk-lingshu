"""富集分析引擎：基因集库 + 超几何检验 + BH 校正。

为什么自己做统计而不是直接读网页的 p 值：
* **背景集（universe）必须显式**——用哪个背景集，p 值就完全不同，论文必须写清；
* 结果要能一键重算，服务器改版不影响你的历史结论；
* GO/KEGG/Reactome 用同一套公式，表格才能横向比较。

基因集来源（全部开放）：Enrichr 的 GO_*_2023 / KEGG_2021_Human / Reactome_2022。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence

import numpy as np
import pandas as pd
from scipy.stats import hypergeom

from ..cache import fetch

LIB_BASE = "https://maayanlab.cloud/Enrichr/geneSetLibrary?mode=text&libraryName="

LIBRARIES = {
    "GO_BP": "GO_Biological_Process_2023",
    "GO_CC": "GO_Cellular_Component_2023",
    "GO_MF": "GO_Molecular_Function_2023",
    "KEGG": "KEGG_2021_Human",
    "Reactome": "Reactome_2022",
}

CATEGORY_CN = {
    "GO_BP": "GO 生物过程",
    "GO_CC": "GO 细胞组分",
    "GO_MF": "GO 分子功能",
    "KEGG": "KEGG 通路",
    "Reactome": "Reactome 通路",
}

_TERM_ID = re.compile(r"\((GO:\d+|R-HSA-\d+|hsa\d+|KEGG:\S+)\)\s*$")


@dataclass
class GeneSetLibrary:
    key: str
    name: str
    terms: Dict[str, List[str]]  # term -> genes
    term_ids: Dict[str, str]

    @property
    def universe(self) -> set:
        out: set = set()
        for g in self.terms.values():
            out.update(g)
        return out


_CACHE: Dict[str, GeneSetLibrary] = {}

# KEGG 通路 ID 映射（Enrichr 的 KEGG_2021_Human 只给通路名、不给 hsa 编号；
# 论文通常需要 hsa 编号。用 KEGG 官方 REST 的 hsa 通路列表补全，带缓存）
KEGG_LIST_URL = "https://rest.kegg.jp/list/pathway/hsa"
_KEGG_IDS: Optional[Dict[str, str]] = None


def kegg_id_map(refresh: bool = False) -> Dict[str, str]:
    """返回 {通路名小写: hsa 编号}；离线且无缓存时返回空字典（不影响富集主结果）。"""
    global _KEGG_IDS
    if _KEGG_IDS is not None and not refresh:
        return _KEGG_IDS
    out: Dict[str, str] = {}
    try:
        text = fetch(KEGG_LIST_URL, source="KEGG", note="KEGG pathway list (hsa) for ID annotation")
        for line in str(text).splitlines():
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            pid, name = parts[0].strip(), parts[1].strip()
            name = re.sub(r"\s*-\s*Homo sapiens \(human\)\s*$", "", name).strip()
            out[name.lower()] = pid
    except Exception:
        out = {}
    _KEGG_IDS = out
    return out


def _fill_kegg_ids(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty or "description" not in df.columns:
        return df
    kmap = kegg_id_map()
    if not kmap:
        return df
    df = df.copy()
    ids = []
    for term, cur in zip(df["description"], df.get("id", [""] * len(df))):
        cur = "" if pd.isna(cur) else str(cur).strip()
        if cur:
            ids.append(cur)
            continue
        key = re.sub(r"\s*-\s*Homo sapiens \(human\)\s*$", "", str(term)).strip().lower()
        ids.append(kmap.get(key, ""))
    df["id"] = ids
    return df



def load_library(key: str) -> GeneSetLibrary:
    """下载并解析一个基因集库（本地缓存，二次运行不再联网）。"""
    if key in _CACHE:
        return _CACHE[key]
    lib_name = LIBRARIES.get(key, key)
    text = fetch(LIB_BASE + lib_name, source="Enrichr", note=f"gene set library {lib_name}")
    terms: Dict[str, List[str]] = {}
    term_ids: Dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = [p for p in line.split("\t")]
        if len(parts) < 3:
            continue
        raw = parts[0].strip()
        genes = [g.strip() for g in parts[1:] if g.strip()]
        if not genes:
            continue
        m = _TERM_ID.search(raw)
        tid = m.group(1) if m else ""
        name = _TERM_ID.sub("", raw).strip() if m else raw
        terms[name] = sorted(set(genes))
        term_ids[name] = tid
    lib = GeneSetLibrary(key=key, name=lib_name, terms=terms, term_ids=term_ids)
    _CACHE[key] = lib
    return lib


def bh_adjust(pvals: Sequence[float]) -> np.ndarray:
    """Benjamini-Hochberg FDR（与 R 的 p.adjust(method="BH") 一致）。"""
    p = np.asarray(pvals, dtype=float)
    n = p.size
    if n == 0:
        return p
    order = np.argsort(p)
    ranked = p[order] * n / np.arange(1, n + 1)
    ranked = np.minimum.accumulate(ranked[::-1])[::-1]
    out = np.empty(n)
    out[order] = np.clip(ranked, 0, 1)
    return out


def enrich(
    genes: Iterable[str],
    library_key: str,
    background: Optional[Iterable[str]] = None,
    min_term_size: int = 5,
    max_term_size: int = 500,
    fdr_alpha: float = 0.05,
) -> pd.DataFrame:
    """对一组基因做超几何富集。

    Parameters
    ----------
    genes: 目标基因集（通常是"成分-疾病"交集靶点）
    library_key: GO_BP / GO_CC / GO_MF / KEGG / Reactome
    background: 背景基因集；默认取该库全部已注释基因（等价于 clusterProfiler 的 universe）
    """
    lib = load_library(library_key)
    universe = set(background) if background is not None else lib.universe
    query = {g.strip() for g in genes if g and g.strip()} & universe
    n = len(query)
    N = len(universe)
    if n == 0:
        return _empty_frame(library_key)

    rows = []
    for term, gs in lib.terms.items():
        gset = set(gs) & universe
        K = len(gset)
        if K < min_term_size or K > max_term_size:
            continue
        hit = sorted(query & gset)
        k = len(hit)
        if k == 0:
            continue
        p = float(hypergeom.sf(k - 1, N, K, n))
        rows.append(
            {
                "category": library_key,
                "category_cn": CATEGORY_CN.get(library_key, library_key),
                "id": lib.term_ids.get(term, ""),
                "description": term,
                "gene_count": k,
                "term_size": K,
                "query_size": n,
                "background_size": N,
                "pvalue": p,
                "gene_ratio": k / n,
                "bg_ratio": K / N,
                "fold_enrichment": (k / n) / (K / N) if K else np.nan,
                "rich_factor": k / K if K else np.nan,
                "genes": "/".join(hit),
            }
        )
    if not rows:
        return _empty_frame(library_key)
    df = pd.DataFrame(rows)
    df["p_adjust"] = bh_adjust(df["pvalue"].values)
    if library_key == "KEGG":
        df = _fill_kegg_ids(df)
    df = df.sort_values(["p_adjust", "pvalue"]).reset_index(drop=True)
    df["significant"] = df["p_adjust"] <= fdr_alpha
    return df


def _empty_frame(key: str) -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            "category",
            "category_cn",
            "id",
            "description",
            "gene_count",
            "term_size",
            "query_size",
            "background_size",
            "pvalue",
            "p_adjust",
            "gene_ratio",
            "bg_ratio",
            "fold_enrichment",
            "rich_factor",
            "genes",
            "significant",
        ]
    )


def enrich_many(
    genes: Iterable[str],
    libraries: Sequence[str] = ("GO_BP", "GO_CC", "GO_MF", "KEGG"),
    fdr_alpha: float = 0.05,
) -> Dict[str, pd.DataFrame]:
    return {k: enrich(genes, k, fdr_alpha=fdr_alpha) for k in libraries}


def enrichr_live(genes: Iterable[str], library: str = "KEGG_2021_Human") -> pd.DataFrame:
    """调用 Enrichr 在线服务做交叉验证（可选，不作为主结果）。"""
    import json

    glist = "\n".join([g for g in genes if g])
    if not glist:
        return pd.DataFrame()
    add = fetch(
        "https://maayanlab.cloud/Enrichr/addList",
        source="Enrichr",
        method="POST",
        form={"list": glist, "description": "lingshu cross-check"},
    )
    uid = json.loads(add)["userListId"]
    txt = fetch(
        "https://maayanlab.cloud/Enrichr/enrich",
        source="Enrichr",
        params={"userListId": uid, "backgroundType": library},
    )
    data = json.loads(txt)
    rows = data.get(library, [])
    cols = [
        "rank",
        "term",
        "pvalue",
        "zscore",
        "combined_score",
        "genes",
        "adjusted_pvalue",
        "old_pvalue",
        "old_adjusted_pvalue",
    ]
    df = pd.DataFrame(rows, columns=cols)
    df["genes"] = df["genes"].apply(lambda g: "/".join(g) if isinstance(g, list) else g)
    return df
