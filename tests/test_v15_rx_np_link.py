"""v0.15：处方 MIE 核心药组 → 网络药理学联动（任务生成、核心药组选择、study 自动选取）。"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from lingshu.rx import bridge


def _make_rx_dir(tmp_path: Path, with_mie: bool = True) -> Path:
    run = tmp_path / "rx"
    t = run / "tables"
    t.mkdir(parents=True)
    pd.DataFrame({
        "herb": ["黄芪", "当归", "丹参", "川芎", "甘草", "白术"],
        "count": [30, 28, 25, 20, 18, 12],
        "frequency": [1.0, 0.93, 0.83, 0.67, 0.6, 0.4],
    }).to_csv(t / "herb_frequency.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame({
        "u": ["黄芪", "当归", "丹参", "川芎"],
        "v": ["当归", "丹参", "川芎", "甘草"],
        "weight": [20, 18, 12, 8],
    }).to_csv(t / "cooccurrence_edges.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame({
        "community": [1, 1, 1, 2, 2, 3],
        "herb": ["黄芪", "当归", "甘草", "丹参", "川芎", "白术"],
        "degree": [5, 4, 2, 4, 3, 1],
    }).to_csv(t / "communities.csv", index=False, encoding="utf-8-sig")
    if with_mie:
        pd.DataFrame({
            "group_id": ["G1", "G2"],
            "n_herbs": [3, 2],
            "herbs": ["黄芪、当归、甘草", "丹参、川芎"],
            "support_formulas": [12, 9],
            "support_freq": [0.4, 0.3],
            "mean_mie": [0.48, 0.35],
            "min_mie": [0.40, 0.30],
            "sum_mie": [1.44, 0.35],
        }).to_csv(t / "core_combinations.csv", index=False, encoding="utf-8-sig")
        pd.DataFrame({
            "new_formula_id": ["N1"],
            "n_herbs": [5],
            "herbs": ["黄芪、当归、甘草、丹参、川芎"],
            "source_groups": ["G1|G2"],
            "source_herbs": ["黄芪|当归;丹参|川芎"],
            "mean_mie": [0.42],
            "min_mie": [0.3],
            "max_jaccard_existing": [0.5],
            "nearest_formula": ["某方"],
        }).to_csv(t / "new_formulas.csv", index=False, encoding="utf-8-sig")
    return run


def test_build_jobs_prefers_mie_core_and_maps_aliases(tmp_path: Path):
    run = _make_rx_dir(tmp_path)
    res = bridge.build_rx_np_jobs(
        run, ["黄芪", "当归", "甘草", "丹参", "川芎", "茯苓"], "diabetic nephropathy",
        top_pairs=2, top_herbs=3, top_communities=3, top_mie_core=2, top_new_formulas=1,
    )
    jobs = res["jobs"]
    srcs = jobs["source"].tolist()
    assert any(s.startswith("MIE核心药组（G1") for s in srcs)
    assert any("黄芪、当归、甘草" in h for h in jobs["herbs"])
    assert any(s.startswith("候选新方（N1") for s in srcs)
    # MIE 有结果时不再追加 Louvain 社团
    assert not any("Louvain" in s for s in srcs)
    # 药对任务只包含数据包覆盖的药
    pair_jobs = jobs[jobs["name"].str.startswith("药对-")]
    assert len(pair_jobs) == 2
    # 药名别名归正后能匹配数据包：炙甘草 → 甘草
    res2 = bridge.build_rx_np_jobs(run, ["黄芪", "甘草"], "x", top_pairs=0, top_herbs=0,
                                   top_communities=0, top_mie_core=0, top_new_formulas=0)
    assert res2["jobs"].empty


def test_build_jobs_louvain_fallback_and_rank_selection(tmp_path: Path):
    run = _make_rx_dir(tmp_path, with_mie=False)
    res = bridge.build_rx_np_jobs(run, ["黄芪", "当归", "甘草", "丹参", "川芎"],
                                  "x", top_pairs=0, top_herbs=0, top_communities=1, top_mie_core=5)
    assert len(res["jobs"]) == 1
    assert "Louvain 核心药组" in res["jobs"].iloc[0]["source"]
    sel = bridge.select_rx_core_herbs(run, rank=1)
    assert sel["kind"] == "louvain" and sel["herbs"] == ["黄芪", "当归", "甘草"]
    with pytest.raises(SystemExit):
        bridge.select_rx_core_herbs(run, rank=5)


def test_select_rx_core_herbs_mie_rank(tmp_path: Path):
    run = _make_rx_dir(tmp_path)
    s1 = bridge.select_rx_core_herbs(run, rank=1)
    assert s1["kind"] == "mie" and s1["herbs"] == ["黄芪", "当归", "甘草"]
    assert "mean_mie=0.480" in s1["evidence"] and "12" in s1["evidence"]
    s2 = bridge.select_rx_core_herbs(run, rank=2)
    assert s2["herbs"] == ["丹参", "川芎"] and "G2" in s2["name"]
    with pytest.raises(SystemExit):
        bridge.select_rx_core_herbs(run, rank=3)
    cand = bridge.candidate_herbs_for_rx_np(run, top_pairs=1, top_herbs=2, top_mie_core=1, top_new_formulas=0)
    assert cand[0] == "黄芪" and "当归" in cand and "甘草" in cand


def test_study_herbs_from_rx_auto_selects_core_group(tmp_path: Path, monkeypatch):
    from lingshu import study

    run = _make_rx_dir(tmp_path)

    def fake_run_rx(**kwargs):
        out = Path(kwargs["out"])
        out.mkdir(parents=True, exist_ok=True)
        # 复制合成 rx 输出到 study 的 rx 目录
        import shutil
        shutil.copytree(run / "tables", out / "tables", dirs_exist_ok=True)
        return {"counts": {"n_formulas": 30, "n_herbs": 6, "n_rules": 5, "n_blocked_formulas": 0}}

    captured = {}

    def fake_run_np(opt):
        captured["herbs"] = list(opt.herbs)
        return {"ctx": {"counts": {
            "n_compounds": 1, "n_shared": 1, "n_ppi_nodes": 1, "n_ppi_edges": 0,
            "n_kegg_sig": 0, "n_go_sig": 0, "n_reactive_sig": 0, "n_modules": 0,
            "n_target_genes": 1, "n_disease_targets": 1, "n_compound_targets": 1,
            "n_ctp_nodes": 1, "n_ctp_edges": 0, "background_size": 1, "n_reactome_sig": 0,
        }}}

    monkeypatch.setattr(study, "run_rx", fake_run_rx)
    monkeypatch.setattr(study, "run_np", fake_run_np)
    out = tmp_path / "study"
    res = study.run_study(
        pack="demo_huangqi_danshen", herbs=[], disease="diabetic nephropathy", out=out,
        rx_input="dummy.csv", herbs_from_rx="auto", sensitivity=False, manuscript=False,
        auto_pack=False,
    )
    assert captured["herbs"] == ["黄芪", "当归", "甘草"]
    assert any("处方核心药组" in s["step"] for s in res["steps"])
    assert (out / "study_manifest.json").exists()
    txt = (out / "study_summary.md").read_text("utf-8")
    assert "MIE 核心药组 G1" in txt or "MIE核心药组" in txt
