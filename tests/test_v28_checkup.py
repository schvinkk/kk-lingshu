"""v0.28.0：投稿前总检（lingshu checkup）回归测试。"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def _fake_pack(tmp_path: Path, name: str = "ms", refs_summary=None, citation=None,
               claim_filled: bool = True, refs_rows=None) -> Path:
    ms = tmp_path / name
    (ms / "figures").mkdir(parents=True)
    (ms / "tables").mkdir(parents=True)
    (ms / "论文素材包.md").write_text("# 论文素材包\n正文", encoding="utf-8")
    (ms / "论文素材包.docx").write_bytes(b"PK fake docx")
    (ms / "写作工作包.md").write_text("# 写作工作包\n规则", encoding="utf-8")
    (ms / "事实台账.csv").write_text("fact_id,数值\nF01,339\n", encoding="utf-8-sig")
    (ms / "用户材料登记.csv").write_text("file,role\n大纲.md,outline\n", encoding="utf-8-sig")
    claim = "段落编号,草稿句子或论点,引用的事实fact_id,对应数值/表述,文献ref_id,文献来源与核验状态,是否已核对原文,备注\n"
    if claim_filled:
        claim += "P01,共 339 个共同靶点,F01,339,R01,内置,是,\n"
    (ms / "事实引文对照表模板.csv").write_text(claim, encoding="utf-8-sig")
    rows = refs_rows if refs_rows is not None else [("R01", "内置方法学引用", "请作者核对原文"), ("U01", "用户文献", "已核实 [verified]")]
    with (ms / "文献核验清单.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["ref_id", "citation", "verification_status"])
        for r in rows:
            w.writerow(r)
    manifest = {
        "tool": "Lingshu (灵素)", "version": "0.28.0", "generated_at": "2026-12-31T10:00:00",
        "inputs": {"outline": "大纲.md", "examples": None, "refs": "参考文献.bib"},
        "outputs": {"markdown": str(ms / "论文素材包.md"), "docx": str(ms / "论文素材包.docx"),
                    "writing_pack_md": str(ms / "写作工作包.md"), "facts_csv": str(ms / "事实台账.csv"),
                    "materials_csv": str(ms / "用户材料登记.csv"),
                    "references_check_csv": str(ms / "文献核验清单.csv"),
                    "claim_map_template_csv": str(ms / "事实引文对照表模板.csv")},
        "n_figures": 0, "n_tables": 0, "n_facts": 1, "n_materials": 1,
    }
    (ms / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    if refs_summary is not None:
        (ms / "refs").mkdir()
        (ms / "refs" / "refs_manifest.json").write_text(json.dumps({
            "module": "refs", "n_refs": refs_summary.get("n_refs", 2), "summary": refs_summary,
            "citation_check": citation,
        }, ensure_ascii=False), encoding="utf-8")
    return ms


def _good_refs():
    counts = {k: 0 for k in ("verified", "probable", "mismatch", "doi_not_found", "not_found",
                             "missing_title", "network_error", "not_checked_offline")}
    counts["verified"] = 2
    return {"n_refs": 2, "counts": counts, "needs_attention": 0, "n_structural_issues": 0}


def test_checkup_all_green_is_grade_a(tmp_path):
    from lingshu.checkup import run_checkup

    ms = _fake_pack(tmp_path, refs_summary=_good_refs(),
                    citation={"n_citation_marks": 3, "cited_not_listed": [], "listed_not_cited": []})
    res = run_checkup(ms)
    assert res["ok"] is True and res["grade"] == "A" and "通过" in res["verdict"], res["items"]
    files = res["files"]
    for key in ("md", "html", "docx", "xlsx", "manifest"):
        assert files.get(key) and Path(files[key]).exists(), key
    md = Path(files["md"]).read_text("utf-8")
    assert "投稿前总检报告" in md and "圆桌评审" in md and "边界声明" in md
    assert pd.read_excel(files["xlsx"], sheet_name="检查项").shape[0] == len(res["items"])


def test_checkup_flags_blocking_refs_and_citation_gap(tmp_path):
    from lingshu.checkup import run_checkup

    counts = {k: 0 for k in ("verified", "probable", "mismatch", "doi_not_found", "not_found",
                             "missing_title", "network_error", "not_checked_offline")}
    counts.update({"verified": 1, "doi_not_found": 1, "not_found": 1})
    ms = _fake_pack(tmp_path, name="ms_bad", refs_summary={"n_refs": 4, "counts": counts, "needs_attention": 2, "n_structural_issues": 1},
                    citation={"n_citation_marks": 4, "cited_not_listed": [9], "listed_not_cited": [3]},
                    refs_rows=[("U01", "x", "已核实 [verified]"), ("U02", "y", "DOI 查无此号（疑似写错） [doi_not_found]")])
    res = run_checkup(ms)
    assert res["ok"] is False and res["grade"] == "C"
    titles = {(it["title"], it["status"]) for it in res["items"]}
    assert ("参考文献逐条核验", "FAIL") in titles
    assert ("文内引用编号核对", "FAIL") in titles
    assert ("文献核验清单（用户文献 U 行）", "WARN") in titles
    md = Path(res["files"]["md"]).read_text("utf-8")
    assert "[9]" in md and "不通过" in md


def test_checkup_warns_when_refs_missing_and_claim_empty(tmp_path):
    from lingshu.checkup import run_checkup

    ms = _fake_pack(tmp_path, name="ms_norefs", refs_summary=None, claim_filled=False)
    res = run_checkup(ms)
    assert res["ok"] is True and res["grade"] == "B" and "有条件通过" in res["verdict"]
    pairs = {(it["title"], it["status"]) for it in res["items"]}
    assert ("参考文献核验（refs）", "WARN") in pairs
    assert ("事实引文对照表", "WARN") in pairs
    assert ("数字与表述溯源", "SKIP") in pairs


def test_checkup_numbers_audit(tmp_path):
    from lingshu.checkup import run_checkup

    # 最小 np 结果目录（与 test_v19_9 同构）
    d = tmp_path / "res"
    t = d / "tables"
    t.mkdir(parents=True)
    (d / "run_manifest.json").write_text(json.dumps({
        "tool": "lingshu", "params": {"ob": 30.0, "ppi_score": 400},
        "counts": {"n_compounds": 78, "n_shared": 339, "n_ppi_edges": 8336, "n_kegg_sig": 121},
    }), encoding="utf-8")
    pd.DataFrame({"compound_id": ["C1"], "name": ["Quercetin"], "name_cn": ["槲皮素"],
                  "herb_cn": ["三七"], "ob": [46.0], "dl": [""]}).to_csv(t / "compounds.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame({"node": ["IL6", "AKT1", "TNF"], "degree": [229, 223, 210]}).to_csv(t / "hub_genes.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame({"category": ["KEGG"], "description": ["PI3K-Akt signaling pathway"], "gene_count": [45],
                  "pvalue": [1.28e-12], "genes": ["AKT1/IL6/TNF"]}).to_csv(t / "kegg.csv", index=False, encoding="utf-8-sig")
    paper = tmp_path / "草稿.md"
    paper.write_text("本研究筛选出 78 个活性成分，获得 339 个共同靶点，PPI 边 8336 条、显著 KEGG 通路 121 条。\n"
                     "枢纽基因包括 IL6、AKT1、TNF，主要富集于 PI3K-Akt signaling pathway。代表性成分为槲皮素（Quercetin）。\n",
                     encoding="utf-8")
    ms = _fake_pack(tmp_path, name="ms_num", refs_summary=_good_refs(),
                    citation={"n_citation_marks": 0, "cited_not_listed": [], "listed_not_cited": []})
    res = run_checkup(ms, np_dir=d, paper=paper)
    na = res["numbers_audit"]
    assert na is not None and na["n_red"] == 0
    nums_items = [it for it in res["items"] if it["group"] == "numbers"]
    assert len(nums_items) == 1 and nums_items[0]["status"] in ("PASS", "WARN")
    assert Path(na["report"]).exists()


def test_cli_checkup_json_exit_code(tmp_path, capsys):
    from lingshu.cli import main

    ms = _fake_pack(tmp_path, name="ms_cli", refs_summary=_good_refs(),
                    citation={"n_citation_marks": 1, "cited_not_listed": [], "listed_not_cited": []})
    code = main(["checkup", "--manuscript", str(ms), "--json"])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["ok"] is True and out["grade"] == "A"
    assert Path(out["files"]["manifest"]).exists()
