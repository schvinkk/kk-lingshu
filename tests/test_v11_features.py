"""v0.11：改进互信息（MIE）、核心药组、候选新方的单元与流程测试。"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

from lingshu.pipeline import run_rx
from lingshu.rx import mie as rxm


def _mixture_df() -> pd.DataFrame:
    """两组各 3 味药分别共现于 2 首方；另有 9 首两药小方覆盖所有跨组药对。"""
    g1 = ["甘草", "茯苓", "白术"]
    g2 = ["当归", "川芎", "白芍"]
    rows = []
    fid = 0

    def add(herbs):
        nonlocal fid
        fid += 1
        for h in herbs:
            rows.append({"formula_id": f"F{fid}", "formula_name": f"方{fid}", "herb": h})

    add(g1)
    add(g1)
    add(g2)
    add(g2)
    for a in g1:
        for b in g2:
            add([a, b])
    return pd.DataFrame(rows)


def test_entropy_and_mi_math():
    assert rxm.binary_entropy(0.5) == pytest.approx(1.0)
    assert rxm.binary_entropy(0.0) == 0.0 and rxm.binary_entropy(1.0) == 0.0
    # 10 首方中两药各出现 5 次且完全同现：H=1, H(X,Y)=1, MI=1, NMI=MIE=1
    v = rxm.pair_mutual_information(10, 5, 5, 5, penalty=2)
    assert v["mi"] == pytest.approx(1.0, abs=1e-3)
    assert v["nmi"] == pytest.approx(1.0, abs=1e-3)
    assert v["mie"] == pytest.approx(1.0, abs=1e-3)
    # 独立：各 50 次、共现 25 次 → 互信息≈0
    v2 = rxm.pair_mutual_information(100, 50, 50, 25, penalty=2)
    assert v2["mi"] == pytest.approx(0.0, abs=1e-3)
    assert v2["mie"] == pytest.approx(0.0, abs=1e-3)
    # 共现低于惩罚度时采用惩罚项（2·H_joint），不高于未惩罚 MIE
    v3 = rxm.pair_mutual_information(100, 20, 20, 1, penalty=2)
    v4 = rxm.pair_mutual_information(100, 20, 20, 1, penalty=1)
    assert 0.0 <= v3["mie"] <= v4["mie"] + 1e-9


def test_mie_core_groups_and_candidate_new_formulas():
    df = _mixture_df()
    assoc_pen1 = rxm.mie_associations(df, penalty=1)
    assoc_pen2 = rxm.mie_associations(df, penalty=2)
    assert len(assoc_pen1) > 0 and (assoc_pen1["mie"] >= 0).all() and (assoc_pen1["mie"] <= 1).all()
    # 惩罚度 2 下，跨组药对（仅共现 1 次）被剔除出剪枝图；两组三元药组被识别为核心药组
    cores = rxm.core_combinations(df, assoc_pen2, corr_degree=6, penalty=2, min_size=3, max_size=3)
    groups = {frozenset(s.split("、")) for s in cores["herbs"]}
    assert frozenset(["甘草", "茯苓", "白术"]) in groups
    assert frozenset(["当归", "川芎", "白芍"]) in groups
    assert (cores["support_formulas"] >= 2).all()
    # 候选新方：两组互不重叠且合并方所有药对 MIE>0；不得等于任何原有方剂
    nf = rxm.candidate_new_formulas(df, cores, assoc_pen1, min_size=4, max_size=8, top_n=5)
    assert len(nf) >= 1
    assert "新方1" == nf["new_formula_id"].iloc[0]
    existing = {frozenset(s) for _, s in df.groupby("formula_id")["herb"]}
    for h in nf["herbs"]:
        assert frozenset(h.split("、")) not in existing
    # 去重：不得出现两行相同药物集合
    assert nf["herbs"].nunique() == len(nf)


def test_rx_pipeline_with_mie_outputs(tmp_path: Path):
    df = _mixture_df()
    src = tmp_path / "formulas.csv"
    df.to_csv(src, index=False, encoding="utf-8-sig")
    out = tmp_path / "rx_out"
    res = run_rx(src, out, min_support=0.1, min_confidence=0.5, min_lift=1.0, top=20, min_count=1,
                 corr_degree=6, penalty_degree=1)
    c = res["counts"]
    assert c["n_mie_pairs"] > 0 and c["n_core_groups"] > 0
    for fn in ["herb_mie.csv", "core_combinations.csv", "new_formulas.csv"]:
        assert (out / "tables" / fn).exists()
    assert (out / "figures" / "09_mie_network.png").exists()
    methods = (out / "methods_zh.md").read_text("utf-8")
    assert "改进互信息" in methods and "不能直接作为临床处方" in methods
    # --no-mie 生效
    res2 = run_rx(src, tmp_path / "rx_nomie", min_support=0.1, min_confidence=0.5, min_lift=1.0, top=20,
                  min_count=1, mie=False)
    assert res2["counts"]["n_mie_pairs"] == 0

    # CLI 入口：全局 --json 输出计数
    from lingshu.cli import main

    out3 = tmp_path / "rx_cli"
    argv = sys.argv[:]
    try:
        sys.argv = ["lingshu", "--json", "rx", "run", "--input", str(src), "--out", str(out3),
                    "--top", "20", "--min-support", "0.1", "--min-confidence", "0.5",
                    "--min-count", "1", "--penalty-degree", "1"]
        rc = main()
        assert rc in (None, 0)
    finally:
        sys.argv = argv
    assert (out3 / "tables" / "core_combinations.csv").exists()

def test_core_combinations_min_support_freq():
    df = _mixture_df()
    assoc = rxm.mie_associations(df, penalty=2)
    # 两组核心组合各支持 2/15≈13.3%
    cores = rxm.core_combinations(df, assoc, corr_degree=6, penalty=2, min_size=3, max_size=3,
                                  min_support_freq=0.10)
    assert len(cores) >= 2
    empty = rxm.core_combinations(df, assoc, corr_degree=6, penalty=2, min_size=3, max_size=3,
                                  min_support_freq=0.50)
    assert empty.empty
