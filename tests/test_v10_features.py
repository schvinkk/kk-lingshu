"""v0.10 功能测试：STRING 单次 POST 修复、网络邻近度、PCCMM 属性组合、一键全流程 study。"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from lingshu.cli import main as cli_main
from lingshu.np.proximity import compute_proximity, run_proximity
from lingshu.rx import core as rxc
from lingshu.sources import genesets, string
from lingshu.study import run_study


# --------------------------------------------------------------------------- #
# 1) STRING：单次 POST（不漏跨批边）+ 置信度归一修复
# --------------------------------------------------------------------------- #
def test_string_single_post_and_score_norm(monkeypatch):
    calls = []

    def fake_fetch(url, **kw):
        calls.append((url, kw))
        return (
            "stringId_A\tstringId_B\tpreferredName_A\tpreferredName_B\tncbiTaxonId\tscore\n"
            "9606.X\t9606.Y\tTP53\tAKT1\t9606\t0.85\n"
            "9606.X\t9606.Z\tTP53\tTNF\t9606\t0.65\n"
        )

    monkeypatch.setattr(string, "fetch", fake_fetch)
    genes = [f"G{i}" for i in range(150)] + ["TP53", "AKT1", "TNF"]
    df = string.network(genes, score=400)
    assert len(calls) == 1, "应一次性 POST 提交全部基因，而不是切成 90 个一批"
    assert calls[0][1]["method"] == "POST"
    assert calls[0][1]["form"]["identifiers"].split("\r") == genes
    assert calls[0][1]["form"]["required_score"] == "400"
    # STRING /network 返回的 score 已是 0–1，不能再除以 1000
    assert df.set_index("preferredName_B").loc["AKT1", "score_norm"] == pytest.approx(0.85)


# --------------------------------------------------------------------------- #
# 2) 网络邻近度：合成网络计算 + CLI 落盘
# --------------------------------------------------------------------------- #
def _clique_edges(prefix, members):
    return [(a, b) for i, a in enumerate(members) for b in members[i + 1:]]


def _proximity_fixture(tmp_path: Path):
    a = [f"A{i}" for i in range(6)]
    b = [f"B{i}" for i in range(6)]
    x = [f"X{i}" for i in range(120)]
    edges = _clique_edges("A", a) + _clique_edges("B", b) + [(a[0], b[0])]
    # 背景长链
    chain = [a[0]] + x   # 背景长链接在 A 团簇外侧（A0 是链首，X119 是链尾）
    edges += [(chain[i], chain[i + 1]) for i in range(len(chain) - 1)]
    edf = pd.DataFrame(edges, columns=["preferredName_A", "preferredName_B"])
    return a, b, edf


def test_proximity_synthetic_close_and_cli(tmp_path):
    a, b, edf = _proximity_fixture(tmp_path)
    res = compute_proximity(a[:3], b[:3], edf, permutations=200, seed=1)
    s = res["summary"]
    assert s["d_ab"] == pytest.approx(5 / 3, rel=1e-3)   # 两个团簇仅隔一条边（A1/A2 需经 A0）
    assert s["z_d_ab"] < -1.645 and s["p_d_ab"] <= 0.05
    assert "显著邻近" in s["interpretation"]
    assert s["design_limited"] is False
    assert s["overlap_hypergeom_p"] == 1.0 and s["overlap_fold_enrichment"] == 0.0
    assert len(res["null"]) == 200

    # 远离组合：A 团簇 vs 长链末端
    res_far = compute_proximity(a[:3], ["X118", "X119"], edf, permutations=200, seed=1)
    assert res_far["summary"]["z_d_ab"] > 1.0
    assert res_far["summary"]["d_ab"] > s["d_ab"]

    # CLI（走 --ppi-edges，不联网）
    hf = tmp_path / "herb_targets.txt"
    df = tmp_path / "disease_genes.txt"
    ef = tmp_path / "ppi.csv"
    hf.write_text("\n".join(a[:3]), "utf-8")
    df.write_text("\n".join(b[:3]), "utf-8")
    edf.to_csv(ef, index=False)
    out = tmp_path / "prox"
    code = cli_main(["np", "proximity", "--herb-targets", str(hf), "--disease-genes", str(df),
                     "--ppi-edges", str(ef), "--permutations", "100", "--out", str(out), "--json"])
    assert code == 0
    for name in ("proximity.csv", "proximity_null.csv", "network_proximity.md", "proximity_manifest.json"):
        assert (out / name).exists(), name
    row = pd.read_csv(out / "proximity.csv").iloc[0]
    assert row["n_herb_targets"] == 3 and row["n_disease_targets"] == 3
    assert "显著邻近" in row["interpretation"]


# --------------------------------------------------------------------------- #
# 3) 处方性味归经组合（PCCMM）
# --------------------------------------------------------------------------- #
def test_rx_attribute_combos_and_pipeline(tmp_path):
    assert rxc.split_property_tokens("甘、微苦、微温") == (["微温"], ["甘", "微苦"])
    assert rxc.split_property_tokens("苦、微寒") == (["微寒"], ["苦"])
    df = rxc.load_formulas(rxc.default_properties_path().parent / "formulas_insomnia.csv")
    props = rxc.load_herb_properties()
    combos = rxc.attribute_combos(df, props, top=15)
    assert not combos.empty
    assert set(combos.columns) == {"dimension", "combo", "n_herbs", "n_formulas",
                                   "formula_freq", "herb_freq", "herbs"}
    assert set(combos["dimension"]) == {"性-味", "性-味-归经"}
    assert (combos["n_formulas"] <= df["formula_id"].nunique()).all()
    assert (combos["formula_freq"] <= 1).all()
    assert len(combos[combos["dimension"] == "性-味"]) <= 15
    assert len(combos[combos["dimension"] == "性-味-归经"]) <= 15
    # 同一方剂跨药不重复计数
    top = combos.sort_values("n_formulas", ascending=False).iloc[0]
    assert top["n_formulas"] <= df["formula_id"].nunique()

    out = tmp_path / "rx"
    code = cli_main(["--json", "rx", "run", "--input", str(rxc.default_properties_path().parent / "formulas_insomnia.csv"),
                     "--out", str(out)])
    assert code == 0
    assert (out / "tables" / "herb_attr_combos.csv").exists()
    assert (out / "figures" / "08_attr_combos.png").exists()
    assert (out / "figures" / "08_attr_combos.pdf").exists()
    assert "PCCMM" in (out / "methods_zh.md").read_text("utf-8")


# --------------------------------------------------------------------------- #
# 4) 一键全流程 study（离线打桩 STRING 与富集）
# --------------------------------------------------------------------------- #
def test_study_oneclick(monkeypatch, tmp_path):
    demo = Path(__file__).resolve().parents[1] / "lingshu" / "data"
    pack_dir = demo / "demo_huangqi_danshen"
    ct = pd.read_csv(pack_dir / "compound_targets.csv")
    genes = sorted(ct["gene"].astype(str).str.upper().unique())[:25] + ["ZZZ1", "ZZZ2"]

    # 打桩 STRING：在共同靶点间造一条链，保证 PPI 非空且离线可跑
    def fake_network(gs, score=400, species=9606, chunk=2000):
        gs = [str(g).upper() for g in gs]
        edges = [(gs[i], gs[i + 1]) for i in range(len(gs) - 1)]
        return pd.DataFrame(edges, columns=["preferredName_A", "preferredName_B"]).assign(
            score=0.8, score_norm=0.8)

    monkeypatch.setattr(string, "network", fake_network)
    # 打桩富集：返回空表（流程对空富集有兜底），避免联网下载基因集
    monkeypatch.setattr(genesets, "enrich", lambda genes, key, **kw: genesets._empty_frame(key))

    dg = tmp_path / "disease_genes.txt"
    dg.write_text("\n".join(genes), "utf-8")
    out = tmp_path / "study"
    res = run_study(
        pack="demo_huangqi_danshen", herbs=["黄芪", "丹参"], disease="diabetic nephropathy",
        out=out, rx_input=demo / "formulas_insomnia.csv", disease_genes=[str(dg)],
        sensitivity=False, proximity=True, proximity_permutations=50, dock=False, manuscript=True,
    )
    status = {s["step"]: s["status"] for s in res["steps"]}
    assert status["处方分析"] == "完成"
    assert status["网络药理学"] == "完成"
    assert status["网络邻近度"] == "完成"
    assert status["论文素材包"] == "完成"
    assert res["np"]["n_shared"] > 0
    for rel in ("study_summary.md", "study_manifest.json", "np/report.html", "np/合规自检.md",
                "np/tables/ppi_edges.csv", "rx/report.html", "rx/tables/herb_attr_combos.csv",
                "proximity/proximity.csv", "proximity/network_proximity.md",
                "manuscript/论文素材包.md", "manuscript/references.bib"):
        assert (out / rel).exists(), rel
    summary_md = (out / "study_summary.md").read_text("utf-8")
    assert "步骤与状态" in summary_md and "网络邻近度" in summary_md
    man = json.loads((out / "study_manifest.json").read_text("utf-8"))
    assert man["params"]["herbs"] == ["黄芪", "丹参"] and len(man["steps"]) >= 3


# --------------------------------------------------------------------------- #
# 5) 网络邻近度：疾病靶点占网络节点 > 50% 时标记“方法学受限”，不误报显著分离
# --------------------------------------------------------------------------- #
def test_proximity_design_limited_flag():
    nodes = [f"N{i}" for i in range(30)]
    edf = pd.DataFrame([(nodes[i], nodes[i + 1]) for i in range(29)],
                       columns=["preferredName_A", "preferredName_B"])
    S = ["N0", "N1", "N2"]
    T = [f"N{i}" for i in range(10, 30)]  # 20/30 = 66.7% > 50%
    res = compute_proximity(S, T, edf, permutations=50, seed=1)
    s = res["summary"]
    assert s["design_limited"] is True
    assert s["disease_coverage"] > 0.5
    assert "方法学受限" in s["interpretation"]
    assert "显著分离" not in s["interpretation"]
    # 重合靶点超几何检验仍给出合法 p 值（这里无重合 → p=1）
    assert s["overlap_hypergeom_p"] == 1.0
