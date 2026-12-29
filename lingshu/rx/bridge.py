"""处方分析 → 网络药理学 联动：把处方里挖掘出的核心药对/核心药组转成网络药理学任务。

数据挖掘得到"高频药对 / 核心药组 / 高频药"之后，下一步常见做法是拿它们去做
网络药理学验证。本模块读取 ``rx run`` 的输出目录，按数据包中实际可用的药材，
生成 ``np batch`` 可执行的任务表 ``jobs.csv``（列：name, herbs, disease）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Sequence

import pandas as pd


def build_rx_np_jobs(
    rx_run: str | Path,
    pack_herbs: Sequence[str],
    disease: str,
    top_pairs: int = 5,
    top_herbs: int = 5,
    top_communities: int = 3,
    min_community_size: int = 2,
) -> Dict:
    """从处方分析结果生成网络药理学任务列表。

    选择规则（均只保留数据包里确实有成分数据的药材）：
    1. 核心药对：共现边按共现次数降序，取前 ``top_pairs`` 对（两味药都能在包中找到）；
    2. 核心药组：Louvain 社团（community > 0）按平均 degree 降序，取前 ``top_communities`` 组，
       组内与数据包交集 ≥ ``min_community_size`` 味时整体作为一个任务；
    3. 高频药组合：频次前 ``top_herbs`` 味中能在包中找到的药（≥2 味）整体作为一个任务。

    返回：{"jobs": DataFrame(name, herbs, disease, source), "notes": [str], "matched_herbs": [...],
           "unmatched_herbs": [...]}
    """
    run = Path(rx_run)
    tables = run / "tables"
    if not (tables / "herb_frequency.csv").exists():
        raise SystemExit(f"{run} 下没有 tables/herb_frequency.csv，请先运行 `lingshu rx run`")

    pack_set = {str(h).strip() for h in pack_herbs if str(h).strip()}
    freq = pd.read_csv(tables / "herb_frequency.csv")
    rx_herbs = [str(h).strip() for h in freq["herb"].tolist()]
    matched = [h for h in rx_herbs if h in pack_set]
    unmatched = [h for h in rx_herbs if h not in pack_set]

    jobs: List[Dict] = []
    seen_names = set()

    def add(name: str, herbs: List[str], source: str) -> None:
        herbs = [h for h in dict.fromkeys(herbs) if h]
        if len(herbs) < 1:
            return
        base = name
        k = 2
        while name in seen_names:
            name = f"{base}-{k}"
            k += 1
        seen_names.add(name)
        jobs.append({"name": name, "herbs": "、".join(herbs), "disease": disease, "source": source})

    # 1) 核心药对
    edges_path = tables / "cooccurrence_edges.csv"
    if top_pairs > 0 and edges_path.exists():
        edges = pd.read_csv(edges_path)
        ucol = "u" if "u" in edges.columns else edges.columns[0]
        vcol = "v" if "v" in edges.columns else edges.columns[1]
        wcol = "weight" if "weight" in edges.columns else (edges.columns[2] if len(edges.columns) > 2 else None)
        if wcol:
            edges = edges.sort_values(wcol, ascending=False)
        n_added = 0
        for _, e in edges.iterrows():
            a, b = str(e[ucol]).strip(), str(e[vcol]).strip()
            if a in pack_set and b in pack_set and a != b:
                add(f"药对-{a}-{b}", [a, b], "核心药对（共现）")
                n_added += 1
                if n_added >= top_pairs:
                    break

    # 2) 核心药组（Louvain 社团）
    comm_path = tables / "communities.csv"
    if top_communities > 0 and comm_path.exists():
        comm = pd.read_csv(comm_path)
        if {"community", "herb"}.issubset(comm.columns):
            comm = comm[comm["community"] > 0]
            if "degree" not in comm.columns:
                comm["degree"] = 0
            grp = (comm.groupby("community")
                   .agg(herbs=("herb", list), n=("herb", "count"), deg=("degree", "mean"))
                   .sort_values(["n", "deg"], ascending=False))
            n_added = 0
            for cid, row in grp.iterrows():
                hs = [str(h).strip() for h in row["herbs"] if str(h).strip() in pack_set]
                if len(hs) >= min_community_size:
                    add(f"核心药组-{int(cid)}", hs, "Louvain 核心药组")
                    n_added += 1
                    if n_added >= top_communities:
                        break

    # 3) 高频药 TopN（可匹配部分）
    if top_herbs > 0:
        hs = matched[:top_herbs]
        if len(hs) >= 2:
            add(f"高频药Top{len(hs)}", hs, "高频药物")

    # 去重（同一组药只保留第一次出现）
    uniq: List[Dict] = []
    seen_sets = set()
    for j in jobs:
        key = frozenset(j["herbs"].split("、"))
        if key in seen_sets:
            continue
        seen_sets.add(key)
        uniq.append(j)

    notes = []
    if not uniq:
        notes.append(
            "没有可用的任务：处方里的药与数据包里的药材没有足够交集。"
            f"处方共 {len(rx_herbs)} 味，数据包有 {len(pack_set)} 味（{'、'.join(sorted(pack_set)[:10])}…）；"
            "请先用 `lingshu data import` 为这些药建数据包，或换一个包含它们的包。"
        )
    elif unmatched:
        notes.append(f"数据包未覆盖的处方药（已跳过）：{'、'.join(unmatched[:30])}")
    return {
        "jobs": pd.DataFrame(uniq, columns=["name", "herbs", "disease", "source"]),
        "notes": notes,
        "matched_herbs": matched,
        "unmatched_herbs": unmatched,
        "n_rx_herbs": len(rx_herbs),
        "n_pack_herbs": len(pack_set),
    }