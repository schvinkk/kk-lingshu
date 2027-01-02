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
    """取某分子的**全部合格人源实测活性记录**（pChEMBL ≥ 阈值，约等于 IC50/Ki ≤ 10 μM）。

    同一靶点的不同 activity / assay / 文献记录分别保留；下游网络计算可对 compound-gene 关系去重，
    但证据归档不得在采集阶段提前折叠。
    """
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
            "activity_id",
            "document_chembl_id",
            "target_chembl_id",
            "target_pref_name",
            "pchembl_value",
            "standard_type",
            "standard_value",
            "standard_units",
            "standard_relation",
            "assay_chembl_id",
            "assay_description",
            "assay_type",
            "assay_organism",
            "target_organism",
            "assay_tax_id",
            "target_tax_id",
            "bao_label",
            "data_validity_comment",
            "potential_duplicate",
        ]
        if c in df.columns
    ]
    df = df[keep].copy()
    df["pchembl_value"] = pd.to_numeric(df["pchembl_value"], errors="coerce")
    # 保留同一靶点的全部合格活性记录：不同 assay / 文献记录是独立证据，
    # 不应在数据采集阶段就被“最强值”折叠。下游网络分析可按成分-基因关系去重，
    # 但 evidence_records 必须保留每条 activity 记录。
    return df.sort_values("pchembl_value", ascending=False, kind="mergesort").reset_index(drop=True)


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
    """批量：成分表 → 成分-靶点证据长表；同一成分-靶点的不同 ChEMBL activity 分别保留。"""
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
        # 限额针对不同靶点，而不是 activity 行数；选中靶点后保留其全部合格测量记录。
        if max_targets_per_compound <= 0:
            continue
        target_priority = (
            acts.dropna(subset=["target_chembl_id"])
            .groupby("target_chembl_id", sort=False)["pchembl_value"]
            .max()
            .sort_values(ascending=False, kind="mergesort")
        )
        selected_targets = set(target_priority.head(max_targets_per_compound).index)
        acts = acts[acts["target_chembl_id"].isin(selected_targets)]
        for _, a in acts.iterrows():
            for gene in target_genes(a["target_chembl_id"]):
                rows.append(
                    {
                        "compound_id": cid,
                        "gene": gene,
                        "source": "ChEMBL",
                        "evidence": f"pChEMBL={a['pchembl_value']:.2f} {a.get('standard_type') or ''}".strip(),
                        "score": a["pchembl_value"],
                        "pchembl_value": a["pchembl_value"],
                        "chembl_molecule": mol["chembl_id"],
                        "chembl_activity_id": a.get("activity_id"),
                        "chembl_document_id": a.get("document_chembl_id"),
                        "chembl_target": a["target_chembl_id"],
                        "target_name": a.get("target_pref_name"),
                        "standard_type": a.get("standard_type"),
                        "standard_relation": a.get("standard_relation"),
                        "standard_value": a.get("standard_value"),
                        "standard_units": a.get("standard_units"),
                        "assay_chembl_id": a.get("assay_chembl_id"),
                        "assay_description": a.get("assay_description"),
                        "assay_type": a.get("assay_type"),
                        "assay_organism": a.get("assay_organism"),
                        "target_organism": a.get("target_organism"),
                        "assay_tax_id": a.get("assay_tax_id"),
                        "target_tax_id": a.get("target_tax_id"),
                        "bao_label": a.get("bao_label"),
                        "data_validity_comment": a.get("data_validity_comment"),
                        "potential_duplicate": a.get("potential_duplicate"),
                    }
                )
    if not rows:
        return pd.DataFrame(
            columns=["compound_id", "gene", "source", "evidence", "score",
                     "chembl_activity_id", "chembl_document_id", "assay_chembl_id"]
        )
    result = pd.DataFrame(rows)
    # activity_id 是一条测量记录的身份；同一成分-靶点的多个 assay 必须保留。
    if "chembl_activity_id" in result.columns and result["chembl_activity_id"].notna().any():
        result = result.drop_duplicates(subset=["compound_id", "gene", "chembl_activity_id"])
    else:
        result = result.drop_duplicates(subset=["compound_id", "gene", "evidence", "assay_chembl_id"])
    if "pchembl_value" in result.columns:
        result = result.sort_values("pchembl_value", ascending=False, kind="mergesort")
    return result.reset_index(drop=True)
