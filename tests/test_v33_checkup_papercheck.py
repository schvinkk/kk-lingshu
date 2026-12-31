"""v0.33.0：总检联动论文反向核查（checkup --papercheck）+ PDF 表格严格准入回归。"""
from __future__ import annotations

from pathlib import Path

from tests.test_v28_checkup import _fake_pack, _good_refs

ROOT = Path(__file__).resolve().parents[1]


def _ms(tmp_path, name, refs=None):
    return _fake_pack(tmp_path, name=name, refs_summary=refs or _good_refs(),
                      citation={"n_citation_marks": 1, "cited_not_listed": [], "listed_not_cited": []})


def test_checkup_without_papercheck_is_skip(tmp_path):
    from lingshu.checkup import run_checkup
    ms = _ms(tmp_path, "ms_skip")
    res = run_checkup(ms, out_dir=ms / "终检")
    assert res.get("papercheck") is None
    sk = [it for it in res["items"] if it["group"] == "papercheck"]
    assert sk and sk[0]["status"] == "SKIP"


def test_checkup_with_real_style_paper_passes(tmp_path):
    from lingshu.checkup import run_checkup
    ms = _ms(tmp_path, "ms_real")
    paper = tmp_path / "good.md"
    paper.write_text("# 某研究\n\n共纳入 120 例患者，其中治疗组 60 例，对照组 60 例。\n\n"
                     "| 组别 | 例数 | 有效率(%) |\n| --- | --- | --- |\n| 治疗组 | 60 | 35 |\n| 对照组 | 60 | 35 |\n",
                     encoding="utf-8")
    res = run_checkup(ms, out_dir=ms / "终检", paper=paper, papercheck=True)
    pc = res["papercheck"]
    assert pc and pc["score"] >= 90 and pc["counts"]["高"] == 0, pc
    assert all(it["status"] != "FAIL" for it in res["items"] if it["group"] == "papercheck")


def test_checkup_with_fabricated_paper_fails(tmp_path):
    from lingshu.checkup import run_checkup
    ms = _ms(tmp_path, "ms_fake")
    paper = tmp_path / "bad.md"
    paper.write_text(
        "# 某研究\n\n构建了 8 个节点的网络，平均度 8.75（由 2E/V 算得应远小于此）。\n\n"
        "筛选成分时以概率 ≥0.5 为阈值；后文又以概率 ≥0.8 为阈值。\n\n"
        "| 组别 | 例数 | 有效率(%) |\n| --- | --- | --- |\n| 治疗组 | 60 | 156 |\n| 对照组 | 60 | 40 |\n",
        encoding="utf-8")
    res = run_checkup(ms, out_dir=ms / "终检", paper=paper, papercheck=True)
    pc = res["papercheck"]
    assert pc and pc["counts"]["高"] >= 1, pc
    fails = [it for it in res["items"] if it["group"] == "papercheck" and it["status"] == "FAIL"]
    assert fails and res["grade"] == "C"
    md = (ms / "终检" / "终检报告.md").read_text("utf-8")
    assert "论文内部一致性（papercheck）" in md


def test_checkup_papercheck_requires_paper(tmp_path):
    from lingshu.checkup import run_checkup
    ms = _ms(tmp_path, "ms_nopaper")
    res = run_checkup(ms, out_dir=ms / "终检", papercheck=True)
    fails = [it for it in res["items"] if it["group"] == "papercheck" and it["status"] == "FAIL"]
    assert fails and "需要同时提供" in fails[0]["detail"]


def test_cli_and_ui_expose_papercheck_flag():
    cli = (ROOT / "lingshu" / "cli.py").read_text(encoding="utf-8")
    assert '"--papercheck"' in cli and "papercheck=getattr(args" in cli and "--no-papercheck" in cli
    ui = (ROOT / "lingshu" / "ui.py").read_text(encoding="utf-8")
    assert "ckPapercheck" in ui and 'body.get("papercheck")' in ui


def test_pdf_table_strict_admission():
    from lingshu.papercheck.reader import _strict_pdf_table
    good = [["组别", "例数", "有效率(%)"], ["治疗组", "60", "85.0"], ["对照组", "60", "40.0"]]
    assert _strict_pdf_table(good) is True
    garbage = [["1", "2"], ["x"], ["合计", "abc"]]
    assert _strict_pdf_table(garbage) is False
