"""v0.44.0：英文规则扩至 9 类（E8 P=0.000、E9 95% CI 上下限倒置）。"""
from __future__ import annotations

from pathlib import Path

from lingshu.papercheck.checks_en import check_en_p_zero, check_en_ci_order
from lingshu.papercheck.reader import PaperDoc

ROOT = Path(__file__).resolve().parents[1]


def _doc(t):
    return PaperDoc(path="x", text=t, paragraphs=[], tables=[])


def test_p_zero_rule():
    hit = check_en_p_zero(_doc("The difference was significant (P = 0.000)."))
    assert len(hit) == 1 and hit[0]["level"] == "高" and "P < 0.001" in hit[0]["detail"]
    assert check_en_p_zero(_doc("P < 0.001; P = 0.012; p < 0.0001 is acceptable.")) == []


def test_ci_order_rule():
    hit = check_en_ci_order(_doc("OR = 1.82 (95% CI: 3.2–1.1)."))
    assert len(hit) == 1 and hit[0]["level"] == "高" and "3.2" in hit[0]["detail"]
    assert check_en_ci_order(_doc("OR = 0.7 (95% CI 0.5-0.9); beta = -1.2 (95% CI: -2.0 to -0.5).")) == []


def test_integrated_and_copy_synced():
    from lingshu.papercheck import run_papercheck
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        md = Path(td) / "en3.md"
        md.write_text("# R\n\nRisk was higher (OR = 1.8, 95% CI: 3.2–1.1, P = 0.000).\n", encoding="utf-8")
        res = run_papercheck(md, out_dir=Path(td) / "o", docx=False)
        rules = {f["rule"] for f in res["findings"]}
        assert "统计报告规范" in rules and "置信区间自洽" in rules
    for f in ("lingshu/ui.py", "lingshu/cli.py", "lingshu/papercheck/report.py", "README.md"):
        assert "9 类英文" in (ROOT / f).read_text(encoding="utf-8"), f
