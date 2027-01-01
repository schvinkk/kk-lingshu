"""v0.8 功能测试：论文素材包（md/docx/bib/图表明细）。"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from lingshu.cli import main as cli_main
from lingshu.manuscript import build_manuscript


def _fake_np(tmp: Path) -> Path:
    t = tmp / "tables"
    f = tmp / "figures"
    t.mkdir(parents=True)
    f.mkdir(parents=True)
    (tmp / "run_manifest.json").write_text(json.dumps({
        "tool": "lingshu", "version": "0.7.0",
        "params": {"ob": 30, "dl": 0.18, "ppi_score": 400, "top_pathways": 20, "hub_top_n": 10,
                   "hub_method": "mcc", "disease_max_targets": 1200, "fdr": 0.05},
        "counts": {"n_compounds": 2, "n_target_genes": 20, "n_disease_targets": 100, "n_shared": 6,
                   "n_ppi_nodes": 6, "n_ppi_edges": 7, "n_go_sig": 5, "n_kegg_sig": 2, "n_modules": 1,
                   "n_ctp_nodes": 12, "n_ctp_edges": 20},
        "data_sources": [{"source": "Open Targets", "retrieved_at": "2026-12-30 00:00:00+0800"},
                         {"source": "STRING", "retrieved_at": "2026-12-30 00:00:00+0800"},
                         {"source": "Enrichr", "retrieved_at": "2026-12-29 00:00:00+0800"}],
    }, ensure_ascii=False), "utf-8")
    pd.DataFrame({"compound_id": ["C1", "C2"], "name": ["Q", "K"], "cid": [1, 2], "ob": [40, 35], "dl": [0.3, 0.2], "n_targets": [15, 8]}).to_csv(t / "compounds.csv", index=False)
    pd.DataFrame({"rank": [1, 2], "node": ["TP53", "AKT1"], "degree": [3, 2], "betweenness": [0.1, 0.2],
                  "closeness": [0.5, 0.4], "mcc": [1.2, 1.0], "method": ["mcc", "mcc"]}).to_csv(t / "hub_genes.csv", index=False)
    pd.DataFrame({"cluster_id": [1], "n_nodes": [3], "n_edges": [3], "score": [2.0], "nodes": ["TP53/AKT1/MDM2"]}).to_csv(t / "modules.csv", index=False)
    pd.DataFrame({"id": ["GO:1"], "description": ["Process A"], "gene_count": [3], "fold_enrichment": [10.0],
                  "p_adjust": [0.01], "genes": ["TP53/AKT1/MDM2"]}).to_csv(t / "go_bp.csv", index=False)
    pd.DataFrame({"id": ["hsa00001"], "description": ["Pathway X"], "gene_count": [3], "fold_enrichment": [8.0],
                  "p_adjust": [0.02], "genes": ["TP53/AKT1/MDM2"], "significant": [True]}).to_csv(t / "kegg.csv", index=False)
    (f / "01_venn.png").write_bytes(b"png")
    (f / "01_venn.pdf").write_bytes(b"pdf")
    return tmp


def test_manuscript_builds_all_outputs(tmp_path):
    np_dir = _fake_np(tmp_path / "np")
    out = tmp_path / "ms"
    res = build_manuscript(np_dir=np_dir, out_dir=out, title="测试论文")
    md = Path(res["markdown"]).read_text("utf-8")
    assert "测试论文" in md or "资料与方法" in md
    assert "OB ≥ 30%" in md and "DL ≥ 0.18" in md
    assert "共同靶点 6 个" in md
    assert "TP53、AKT1" in md and "Pathway X" in md
    assert "[1] " in md  # 参考文献
    assert "Open Targets（检索日期 2026-12-30）" in md
    assert "STRING（检索日期 2026-12-30）" in md
    assert md.count("Enrichr（检索日期") == 1  # 数据源去重
    bib = Path(res["bibtex"]).read_text("utf-8")
    assert "@article{szklarczyk2023string" in bib and "@article{ru2014tcmsp" in bib
    assert (out / "figures/图1_活性成分靶点与疾病靶点韦恩图.png").exists()
    assert (out / "figures/图1_活性成分靶点与疾病靶点韦恩图.pdf").exists()
    assert (out / "tables/np_hub_genes.csv").exists()
    styles = Path(res["refs_styles_md"])
    assert styles.exists() and styles.name == "参考文献_多格式.md"
    st = styles.read_text("utf-8")
    assert "GB/T 7714-2015" in st and "Vancouver" in st and "APA 7th" in st and "AMA 11th" in st
    assert "TCMSP: a database of systems pharmacology" in st
    mf = json.loads((out / "manifest.json").read_text("utf-8"))
    assert mf["outputs"]["refs_styles_md"].endswith("参考文献_多格式.md")
    man = json.loads((out / "manifest.json").read_text("utf-8"))
    assert man["n_figures"] == 1 and man["n_tables"] >= 1
    if res["docx"]:
        from docx import Document
        d = Document(str(res["docx"]))
        assert len(d.tables) >= 4 and any("资料与方法" in p.text for p in d.paragraphs)


def test_manuscript_requires_input(tmp_path, capsys):
    code = cli_main(["manuscript", "--out", str(tmp_path / "x")])
    assert code == 1
    assert "至少提供" in capsys.readouterr().err


def test_manuscript_cli_json(tmp_path, capsys):
    np_dir = _fake_np(tmp_path / "np")
    out = tmp_path / "ms"
    code = cli_main(["manuscript", "--np", str(np_dir), "--out", str(out), "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["n_figures"] == 1
    assert Path(payload["markdown"]).exists()