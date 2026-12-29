"""PubChem PUG-REST：成分身份与分子描述符。"""

from __future__ import annotations

import time
from typing import Dict, List, Optional

import pandas as pd

from ..cache import fetch_json

BASE = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"
PROPS = "IsomericSMILES,CanonicalSMILES,MolecularWeight,XLogP,MolecularFormula,IUPACName"


def compound_by_name(name: str) -> Optional[Dict]:
    """按名称取一个成分的规范信息；查不到返回 None（不猜）。"""
    url = f"{BASE}/compound/name/{name.strip()}/property/{PROPS}/JSON"
    try:
        data = fetch_json(url, source="PubChem", params={})
    except Exception:
        return None
    props = data.get("PropertyTable", {}).get("Properties", [])
    if not props:
        return None
    p = props[0]
    return {
        "cid": str(p.get("CID", "")),
        "name": name.strip(),
        "smiles": p.get("SMILES") or p.get("CanonicalSMILES") or p.get("IsomericSMILES") or "",
        "mw": p.get("MolecularWeight"),
        "xlogp": p.get("XLogP"),
        "formula": p.get("MolecularFormula"),
    }


def annotate(names: List[str], pause: float = 0.0) -> pd.DataFrame:
    """批量注释成分，返回 cid/smiles/mw/xlogp 等列。"""
    rows = []
    for n in names:
        info = compound_by_name(n)
        if info:
            rows.append(info)
        if pause:
            time.sleep(pause)
    if not rows:
        return pd.DataFrame(columns=["name", "cid", "smiles", "mw", "xlogp", "formula"])
    return pd.DataFrame(rows)
