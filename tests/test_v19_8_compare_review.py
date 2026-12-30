"""v0.19.8：双口径对照（--compare-review）与敏感性分析「剔除复核成分」标准场景。"""
import json

from lingshu.compliance import run_checks
from lingshu.np.sensitivity import build_scenarios
from lingshu.pipeline import NPOptions


def test_build_scenarios_contains_review_scenario():
    sc = build_scenarios(30.0, 0.18, 400)
    assert sc[0][4] is False  # 基线
    label, ob, dl, ppi, drop = sc[1]
    assert "复核" in label and drop is True
    assert ob == 30.0 and dl == 0.18 and ppi == 400
    assert sum(1 for s in sc if s[4]) == 1  # 只有一个是剔除复核场景


def test_npoptions_compare_review_default_false():
    import dataclasses

    fields = {f.name: f for f in dataclasses.fields(NPOptions)}
    assert "compare_review" in fields
    assert fields["compare_review"].default is False


def test_compliance_checks_review_and_compare(tmp_path):
    (tmp_path / "tables").mkdir()
    (tmp_path / "tables" / "compound_review.csv").write_text("name,herb_cn\nAlanine,丹参\n", "utf-8")
    (tmp_path / "run_manifest.json").write_text(
        json.dumps({"counts": {"n_compounds": 10, "n_review_flagged": 1}, "params": {"ob": 30, "dl": 0.18, "ppi_score": 400, "fdr": 0.05}}),
        "utf-8",
    )
    rows = run_checks(tmp_path)
    by_req = {r["requirement"]: r for r in rows}
    key = next(k for k in by_req if "成分可信度复核" in k)
    assert by_req[key]["satisfied"] is True
    assert "1 条" in by_req[key]["note"]
    key2 = next(k for k in by_req if "双口径对照" in k)
    assert by_req[key2]["satisfied"] is False  # 还没有 review_compare.md

    (tmp_path / "review_compare.md").write_text("# 双口径对比\n", "utf-8")
    rows = run_checks(tmp_path)
    by_req = {r["requirement"]: r for r in rows}
    key2 = next(k for k in by_req if "双口径对照" in k)
    assert by_req[key2]["satisfied"] is True


def test_review_compare_plot_outputs_three_formats(tmp_path):
    from lingshu.viz import plots

    plots.review_compare([("活性成分", 78, 49), ("共同靶点", 339, 101)], tmp_path / "10_review_compare", footer="test")
    for ext in ("png", "pdf", "svg"):
        assert (tmp_path / f"10_review_compare.{ext}").exists()


def test_qc_counts_review_flagged_compounds():
    """数据包体检要报出“通过筛选且有靶点的成分里有多少被复核清单标记”。"""
    import pandas as pd

    from lingshu.datasets import DataPack
    from lingshu.qc import check_pack

    comp = pd.DataFrame({
        "compound_id": ["C1", "C2", "C3"],
        "name": ["Quercetin", "Alanine", "Glycine"],
        "ob": [46.0, 88.0, 47.0],
        "dl": [0.3, 0.2, 0.2],
        "herb_cn": ["三七", "丹参", "丹参"],
    })
    ct = pd.DataFrame({
        "compound_id": ["C1", "C2", "C2", "C3"],
        "gene": ["TNF", "INS", "AKT1", "CAT"],
    })
    herbs = pd.DataFrame({"herb": ["三七", "丹参"], "herb_cn": ["三七", "丹参"]})
    pack = DataPack(name="rv", tables={"herbs": herbs, "compounds": comp, "compound_targets": ct,
                                        "disease_targets": pd.DataFrame(columns=["gene"])}, meta={})
    res = check_pack(pack, ob=30, dl=0.18)
    assert res["metrics"]["n_review_flagged"] == 2  # Alanine、Glycine
    assert any("复核" in w for w in res["warnings"])
