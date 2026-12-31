"""v0.26.0：参考文献核验（refs）接入 paper manuscript / study 流水线的回归测试。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _make_rx(tmp_path: Path) -> Path:
    rx = tmp_path / "rx_demo"
    (rx / "tables").mkdir(parents=True)
    man = {
        "tool": "Lingshu (灵素)", "version": "0.26.0",
        "generated_at": "2026-12-31T10:00:00+08:00",
        "params": {"min_support": 0.1, "min_confidence": 0.6, "min_lift": 1.0, "min_count": 3,
                   "corr_degree": 6, "penalty_degree": 2},
        "data_sources": [],
        "counts": {
            "n_formulas": 30, "n_herbs": 12, "n_records": 88, "n_rules": 9,
            "n_nodes": 12, "n_edges": 20, "n_communities": 2, "n_formula_clusters": 4,
            "n_attr_herbs": 12, "n_pmi_pairs": 20, "n_mie_pairs": 66,
            "n_core_groups": 3, "n_new_formulas": 1, "n_dose_herbs": 0,
        },
        "evidence_summary": [],
    }
    (rx / "run_manifest.json").write_text(json.dumps(man, ensure_ascii=False), "utf-8")
    (rx / "tables" / "herb_frequency.csv").write_text(
        "rank,herb,count,freq\n1,酸枣仁,20,0.667\n2,茯苓,15,0.5\n3,甘草,12,0.4\n", "utf-8")
    (rx / "tables" / "rules.csv").write_text(
        "rule,support,confidence,lift,count\n酸枣仁+茯苓 → 甘草,0.3,0.8,1.5,9\n", "utf-8")
    return rx


def test_manuscript_refs_offline_integration(tmp_path):
    from lingshu.manuscript import build_manuscript

    rx = _make_rx(tmp_path)
    out = tmp_path / "ms"
    refs = ROOT / "examples" / "refs" / "示例_参考文献.bib"
    txt = ROOT / "examples" / "refs" / "示例_正文.md"
    res = build_manuscript(rx_dir=rx, out_dir=out, refs=refs, refs_text=txt, refs_offline=True)
    s = res["refs_summary"]
    assert s is not None and s["n_refs"] == 4
    assert s["counts"]["not_checked_offline"] == 4
    # 产出文件齐全
    rdir = Path(res["refs_dir"])
    assert rdir.exists()
    for name in ("refs报告.html", "refs报告.docx", "refs结果.xlsx", "refs_manifest.json"):
        assert (rdir / name).exists(), name
    # 论文素材包增加第 8 章，且含文内引用核对与局限提示
    md = Path(res["markdown"]).read_text("utf-8")
    assert "8 参考文献核验（作者提供的参考文献）" in md
    assert "只核验、不补写" in md
    assert "未核验 4" in md
    wp = Path(res["writing_pack_md"]).read_text("utf-8")
    assert "文献核验清单.csv" in wp
    # 文献核验清单追加用户文献行 U01..U04
    csv_txt = Path(res["references_check_csv"]).read_text("utf-8-sig")
    assert "U01" in csv_txt and "U04" in csv_txt and "not_checked_offline" in csv_txt
    # manifest 与输入记录
    manifest = json.loads((out / "manifest.json").read_text("utf-8"))
    assert manifest["inputs"]["refs"].endswith("示例_参考文献.bib")
    assert manifest["inputs"]["refs_offline"] is True
    assert manifest["refs_summary"]["n_refs"] == 4


def test_manuscript_without_refs_no_refs_section(tmp_path):
    from lingshu.manuscript import build_manuscript

    rx = _make_rx(tmp_path)
    out = tmp_path / "ms2"
    res = build_manuscript(rx_dir=rx, out_dir=out)
    assert res["refs_summary"] is None and res["refs_dir"] is None
    md = Path(res["markdown"]).read_text("utf-8")
    assert "参考文献核验（作者提供的参考文献）" not in md
    assert not (out / "refs").exists()


def test_study_and_cli_expose_refs():
    """study.run_study 签名与 CLI 子命令都暴露 refs 参数。"""
    import inspect
    from lingshu import study as study_mod

    params = inspect.signature(study_mod.run_study).parameters
    for name in ("refs", "refs_text", "refs_offline"):
        assert name in params, name
    src = (ROOT / "lingshu" / "cli.py").read_text("utf-8")
    assert 'ms.add_argument("--refs"' in src and 'st.add_argument("--refs"' in src
    assert "refs=getattr(args, \"refs\", None)" in src
