"""STRING：蛋白-蛋白相互作用（PPI）网络。"""

from __future__ import annotations

from typing import Iterable, List

import pandas as pd

from ..cache import fetch

API = "https://string-db.org/api/tsv"


def version() -> str:
    try:
        txt = fetch(f"{API}/version", source="STRING")
        return txt.strip().splitlines()[-1].split("\t")[-1]
    except Exception:
        return "unknown"


def network(
    genes: Iterable[str],
    score: int = 400,
    species: int = 9606,
    chunk: int = 90,
) -> pd.DataFrame:
    """按 STRING 置信度阈值取互作边。自动分批，避免 URL 过长。"""
    genes = [g for g in dict.fromkeys(genes) if g]
    frames: List[pd.DataFrame] = []
    for i in range(0, len(genes), chunk):
        part = genes[i : i + chunk]
        txt = fetch(
            f"{API}/network",
            source="STRING",
            params={
                "identifiers": "\r".join(part),
                "species": species,
                "required_score": score,
                "caller_identity": "lingshu",
            },
            note=f"PPI required_score={score}",
        )
        lines = [ln for ln in txt.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        header = lines[0].split("\t")
        rows = [ln.split("\t") for ln in lines[1:]]
        frames.append(pd.DataFrame(rows, columns=header))
    if not frames:
        return pd.DataFrame(columns=["preferredName_A", "preferredName_B", "score"])
    df = pd.concat(frames, ignore_index=True)
    df = df[["preferredName_A", "preferredName_B", "score"]].copy()
    df["score"] = pd.to_numeric(df["score"], errors="coerce")
    df = df.dropna(subset=["score"])
    df["pair"] = df.apply(lambda r: tuple(sorted([r.preferredName_A, r.preferredName_B])), axis=1)
    df = df.drop_duplicates("pair").drop(columns="pair")
    df["score_norm"] = df["score"] / 1000.0
    return df.reset_index(drop=True)
