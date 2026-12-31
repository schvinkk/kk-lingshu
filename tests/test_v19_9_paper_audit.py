"""论文核验（np audit）的回归测试，含一组"幻觉论文"对抗用例。"""

from __future__ import annotations

import json

import pandas as pd
import pytest

from lingshu.np.audit import build_ledger, run_audit, split_refs


def _fake_results(tmp_path):
    """构造一个最小的结果目录：manifest counts + 三张关键表。"""
    d = tmp_path / "res"
    t = d / "tables"
    t.mkdir(parents=True)
    man = {
        "tool": "lingshu",
        "params": {"ob": 30.0, "ppi_score": 400},
        "counts": {"n_compounds": 78, "n_shared": 339, "n_ppi_edges": 8336, "n_kegg_sig": 121},
    }
    (d / "run_manifest.json").write_text(json.dumps(man), encoding="utf-8")
    pd.DataFrame({
        "compound_id": ["C1", "C2"],
        "name": ["Quercetin", "Luteolin"],
        "name_cn": ["槲皮素", "木犀草素"],
        "herb_cn": ["三七", "丹参"],
        "ob": [46.0, 96.2543],
        "dl": ["", ""],
    }).to_csv(t / "compounds.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame({"node": ["IL6", "AKT1", "TNF"], "degree": [229, 223, 210]}).to_csv(
        t / "hub_genes.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame({
        "category": ["KEGG"] * 2,
        "description": ["Lipid and atherosclerosis", "PI3K-Akt signaling pathway"],
        "gene_count": [45, 45],
        "pvalue": [2.2567e-23, 1.28e-12],
        "genes": ["AKT1/IL6/TNF", "AKT1/IL6"],
    }).to_csv(t / "kegg.csv", index=False, encoding="utf-8-sig")
    return d


def test_ledger_collects_numbers_and_entities(tmp_path):
    led = build_ledger(_fake_results(tmp_path))
    assert led.counts["n_shared"] == 339
    assert {"IL6", "AKT1", "TNF"} <= led.genes
    assert "Lipid and atherosclerosis" in led.pathways
    assert "Quercetin" in led.compounds
    assert "三七" in led.herbs
    assert led.numbers.size > 5


def test_clean_paper_is_graded_a(tmp_path):
    d = _fake_results(tmp_path)
    paper = tmp_path / "论文.md"
    paper.write_text(
        "本研究筛选出 78 个活性成分，获得 339 个共同靶点，PPI 边 8336 条、显著 KEGG 通路 121 条。\n"
        "枢纽基因包括 IL6、AKT1、TNF，主要富集于 Lipid and atherosclerosis 与 PI3K-Akt signaling pathway。\n"
        "代表性成分为槲皮素（Quercetin）。\n"
        "本研究为计算预测，未开展实验验证，结论需后续实验证实。\n",
        encoding="utf-8")
    res = run_audit(d, paper, tmp_path / "out")
    assert res["n_red"] == 0
    assert res["grade"] == "A"
    assert res["rate"] > 0.9


def test_hallucinated_paper_is_caught(tmp_path):
    """一篇"裸模型凭印象写"的论文：数字对不上、基因查无、通路查无、声称做了实验。"""
    d = _fake_results(tmp_path)
    paper = tmp_path / "幻觉论文.md"
    paper.write_text(
        "本研究共筛选出 168 个活性成分，得到 421 个共同靶点，PPI 网络含 12043 条边。\n"
        "枢纽基因为 IL6、AKT1、CXCL12X、FAKE7，关键通路为 Xylose reprogramming signaling pathway。\n"
        "Western blot 结果显示七参片显著上调 IL6 蛋白表达，分子对接显示结合能为 -8.9 kcal/mol。\n",
        encoding="utf-8")
    res = run_audit(d, paper, tmp_path / "out2")
    assert res["n_red"] >= 2, "实验性表述与对接声称必须被判红线"
    assert res["grade"] != "A"

    from lingshu.np.audit import read_paper, audit_genes, audit_pathways
    _, text = read_paper(paper)
    led = build_ledger(d)
    genes = {i.value: i.status for i in audit_genes(text, led)}
    assert genes.get("CXCL12X") == "待核" and genes.get("FAKE7") == "待核"
    assert genes.get("IL6") == "可溯源"
    paths = {i.value: i.status for i in audit_pathways(text, led)}
    assert any(s == "待核" for s in paths.values()), "编造的通路名应被判待核"


def test_reference_section_is_excluded(tmp_path):
    body = "正文：共 78 个活性成分。\n"
    refs = "参考文献\n[1] Foo J. Nature. 2017;377(21):2063-2072.\n"
    text = body + refs
    b, r = split_refs(text)
    assert "2063" not in b and "2063" in r

    d = _fake_results(tmp_path)
    paper = tmp_path / "论文2.md"
    paper.write_text(text, encoding="utf-8")
    res = run_audit(d, paper, tmp_path / "out3")
    # 卷期页码被剔除后，正文只有 78 一个数字，应全部可溯源（成分未点名只算提示，不算数字问题）
    assert res["n_red"] == 0
    import csv as _csv
    rows = list(_csv.DictReader(open(res["detail"], encoding="utf-8-sig")))
    assert [r for r in rows if r["类别"] == "数字" and r["判定"] == "待核"] == []


def test_rounding_tolerance_matches(tmp_path):
    """论文把 96.2543 写成 96.25 应判可溯源，而不是"查无来源"。"""
    from lingshu.np.audit import _hit_number

    d = _fake_results(tmp_path)
    led = build_ledger(d)
    assert _hit_number(96.25, led.numbers, "96.25") is not None
    # 整数不做容差匹配：97 不应命中 96.2543
    assert _hit_number(97.0, led.numbers, "97") is None
