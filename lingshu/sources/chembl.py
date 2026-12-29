"""ChEMBL：基于实测生物活性的成分→靶点证据（SEA / 反向对接的开放替代）。"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import pandas as pd

from ..cache import fetch_json

BASE = "https://www.ebi.ac.uk/chembl/api/data"


def molecule_by_smiles(smiles: str) -> Optional[Dict]:
    """按 SMILES 精确匹配 ChEMBL 分子（flexmatch，兼顾立体化学缺失）。"""
    if not smiles:
        return None
    url = f"{BASE}/molecule.json"
    try:
        data = fetch_json(
            url,
            source="ChEMBL",
            params={
                "molecule_structures__canonical_smiles__flexmatch": smiles,
                "limit": 1,
            },
        )
    except Exception:
        return None
    mols = data.get("molecules") or []
    if not mols:
        return None
    m = mols[0]
    return {
        "chembl_id": m.get("molecule_chembl_id"),
        "pref_name": m.get("pref_name"),
        "max_phase": m.get("max_phase"),
    }


def molecule_targets(
    chembl_id: str,
    pchembl_cutoff: float = 5.0,
    limit: int = 2000,
) -> pd.DataFrame:
    """取某分子的**人源实测活性**靶点（pChEMBL ≥ 阈值，约等于 IC50/Ki ≤ 10 μM）。"""
    url = f"{BASE}/activity.json"
    params = {
        "molecule_chembl_id": chembl_id,
        "pchembl_value__gte": pchembl_cutoff,
        "target_organism": "Homo sapiens",
        "limit": limit,
    }
    try:
        data = fetch_json(url, source="ChEMBL", params=params)
    except Exception:
        return pd.DataFrame()
    acts = data.get("activities") or []
    if not acts:
        return pd.DataFrame()
    df = pd.DataFrame(acts)
    keep = [
        c
        for c in [
            "target_chembl_id",
            "target_pref_name",
            "pchembl_value",
            "standard_type",
            "standard_value",
            "standard_units",
            "assay_chembl_id",
        ]
        if c in df.columns
    ]
    df = df[keep].copy()
    df["pchembl_value"] = pd.to_numeric(df["pchembl_value"], errors="coerce")
    # 同一靶点多条活性记录：保留最强证据
    df = (
        df.sort_values("pchembl_value", ascending=False)
        .drop_duplicates(subset=["target_chembl_id"])
        .reset_index(drop=True)
    )
    return df


def target_genes(target_chembl_id: str) -> List[str]:
    """ChEMBL 靶点 → HGNC gene symbol（蛋白复合物返回全部亚基）。"""
    url = f"{BASE}/target/{target_chembl_id}.json"
    try:
        data = fetch_json(url, source="ChEMBL")
    except Exception:
        return []
    genes: List[str] = []
    for comp in data.get("target_components", []) or []:
        for syn in comp.get("target_component_synonyms", []) or []:
            if syn.get("syn_type") in ("GENE_SYMBOL",):
                g = (syn.get("component_synonym") or "").strip()
                if g and g not in genes:
                    genes.append(g)
    return genes


def compound_target_pairs(
    compounds: pd.DataFrame,
    pchembl_cutoff: float = 5.0,
    name_col: str = "name",
    smiles_col: str = "smiles",
    id_col: str = "compound_id",
    max_targets_per_compound: int = 300,
) -> pd.DataFrame:
    """批量：成分表 → 成分-靶点关系表（长表）。"""
    rows = []
    for _, row in compounds.iterrows():
        cid = str(row[id_col])
        smiles = row.get(smiles_col) or ""
        mol = molecule_by_smiles(smiles) if smiles else None
        if not mol:
            continue
        acts = molecule_targets(mol["chembl_id"], pchembl_cutoff=pchembl_cutoff)
        if acts.empty:
            continue
        acts = acts.head(max_targets_per_compound)
        for _, a in acts.iterrows():
            for gene in target_genes(a["target_chembl_id"]):
                rows.append(
                    {
                        "compound_id": cid,
                        "gene": gene,
                        "source": "ChEMBL",
                        "evidence": f"pChEMBL={a['pchembl_value']:.2f} {a.get('standard_type') or ''}".strip(),
                        "score": a["pchembl_value"],
                        "chembl_molecule": mol["chembl_id"],
                        "chembl_target": a["target_chembl_id"],
                        "target_name": a.get("target_pref_name"),
                    }
                )
    if not rows:
        return pd.DataFrame(
            columns=["compound_id", "gene", "source", "evidence", "score"]
        )
    return pd.DataFrame(rows).drop_duplicates(subset=["compound_id", "gene"]).reset_index(drop=True)
