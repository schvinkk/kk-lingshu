"""处方分析 → 网络药理学 联动：把处方里挖掘出的核心药对/核心药组转成网络药理学任务。

数据挖掘得到"高频药对 / 核心药组 / 高频药"之后，下一步常见做法是拿它们去做
网络药理学验证。本模块读取 ``rx run`` 的输出目录，按数据包中实际可用的药材，
生成 ``np batch`` 可执行的任务表 ``jobs.csv``（列：name, herbs, disease）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Sequence

import pandas as pd


def _split_herbs(value) -> List[str]:
    """把 "黄芪、当归" / "黄芪,当归" 等文本拆成药名列表（去重保序）。"""
    import re

    txt = str(value or "")
    parts = [x.strip() for x in re.split(r"[、,，;；/+|]+", txt) if x.strip()]
    return list(dict.fromkeys(parts))


def normalize_herb_set(herbs: Sequence[str]) -> List[str]:
    """对药名做别名归正（仅用于匹配，不改变输出时保留原药名）。"""
    try:
        from .normalize import load_alias_table, normalize_herb

        alias_map, known = load_alias_table()
    except Exception:
        return [str(h).strip() for h in herbs if str(h).strip()]
    out = []
    for h in herbs:
        h = str(h).strip()
        if not h:
            continue
        try:
            norm = normalize_herb(h, alias_map, known)
            if norm.get("check_needs_review") or norm.get("needs_review"):
                out.append(h)
            else:
                out.append(str(norm.get("canonical_herb") or h))
        except Exception:
            out.append(h)
    return list(dict.fromkeys(out))


def build_rx_np_jobs(
    rx_run: str | Path,
    pack_herbs: Sequence[str],
    disease: str,
    top_pairs: int = 5,
    top_herbs: int = 5,
    top_communities: int = 3,
    min_community_size: int = 2,
    top_mie_core: int = 5,
    top_new_formulas: int = 0,
) -> Dict:
    """从处方分析结果生成网络药理学任务列表。

    选择规则（均只保留数据包里确实有成分数据的药材）：
    1. 核心药对：共现边按共现次数降序，取前 ``top_pairs`` 对（两味药都能在包中找到）；
    2. MIE 核心药组（优先）：``core_combinations.csv`` 按平均改进互信息（mean_mie）降序取前 ``top_mie_core`` 组；
    3. 候选新方（可选）：``new_formulas.csv`` 取前 ``top_new_formulas`` 首（数据挖掘假设，需验证）；
    4. Louvain 核心药组（回退）：仅当 MIE 核心药组一个都没生成时，按平均 degree 取前 ``top_communities`` 组；
    5. 高频药组合：频次前 ``top_herbs`` 味中能在包中找到的药（≥2 味）整体作为一个任务。

    返回：{"jobs": DataFrame(name, herbs, disease, source), "notes": [str], "matched_herbs": [...],
           "unmatched_herbs": [...]}
    """
    run = Path(rx_run)
    tables = run / "tables"
    if not (tables / "herb_frequency.csv").exists():
        raise SystemExit(f"{run} 下没有 tables/herb_frequency.csv，请先运行 `lingshu rx run`")

    pack_set = {str(h).strip() for h in pack_herbs if str(h).strip()}
    pack_norm = {n: h for h, n in zip(pack_herbs, normalize_herb_set(pack_herbs)) if str(h).strip()}
    freq = pd.read_csv(tables / "herb_frequency.csv")
    rx_herbs = [str(h).strip() for h in freq["herb"].tolist()]
    matched = [h for h in rx_herbs if h in pack_set]
    unmatched = [h for h in rx_herbs if h not in pack_set]

    def to_pack(herbs: Sequence[str]) -> List[str]:
        """把一组药名映射为数据包里的药名（直接匹配优先，其次别名归正匹配）。"""
        out = []
        for h in herbs:
            h = str(h).strip()
            if not h:
                continue
            if h in pack_set:
                out.append(h)
            else:
                nh = normalize_herb_set([h])[0] if h else h
                if nh in pack_norm:
                    out.append(pack_norm[nh])
        return list(dict.fromkeys(out))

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

    # 2) MIE 核心药组（优先，来自复杂系统熵聚类的改进互信息核心药组）
    n_mie_added = 0
    core_path = tables / "core_combinations.csv"
    if top_mie_core > 0 and core_path.exists():
        core = pd.read_csv(core_path)
        if {"herbs"}.issubset(core.columns) and not core.empty:
            if "mean_mie" in core.columns:
                core = core.sort_values(["mean_mie", "support_formulas"], ascending=False)
            for _, row in core.iterrows():
                full = _split_herbs(row["herbs"])
                hs = to_pack(full)
                if len(hs) < 2:
                    continue
                gid = str(row.get("group_id", f"G{n_mie_added + 1}"))
                mm = f"mean_mie={float(row['mean_mie']):.3f}" if "mean_mie" in row and pd.notna(row["mean_mie"]) else ""
                sup = (f"，支持方剂={int(row['support_formulas'])}"
                       if "support_formulas" in row and pd.notna(row["support_formulas"]) else "")
                cov = f"，数据包仅覆盖 {len(hs)}/{len(full)} 味" if len(hs) < len(full) else ""
                add(f"MIE核心药组-{gid}", hs, f"MIE核心药组（{gid}{('，' + mm) if mm else ''}{sup}{cov}）")
                n_mie_added += 1
                if n_mie_added >= top_mie_core:
                    break

    # 3) 候选新方（可选；数据挖掘假设，不构成临床推荐）
    n_new_added = 0
    new_path = tables / "new_formulas.csv"
    if top_new_formulas > 0 and new_path.exists():
        nf = pd.read_csv(new_path)
        if {"herbs"}.issubset(nf.columns) and not nf.empty:
            if "mean_mie" in nf.columns:
                nf = nf.sort_values("mean_mie", ascending=False)
            for _, row in nf.iterrows():
                full = _split_herbs(row["herbs"])
                hs = to_pack(full)
                if len(hs) < 2:
                    continue
                nid = str(row.get("new_formula_id", f"N{n_new_added + 1}"))
                cov = f"，数据包仅覆盖 {len(hs)}/{len(full)} 味" if len(hs) < len(full) else ""
                add(f"候选新方-{nid}", hs,
                    f"候选新方（{nid}，数据挖掘假设，需验证{cov}）")
                n_new_added += 1
                if n_new_added >= top_new_formulas:
                    break

    # 4) 核心药组（Louvain 社团；仅在 MIE 核心药组一个都没生成时回退）
    comm_path = tables / "communities.csv"
    if n_mie_added == 0 and top_communities > 0 and comm_path.exists():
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
                hs = to_pack([str(h).strip() for h in row["herbs"]])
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

def select_rx_core_herbs(rx_run: str | Path, rank: int = 1) -> Dict:
    """从处方分析结果中选取第 rank 组核心药组（1 起）。

    优先 MIE 核心药组（``core_combinations.csv``，按 mean_mie 排序）；
    若无，则回退到 Louvain 核心药组（``communities.csv``，按规模与平均 degree 排序）。
    返回 {"herbs": [...], "name": str, "source": str, "evidence": str, "path": str, "kind": "mie"|"louvain"}；
    找不到时抛出 SystemExit 并说明补做命令。
    """
    run = Path(rx_run)
    tables = run / "tables"
    rank = max(1, int(rank))
    core_path = tables / "core_combinations.csv"
    if core_path.exists():
        core = pd.read_csv(core_path)
        if "herbs" in core.columns and not core.empty:
            if "mean_mie" in core.columns:
                core = core.sort_values(["mean_mie", "support_formulas"], ascending=False).reset_index(drop=True)
            if len(core) >= rank:
                row = core.iloc[rank - 1]
                herbs = _split_herbs(row["herbs"])
                gid = str(row.get("group_id", f"G{rank}"))
                ev = []
                if "mean_mie" in row and pd.notna(row["mean_mie"]):
                    ev.append(f"mean_mie={float(row['mean_mie']):.3f}")
                if "support_formulas" in row and pd.notna(row["support_formulas"]):
                    ev.append(f"支持方剂 {int(row['support_formulas'])} 首")
                return {
                    "herbs": herbs, "name": f"MIE 核心药组 {gid}", "kind": "mie",
                    "source": "复杂系统熵聚类（改进互信息 MIE）",
                    "evidence": "，".join(ev) or "core_combinations.csv",
                    "path": str(core_path),
                }
            raise SystemExit(
                f"{core_path} 只有 {len(core)} 组核心药组，无法选取第 {rank} 组；"
                "可在 rx run 时增大 --top-groups 或去掉 --no-mie 后重跑"
            )
    comm_path = tables / "communities.csv"
    if comm_path.exists():
        comm = pd.read_csv(comm_path)
        if {"community", "herb"}.issubset(comm.columns):
            comm = comm[comm["community"] > 0]
            if not comm.empty:
                if "degree" not in comm.columns:
                    comm["degree"] = 0
                grp = (comm.groupby("community")
                       .agg(herbs=("herb", list), n=("herb", "count"), deg=("degree", "mean"))
                       .sort_values(["n", "deg"], ascending=False).reset_index())
                if len(grp) >= rank:
                    row = grp.iloc[rank - 1]
                    return {
                        "herbs": [str(h).strip() for h in row["herbs"] if str(h).strip()],
                        "name": f"Louvain 核心药组 {int(row['community'])}", "kind": "louvain",
                        "source": "高频药物共现网络 Louvain 社团（MIE 核心药组不可用，已回退）",
                        "evidence": f"{int(row['n'])} 味药，平均 degree={float(row['deg']):.2f}",
                        "path": str(comm_path),
                    }
                raise SystemExit(
                    f"{comm_path} 只有 {len(grp)} 个 Louvain 社团，无法选取第 {rank} 组"
                )
    raise SystemExit(
        "处方分析结果中没有可用的核心药组（core_combinations.csv / communities.csv）。"
        "请先运行 `lingshu rx run`（MIE 需要至少 3 味药构成的紧密药组且支持方剂数不少于惩罚度），"
        "或直接显式传入 --herbs。"
    )


def candidate_herbs_for_rx_np(
    rx_run: str | Path, top_pairs: int = 5, top_herbs: int = 5, top_communities: int = 3,
    top_mie_core: int = 5, top_new_formulas: int = 0,
) -> List[str]:
    """收集联动任务可能用到的处方药味（按频次优先，去重保序），用于自动建包范围控制。"""
    tables = Path(rx_run) / "tables"
    out: List[str] = []

    def add(hs):
        for h in hs:
            h = str(h).strip()
            if h and h not in out:
                out.append(h)

    if (tables / "herb_frequency.csv").exists():
        freq = pd.read_csv(tables / "herb_frequency.csv")
        add(freq["herb"].astype(str).tolist()[:max(top_herbs, 1)])
    if top_mie_core > 0 and (tables / "core_combinations.csv").exists():
        core = pd.read_csv(tables / "core_combinations.csv")
        if "herbs" in core.columns:
            if "mean_mie" in core.columns:
                core = core.sort_values("mean_mie", ascending=False)
            for v in core["herbs"].head(top_mie_core):
                add(_split_herbs(v))
    if top_new_formulas > 0 and (tables / "new_formulas.csv").exists():
        nf = pd.read_csv(tables / "new_formulas.csv")
        if "herbs" in nf.columns:
            for v in nf["herbs"].head(top_new_formulas):
                add(_split_herbs(v))
    if top_pairs > 0 and (tables / "cooccurrence_edges.csv").exists():
        edges = pd.read_csv(tables / "cooccurrence_edges.csv")
        if len(edges.columns) >= 2:
            for _, e in edges.head(top_pairs).iterrows():
                add([str(e.iloc[0]), str(e.iloc[1])])
    if top_communities > 0 and (tables / "communities.csv").exists():
        comm = pd.read_csv(tables / "communities.csv")
        if {"community", "herb"}.issubset(comm.columns):
            comm = comm[comm["community"] > 0]
            for _, sub in list(comm.groupby("community"))[:top_communities]:
                add(sub["herb"].astype(str).tolist())
    return out
