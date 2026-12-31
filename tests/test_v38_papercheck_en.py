"""v0.38.0：papercheck 英文论文专项规则（拓扑/阈值/增长率/关联规则支持度/表格 Total 行）。"""
from __future__ import annotations

from pathlib import Path

from lingshu.papercheck.checks_en import (check_en_network_topology, check_en_threshold_conflict, check_en_growth_rate,
                                           check_en_assoc_rules, check_en_table_totals)
from lingshu.papercheck.reader import PaperDoc, Table


def _doc(text="", tables=None):
    return PaperDoc(path="x", text=text, paragraphs=[], tables=tables or [])


def test_en_network_topology_mismatch_and_ok():
    bad = _doc("The PPI network contained 8 nodes and 20 interaction edges, with an average degree of 8.75.")
    hit = check_en_network_topology(bad)
    assert hit and hit[0]["level"] == "高" and "2E/V = 5.0000" in hit[0]["detail"]
    good = _doc("The network had 10 nodes and 15 edges, with an average degree of 3.0.")
    assert check_en_network_topology(good) == []


def test_en_threshold_conflict_and_ok():
    bad = _doc("Screening used probability >= 0.5. Later, probability >= 0.8 was applied.")
    hit = check_en_threshold_conflict(bad)
    assert hit and "probability" in hit[0]["title"]
    ok = _doc("Screening used probability >= 0.5 throughout; confidence >= 0.6 was used for rules.")
    assert check_en_threshold_conflict(ok) == []


def test_en_growth_rate_and_year_guard():
    bad = _doc("Body weight increased from 10.0 g to 16.4 g by 80.0%.")
    hit = check_en_growth_rate(bad)
    assert hit and "64.00%" in hit[0]["detail"]
    ok = _doc("Weight increased from 10 g to 12 g by 20%. The study ran from 2020 to 2022 by 50%.")
    assert check_en_growth_rate(ok) == []


def test_en_assoc_rules_symmetric_support():
    rows = [["Rule", "Support", "Confidence", "Lift"], ["A → B", "0.30", "0.80", "1.5"],
            ["B → A", "0.40", "0.70", "1.2"]]
    hit = check_en_assoc_rules(_doc(tables=[Table(index=2, rows=rows)]))
    assert len(hit) == 1 and hit[0]["level"] == "高" and "symmetric" in hit[0]["title"].lower()
    ok = [["Rule", "Support", "Confidence", "Lift"], ["A → B", "0.30", "0.80", "1.5"], ["B → A", "0.30", "0.70", "1.2"]]
    assert check_en_assoc_rules(_doc(tables=[Table(index=2, rows=ok)])) == []


def test_en_total_row_mismatch():
    rows = [["Group", "N", "Events"], ["A", "30", "10"], ["B", "30", "12"], ["Total", "60", "25"]]
    hit = check_en_table_totals(_doc(tables=[Table(index=1, rows=rows)]))
    assert hit and "22" in hit[0]["detail"] and "25" in hit[0]["detail"]
    ok = [["Group", "N", "Events"], ["A", "30", "10"], ["B", "30", "12"], ["Total", "60", "22"]]
    assert check_en_table_totals(_doc(tables=[Table(index=1, rows=ok)])) == []


def test_run_papercheck_on_english_markdown(tmp_path):
    from lingshu.papercheck import run_papercheck
    md = tmp_path / "en.md"
    md.write_text("# A study\n\nThe PPI network contained 8 nodes and 20 edges, with an average degree of 8.75.\n"
                  "Screening used probability >= 0.5. Later probability >= 0.8 was used.\n\n"
                  "| Group | N | Events |\n| --- | --- | --- |\n| A | 30 | 10 |\n| B | 30 | 12 |\n| Total | 60 | 25 |\n",
                  encoding="utf-8")
    res = run_papercheck(md, out_dir=tmp_path / "out", docx=False)
    rules = {f["rule"] for f in res["findings"]}
    assert {"网络拓扑自洽", "阈值前后矛盾", "表格合计行自洽"} <= rules
    assert res["counts"]["高"] >= 2 and res["grade"] in ("C", "D")
