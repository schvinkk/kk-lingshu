"""STRING：蛋白-蛋白相互作用（PPI）网络。"""

from __future__ import annotations

from typing import Iterable, List

import pandas as pd

from ..cache import fetch

API = "https://string-db.org/api/tsv"

_EDGE_COLS = ["preferredName_A", "preferredName_B", "score"]


def version() -> str:
    try:
        txt = fetch(f"{API}/version", source="STRING")
        lines = [ln for ln in txt.strip().splitlines() if ln.strip()]
        parts = lines[-1].split("\t") if lines else []
        # 返回两列：string_version、stable_address；取版本号而不是 URL
        return parts[0].strip() if parts and parts[0].strip() else "unknown"
    except Exception:
        return "unknown"


def _parse_network_tsv(txt: str) -> pd.DataFrame:
    lines = [ln for ln in txt.splitlines() if ln.strip()]
    if len(lines) < 2:
        return pd.DataFrame(columns=_EDGE_COLS)
    header = lines[0].split("\t")
    rows = [ln.split("\t") for ln in lines[1:]]
    df = pd.DataFrame(rows, columns=header)
    for col in _EDGE_COLS:
        if col not in df.columns:
            return pd.DataFrame(columns=_EDGE_COLS)
    df = df[_EDGE_COLS].copy()
    df["score"] = pd.to_numeric(df["score"], errors="coerce")
    df = df.dropna(subset=["score"])
    df["pair"] = df.apply(lambda r: tuple(sorted([r.preferredName_A, r.preferredName_B])), axis=1)
    df = df.drop_duplicates("pair").drop(columns="pair")
    # STRING /tsv/network 返回的 score 已是 0–1 置信度；仅对 0–1000 旧格式才除以 1000
    df["score_norm"] = df["score"].where(df["score"] <= 1.0, df["score"] / 1000.0)
    return df.reset_index(drop=True)


def network(
    genes: Iterable[str],
    score: int = 400,
    species: int = 9606,
    chunk: int = 2000,
) -> pd.DataFrame:
    """按 STRING 置信度阈值取互作边。

    优先用 **单次 POST** 提交全部基因（STRING 官方支持 POST，最多约 2000 个标识符）。
    早期版本把基因切成 90 个一批、每批单独请求，会**漏掉跨批的互作边**——目标基因
    一多（真实复方常见 100+ 共同靶点）PPI 就会不完整。现在改为一次 POST；只有基因数
    超过 ``chunk`` 或 POST 不被服务端接受时，才退回分批 GET（并尽量按大块分批）。
    """
    genes = [g for g in dict.fromkeys(genes) if g]
    if not genes:
        return pd.DataFrame(columns=_EDGE_COLS + ["score_norm"])

    frames: List[pd.DataFrame] = []
    # 1) 首选：单次 POST（不切块，避免跨批边丢失）
    if len(genes) <= chunk:
        try:
            txt = fetch(
                f"{API}/network",
                source="STRING",
                method="POST",
                form={
                    "identifiers": "\r".join(genes),
                    "species": str(species),
                    "required_score": str(score),
                    "caller_identity": "lingshu",
                },
                note=f"PPI required_score={score} (POST, n={len(genes)})",
            )
            return _parse_network_tsv(txt)
        except Exception:
            pass  # 回退到分批 GET

    # 2) 回退：分批 GET（每块独立）
    for i in range(0, len(genes), 90):
        part = genes[i : i + 90]
        txt = fetch(
            f"{API}/network",
            source="STRING",
            params={
                "identifiers": "\r".join(part),
                "species": species,
                "required_score": score,
                "caller_identity": "lingshu",
            },
            note=f"PPI required_score={score} (GET chunk {i // 90 + 1})",
        )
        df = _parse_network_tsv(txt)
        if not df.empty:
            frames.append(df)
    if not frames:
        return pd.DataFrame(columns=_EDGE_COLS + ["score_norm"])
    out = pd.concat(frames, ignore_index=True)
    out = out.drop_duplicates(subset=["preferredName_A", "preferredName_B"])
    return out.reset_index(drop=True)


def mapping(genes: Iterable[str], species: int = 9606) -> pd.DataFrame:
    """核对 STRING 把每个基因名解析成了哪个蛋白（``get_string_ids``，每次 1 条）。

    为什么必须核对：STRING 的模糊匹配偶尔会把一个 symbol 解析到**同家族的另一
    个蛋白**——真实踩到过的例子是 ``VDR → CYP27B1``、``VEGFA → COL18A1``。
    若不核对，PPI 网络里会静默混入不属于交集靶点的节点、同时丢掉原本的靶点，
    审稿人一查基因列表就能发现对不上。

    返回列：``query``（输入基因名）、``preferredName``（STRING 解析结果）、
    ``stringId``、``exact``（是否与输入一致）。
    """
    genes = [g for g in dict.fromkeys(genes) if g]
    if not genes:
        return pd.DataFrame(columns=["query", "preferredName", "stringId", "exact"])
    txt = fetch(
        f"{API}/get_string_ids",
        source="STRING",
        method="POST",
        form={
            "identifiers": "\r".join(genes),
            "species": str(species),
            "limit": "1",
            "caller_identity": "lingshu",
        },
        note=f"STRING 名称映射核对 (n={len(genes)})",
    )
    lines = [ln for ln in txt.splitlines() if ln.strip()]
    if len(lines) < 2:
        return pd.DataFrame(columns=["query", "preferredName", "stringId", "exact"])
    header = lines[0].split("\t")
    rows = []
    for ln in lines[1:]:
        cells = ln.split("\t")
        rec = dict(zip(header, cells))
        try:
            idx = int(rec.get("queryIndex", ""))
        except ValueError:
            continue
        query = genes[idx] if 0 <= idx < len(genes) else ""
        rows.append(
            {
                "query": query,
                "preferredName": rec.get("preferredName", ""),
                "stringId": rec.get("stringId", ""),
                "exact": str(rec.get("preferredName", "")).upper() == query.upper(),
            }
        )
    return pd.DataFrame(rows, columns=["query", "preferredName", "stringId", "exact"])


def filter_to(edges: pd.DataFrame, allowed: Iterable[str]) -> tuple:
    """只保留两端都在 ``allowed`` 里的互作边。

    返回 ``(过滤后的边表, 被剔除的边数)``。用于消除 STRING 名称解析歧义带来的
    外来节点（如 VDR→CYP27B1），保证 PPI 网络节点与"共同靶点"严格一致。
    """
    if edges is None or edges.empty:
        return edges, 0
    names = {str(g).upper() for g in allowed}
    mask = edges["preferredName_A"].str.upper().isin(names) & edges["preferredName_B"].str.upper().isin(names)
    return edges[mask].reset_index(drop=True), int((~mask).sum())
