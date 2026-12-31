"""v0.39.0：英文规则扩展（样本量口径、ANOVA 缺 F）+ heritage 英文摘要 + UI 提示同步。"""
from __future__ import annotations

from pathlib import Path

from lingshu.papercheck.checks_en import check_en_sample_size, check_en_anova_no_f
from lingshu.papercheck.reader import PaperDoc

ROOT = Path(__file__).resolve().parents[1]


def _doc(text):
    return PaperDoc(path="x", text=text, paragraphs=[], tables=[])


def test_en_sample_size_conflict_and_subgroup_no_false_positive():
    bad = _doc("A total of 120 patients were enrolled. In total, 150 patients were included in the analysis.")
    hit = check_en_sample_size(bad)
    assert hit and hit[0]["level"] == "高" and "120" in hit[0]["detail"] and "150" in hit[0]["detail"]
    ok = _doc("A total of 120 patients were enrolled. Of these, 60 patients were randomized to each group.")
    assert check_en_sample_size(ok) == []


def test_en_anova_requires_p_value_and_missing_f():
    hit = check_en_anova_no_f(_doc("One-way ANOVA showed a significant difference (P < 0.05) between groups."))
    assert hit and hit[0]["level"] == "中" and "F statistic" in hit[0]["detail"]
    assert check_en_anova_no_f(_doc("One-way ANOVA showed a significant difference (F(2, 57) = 5.21, P < 0.05).")) == []
    assert check_en_anova_no_f(_doc("One-way ANOVA was used; F = 5.2, P = 0.03.")) == []
    assert check_en_anova_no_f(_doc("One-way ANOVA was used to compare groups.")) == []


def test_en_rules_integrated_in_run_checks(tmp_path):
    from lingshu.papercheck import run_papercheck
    md = tmp_path / "en2.md"
    md.write_text("# Study\n\nA total of 120 patients were enrolled. In total, 150 patients were included.\n\n"
                  "One-way ANOVA showed a significant difference (P < 0.05).\n", encoding="utf-8")
    res = run_papercheck(md, out_dir=tmp_path / "o", docx=False)
    rules = {f["rule"] for f in res["findings"]}
    assert "样本量口径矛盾" in rules and "统计量完整性" in rules


def test_heritage_english_summary(tmp_path):
    from lingshu.heritage import write_template, run_heritage
    t = write_template(tmp_path / "tpl")
    res = run_heritage(t["xlsx"], out_dir=tmp_path / "out")
    md = Path(res["files"]["md"]).read_text("utf-8")
    html = Path(res["files"]["html"]).read_text("utf-8")
    assert "English Summary" in md and "Heritage & Cultural Resource Protection Dossier" in md
    assert "English Summary" in html and "does NOT certify any legal status" in html
    assert "blocking" in md and "Coverage: source" in md


def test_ui_hint_mentions_english_rules():
    ui = (ROOT / "lingshu" / "ui.py").read_text(encoding="utf-8")
    assert "9 类英文论文专项规则" in ui and "ANOVA F" in ui and "95% CI order" in ui
