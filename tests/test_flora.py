"""flora 模块验收测试（对应策划书 F1–F17 矩阵的本地化实现）。

原则：**用已知答案验证统计量**，而不是只验证"跑通不报错"。
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from lingshu.flora import analyses as FA
from lingshu.flora import contract as C
from lingshu.flora import report as FR
from lingshu.flora import species as SP
from lingshu.flora import stats as S
from lingshu.flora.types import TYPES


# ------------------------------------------------------------------ 夹具
def base_df(n=12, species="Panax notoginseng", **cols) -> pd.DataFrame:
    df = pd.DataFrame({
        "sample_id": [f"S{i:03d}" for i in range(n)],
        "project_id": ["P"] * n,
        "species_name": [species] * n,
        "sample_part": ["根"] * n,
        "locality": ["云南文山"] * n,
        "latitude": [23.3 + i * 0.05 for i in range(n)],
        "longitude": [104.2 + i * 0.05 for i in range(n)],
        "altitude": [1500 + i * 10 for i in range(n)],
        "env_source": ["WorldClim 2.1"] * n,
        "env_version": ["2.1"] * n,
        "env_resolution": ["30 arc-sec"] * n,
        "identification_method": ["形态+条形码"] * n,
        "group": ["对照"] * (n // 2) + ["处理"] * (n - n // 2),
        "treatment": ["CK"] * (n // 2) + ["T1"] * (n - n // 2),
        "genotype_group": ["G1"] * (n // 3) + ["G2"] * (n // 3) + ["G3"] * (n - 2 * (n // 3)),
        "local_name": ["三七"] * n,
        "method": ["HPLC"] * n,
        "synthetic": [1] * n,
    })
    for k, v in cols.items():
        df[k] = v
    return df


# ------------------------------------------------------------------ F1 物种归一
def test_f1_species_normalization():
    assert SP.normalize_species("三七")[0] == "Panax notoginseng"
    assert SP.normalize_species("田七")[0] == "Panax notoginseng"
    assert SP.normalize_species("田七")[2] == "medium"          # 别名 → 中等置信，需确认
    assert SP.normalize_species("Panax notoginseng (Burkill) F.H.Chen")[0] == "Panax notoginseng"
    latin, basis, conf = SP.normalize_species("云南二年生三七")
    assert latin == "Panax notoginseng" and conf == "low"
    assert SP.normalize_species("不存在的草") == ("", "参考表未收录", "none")
    # 拉丁名未在库中：保留用户输入，但标 medium 提醒核对
    assert SP.normalize_species("Foo barri")[2] == "medium"


# ------------------------------------------------------------------ F2 门禁
def test_f2_contract_blocks():
    df = base_df(6)
    df = df.drop(columns=["latitude", "longitude"])
    r = C.validate(df, "ecology", allow_synthetic=True)
    assert not r.ok
    assert any(i.code == "SPATIAL_UNVERIFIED" for i in r.blocks)

    r2 = C.validate(base_df(6), "ecology", allow_synthetic=False)
    assert not r2.ok and any(i.code == "SYNTHETIC_ISOLATION_VIOLATION" for i in r2.blocks)

    df3 = base_df(6).drop(columns=["env_source"])
    r3 = C.validate(df3, "ecology", allow_synthetic=True)
    assert not r3.ok and any(i.code == "ENV_LAYER_PROVENANCE_REQUIRED" for i in r3.blocks)


def test_f2b_species_unresolved_blocks():
    df = base_df(4)
    df["species_name"] = ""
    df["species_name_raw"] = "某种不知名的草"
    r = C.validate(df, "physiology", allow_synthetic=True)
    assert not r.ok and any(i.code == "SPECIES_NAME_UNRESOLVED" for i in r.blocks)


def test_f2c_duplicate_sample_id():
    df = base_df(4)
    df.loc[1, "sample_id"] = df.loc[0, "sample_id"]
    r = C.validate(df, "general", allow_synthetic=True)
    assert not r.ok and any(i.code == "SAMPLE_ID_MISSING" for i in r.blocks)


# ------------------------------------------------------------------ F3 统计内核：已知答案
def test_f3_bh_known_values():
    p = [0.01, 0.02, 0.03, 0.04, 0.05]
    q = S.bh(p)
    # BH: q_i = min over k>=i of p_(k)*n/k ；此处单调，手算 q=[0.05,0.05,0.05,0.05,0.05]
    assert all(abs(a - 0.05) < 1e-9 for a in q)
    q2 = S.bh([0.001, 0.2, 0.9])
    assert q2[0] <= 0.003 + 1e-9 and q2[2] <= 0.9 + 1e-9


def test_f3_welch_t_direction():
    a = np.array([10.0, 11, 12, 10.5, 11.5])
    b = np.array([15.0, 16, 15.5, 14.8, 15.2])
    df = pd.DataFrame({"group": ["A"] * 5 + ["B"] * 5, "值": list(a) + list(b)})
    out = S.group_effect(df, "group", ["值"])
    t = out["tests"][0]
    assert t["method"] in ("welch_t", "mann_whitney_u")
    assert abs(t["statistic"]) > 2 or t["p_value"] < 0.05
    assert t["effect_size"]["value"] < 0            # B 高于 A → d 为负
    assert "q_value" in t


def test_f3_correlation_monotone():
    x = np.arange(10, dtype=float)
    df = pd.DataFrame({"x": x, "y": x ** 2})
    rows = S.correlation_table(df, ["x", "y"], min_pairs=5)
    assert rows and abs(rows[0]["spearman_rho"] - 1.0) < 1e-9


def test_f3_alpha_diversity_log():
    counts = pd.DataFrame([[10, 10, 10, 10]], index=["S1"], columns=list("ABCD"))
    out = S.alpha_diversity(counts)[0]
    assert abs(out["shannon"] - math.log(4)) < 1e-9
    assert abs(out["simpson"] - 0.75) < 1e-9
    assert out["observed"] == 4


def test_f3_pcoa_permanova_separation():
    counts = pd.DataFrame({
        "t1": [100, 95, 98, 2, 3, 1],
        "t2": [50, 52, 48, 2, 1, 3],
        "t3": [1, 2, 1, 90, 95, 88],
    }, index=[f"S{i}" for i in range(6)])
    dist = S.bray_curtis(counts)
    pm = S.permanova(dist, ["A", "A", "A", "B", "B", "B"], permutations=199)
    assert pm["R2"] > 0.9
    # n=6、2 组时等价划分只有 10 种，可达最小 p≈0.1——这是统计事实，不是算法缺陷
    assert pm["min_achievable_p"] >= 0.05   # 1/C(6,3)=0.05
    assert pm["p_value"] <= 0.11


def test_f3_genetic_diversity_handcalc():
    geno = pd.DataFrame({
        "population": ["P1", "P1", "P1"],
        "L1": ["A/A", "A/T", "T/T"],
    })
    out = S.genetic_diversity(geno, "population")
    row = out["table"][0]
    assert abs(row["He"] - 0.5) < 1e-6
    assert abs(row["Ho"] - 1 / 3) < 1e-3   # 报告保留 4 位小数
    assert abs(row["PIC"] - 0.375) < 1e-6
    assert abs(row["Na"] - 2) < 1e-6


def test_f3_logistic_auc_separable():
    X = np.array([[0.0], [0.1], [0.2], [0.9], [1.0], [1.1]])
    y = np.array([0, 0, 0, 1, 1, 1])
    fit = S.fit_logistic(X, y)
    assert fit["auc"] == 1.0
    assert fit["coef"][1] > 0


def test_f3_kmer_similarity():
    a = "ATGCGTACGTAGCTAGCTAGC"
    assert abs(S.kmer_similarity(a, a, k=6) - 1.0) < 1e-9
    assert S.kmer_similarity(a, "TTTTTTTTTTTTTTTTTTTT", k=6) == 0.0


# ------------------------------------------------------------------ F4–F10 各类型链路
def _run(study_type, df, extras=None):
    return FA.run_analysis(df, study_type, extras=extras or {}, allow_synthetic=True)


def test_f4_group_effect_types():
    df = base_df(12, **{"多糖": [30 + i for i in range(12)]})
    for t in ("physiology", "cultivation", "postharvest", "biotech", "general", "breeding"):
        r = _run(t, df)
        assert r.ok, (t, [i.message for i in r.blocks])
        assert "组间比较" in r.tables


def test_f5_taxonomy_barcode_needs_reference():
    df = base_df(4, sequence=["ATGCGTACGTAGCTAGCTAGC"] * 4, marker=["ITS2"] * 4)
    r = _run("taxonomy", df)
    assert r.ok
    assert any("no_reference_library" in s or "参考序列库" in s for s in r.skipped)
    assert any("不得用最相似物种" in l for l in r.limitations)

    ref = pd.DataFrame({"ref_species": ["Panax notoginseng"], "ref_sequence": ["ATGCGTACGTAGCTAGCTAGC"]})
    r2 = _run("taxonomy", df, {"references": ref})
    tab = r2.tables["条形码比对"]
    assert (tab["level"] == "species").all()
    assert abs(tab["similarity"].iloc[0] - 1.0) < 1e-6


def test_f6_ecology_two_modes():
    df = base_df(14, **{"年均温": [15 + i * 0.3 for i in range(14)],
                        "年降水": [900 + i * 15 for i in range(14)]})
    df["presence"] = [0] * 7 + [1] * 7
    r = _run("ecology", df)
    assert r.ok and "适生模型系数" in r.tables
    assert r.blocks["suitability"]["model"] == "logistic_regression"

    df2 = base_df(10, **{"年均温": [15 + i * 0.3 for i in range(10)]})
    r2 = _run("ecology", df2)
    assert r2.blocks["suitability"]["model"] == "environmental_envelope"
    assert any("不等同于 MaxEnt" in l for l in r2.limitations)


def test_f7_microbiome_diversity_community():
    n = 10
    df = base_df(n)
    rng = np.random.default_rng(7)
    counts = pd.DataFrame(rng.integers(1, 60, size=(n, 6)),
                          index=[f"S{i:03d}" for i in range(n)],
                          columns=[f"ASV{i}" for i in range(6)])
    r = _run("microbiome", df, {"abundance": counts})
    assert r.ok
    assert "α多样性" in r.tables and "β多样性_PCoA" in r.tables
    assert r.blocks["community"]["permanova"]["permutations"] >= 99


def test_f8_genetics_and_breeding():
    df = base_df(9)
    geno = pd.DataFrame({
        "population": ["P1"] * 3 + ["P2"] * 3 + ["P3"] * 3,
        **{f"L{i}": ["A/A", "A/T", "T/T", "A/A", "A/T", "T/T", "A/A", "A/A", "A/T"] for i in range(1, 5)},
    })
    r = _run("genetics", df, {"genotype": geno})
    assert r.ok and "遗传多样性" in r.tables
    assert len(r.tables["遗传多样性"]) == 3


def test_f9_conservation_draft():
    df = base_df(8)
    rng = np.random.default_rng(3)
    df["latitude"] = 23.3 + rng.normal(0, 0.15, 8)
    df["longitude"] = 104.2 + rng.normal(0, 0.15, 8)
    r = _run("conservation", df)
    assert r.ok and "保护评估草案" in r.tables
    d = r.blocks["draft_assessment"]
    assert d["EOO_km2"] > 0 and d["AOO_km2"] >= 4
    assert any("不替代 IUCN" in l for l in r.limitations)
    # 少于 5 点时不给面积指标
    r2 = _run("conservation", base_df(4))
    assert r2.blocks["draft_assessment"].get("EOO_km2") is None


def test_f10_ethnobotany_mapping():
    df = base_df(8, local_name=["三七", "田七", "金不换", "三七", "田七", "金不换", "三七", "田七"],
                 use_category=["止血", "止血", "补血", "止血", "补血", "补血", "止血", "止血"])
    r = _run("ethnobotany", df)
    assert r.ok and "物种映射" in r.tables
    assert r.blocks["name_mapping"]["n"] >= 1
    assert "列联检验" in r.tables


def test_f11_metabolism_enrichment_gate():
    df = base_df(10, **{"成分A": [1 + i * 0.2 for i in range(10)],
                        "成分B": [5 - i * 0.1 for i in range(10)]})
    r = _run("metabolism", df)
    assert r.ok
    assert any("enrichment" in s for s in r.skipped)
    sets = {"苯丙烷代谢": ["PAL", "C4H", "4CL", "CAD"], "三萜合成": ["SS", "SE", "CYP716"]}
    r2 = _run("metabolism", df, {"gene_sets": sets, "genes": ["PAL", "C4H", "SS"]})
    tab = r2.tables["通路富集"]
    assert len(tab) == 2
    assert tab["命中数"].max() >= 2


def test_f12_all_types_run_minimal():
    """12 个类型 + general，用最小可用数据都必须跑通（不允许异常跳过核心块）。"""
    df = base_df(12, **{"指标A": [10 + i for i in range(12)], "指标B": [3 * i for i in range(12)]})
    df["presence"] = [0] * 6 + [1] * 6
    counts = pd.DataFrame(np.arange(48).reshape(12, 4) + 1,
                          index=[f"S{i:03d}" for i in range(12)],
                          columns=[f"T{i}" for i in range(4)])
    geno = pd.DataFrame({"population": ["P1"] * 6 + ["P2"] * 6,
                         **{f"L{i}": (["A/A", "A/T", "T/T"] * 4) for i in range(1, 4)}})
    ref = pd.DataFrame({"ref_species": ["Panax notoginseng"], "ref_sequence": ["ATGCGTACGTAGCTAGCTAGC"]})
    df["sequence"] = "ATGCGTACGTAGCTAGCTAGC"
    df["marker"] = "ITS2"
    extras = {"abundance": counts, "genotype": geno, "references": ref,
              "gene_sets": {"通路1": ["A", "B", "C"]}, "genes": ["A"]}
    for key in TYPES:
        r = _run(key, df, extras)
        assert r.ok, (key, [i.message for i in r.blocks])
        assert r.blocks, f"{key} 未执行任何统计块"
        # 每个类型都必须产出描述统计
        assert "描述统计" in r.tables, key


# ------------------------------------------------------------------ F13 报告与清单
def test_f13_report_outputs(tmp_path):
    df = base_df(12, **{"多糖": [30 + i for i in range(12)]})
    r = _run("physiology", df)
    outs = FR.save_all(r, r.contract.df, tmp_path, title="测试报告",
                       inputs={"samples": "x.csv sha256:abc"}, command="lingshu flora run ...")
    assert Path(outs["html"]).exists() and Path(outs["html"]).stat().st_size > 5000
    assert Path(outs["excel"]).exists()
    assert Path(outs["manifest"]).exists()
    man = json.loads(Path(outs["manifest"]).read_text(encoding="utf-8"))
    assert man["study_type"] == "physiology" and man["contract"]["ok"] is True
    assert man["limitations"] and man["ai_boundary"]
    if outs.get("docx"):
        assert Path(outs["docx"]).exists()
    html = Path(outs["html"]).read_text(encoding="utf-8")
    for kw in ("一页速览", "方法", "限制与 AI 边界", "复现与溯源", "验收判据"):
        assert kw in html


def test_f14_blocked_run_has_no_tables(tmp_path):
    df = base_df(6).drop(columns=["latitude", "longitude"])
    r = _run("ecology", df)
    assert not r.ok
    assert r.tables == {}
    outs = FR.save_all(r, r.contract.df, tmp_path, title="阻断示例",
                       inputs={"samples": "x.csv sha256:abc"})
    html = Path(outs["html"]).read_text(encoding="utf-8")
    assert "未通过门禁" in html
    assert "SPATIAL_UNVERIFIED" in html


# ------------------------------------------------------------------ F15 CLI 一层
def test_f15_cli_flow(tmp_path, monkeypatch):
    from lingshu import cli
    proj = tmp_path / "proj"
    assert cli.main(["flora", "init", "--project", str(proj), "--type", "cultivation"]) == 0
    tpl = proj / "样本表_模板.xlsx"
    assert tpl.exists() and (proj / "使用说明.md").exists()
    # 示例数据默认被拦截
    assert cli.main(["flora", "check", "--samples", str(tpl), "--type", "cultivation"]) == 2
    assert cli.main(["flora", "check", "--samples", str(tpl), "--type", "cultivation",
                     "--allow-synthetic"]) == 0
    out = tmp_path / "out"
    assert cli.main(["flora", "run", "--samples", str(tpl), "--type", "cultivation",
                     "--out", str(out), "--allow-synthetic", "--json"]) == 0
    assert (out / "flora报告.docx").exists()
    assert (out / "flora_manifest.json").exists()


def test_f16_species_cli(tmp_path):
    from lingshu import cli
    assert cli.main(["flora", "species", "--query", "田七"]) == 0
    p = tmp_path / "sp.csv"
    assert cli.main(["flora", "species", "--out", str(p)]) == 0
    assert p.exists() and len(pd.read_csv(p)) > 50


# ------------------------------------------------------------------ F17 严谨性：禁止编造
def test_f17_no_fabrication_gates():
    """缺参考库/基因集/背景点时，必须显式写"未执行"，不得产出编造结果。"""
    df = base_df(6, sequence=["ATGCGTACGTAGCTAGCTAGC"] * 6)
    r = _run("taxonomy", df)
    assert not any(t for name, t in r.tables.items() if name == "条形码比对")
    assert any("未执行" in l or "不得" in l for l in r.limitations)

    r2 = _run("metabolism", base_df(8, **{"成分A": list(range(8))}))
    assert "通路富集" not in r2.tables
