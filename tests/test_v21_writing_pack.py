"""v0.19.4：论文写作工作包（事实台账 + 作者大纲 + 参考例文 + 文献核验）回归测试。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(name: str) -> str:
    return (ROOT / name).read_text("utf-8")


def _make_rx(tmp_path: Path) -> Path:
    rx = tmp_path / "rx_demo"
    (rx / "tables").mkdir(parents=True)
    man = {
        "tool": "Lingshu (灵素)",
        "version": "0.19.4",
        "generated_at": "2026-12-30T10:00:00+08:00",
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
        "rank,herb,count,freq\n1,酸枣仁,20,0.667\n2,茯苓,15,0.5\n3,甘草,12,0.4\n", "utf-8"
    )
    (rx / "tables" / "rules.csv").write_text(
        "rule,support,confidence,lift,count\n酸枣仁+茯苓 → 甘草,0.3,0.8,1.5,9\n", "utf-8"
    )
    return rx


def _make_np(tmp_path: Path) -> Path:
    np = tmp_path / "np_demo"
    (np / "tables").mkdir(parents=True)
    man = {
        "tool": "Lingshu (灵素)",
        "version": "0.19.4",
        "generated_at": "2026-12-30T10:01:00+08:00",
        "params": {"ob": 30, "dl": 0.18, "ppi_score": 400, "fdr": 0.05, "hub_method": "mcc",
                   "hub_top_n": 10, "disease_max_targets": 1200, "top_pathways": 20},
        "data_sources": [{"source": "SymMap v2.0", "retrieved_at": "2026-12-30", "note": "未执行 DL 筛选"}],
        "counts": {"n_compounds": 103, "n_target_genes": 50, "n_disease_targets": 19,
                   "n_shared": 14, "n_ppi_nodes": 15, "n_ppi_edges": 20, "n_modules": 1,
                   "n_go_sig": 10, "n_kegg_sig": 12, "n_reactome_sig": 0,
                   "n_ctp_nodes": 20, "n_ctp_edges": 30, "background_size": 20000},
        "evidence_summary": [{"level": "L2", "n": 3}],
    }
    (np / "run_manifest.json").write_text(json.dumps(man, ensure_ascii=False), "utf-8")
    (np / "tables" / "hub_genes.csv").write_text("rank,node\n1,STAT3\n2,AKT1\n", "utf-8")
    (np / "tables" / "kegg.csv").write_text(
        "id,description,significant,p_adjust\nhsa1,Pathways in cancer,True,0.001\nhsa2,TNF signaling pathway,True,0.002\n",
        "utf-8",
    )
    return np


def test_collect_facts_from_real_outputs(tmp_path):
    from lingshu.writing import collect_facts

    rx = _make_rx(tmp_path)
    np = _make_np(tmp_path)
    facts = collect_facts(np_dir=np, rx_dir=rx)
    assert len(facts) >= 20
    assert facts[0]["fact_id"] == "F001"
    by_metric = {f["指标"]: f for f in facts}
    assert by_metric["共同靶点数"]["数值"] == "14"
    assert "np_demo/run_manifest.json" == by_metric["共同靶点数"]["来源文件"]
    assert by_metric["共同靶点数"]["来源字段/定位"] == "counts.n_shared"
    assert by_metric["方剂数"]["数值"] == "30"
    assert "30" in by_metric["方剂数"]["数值"]
    assert "酸枣仁" in by_metric["高频药物前列"]["数值"]
    assert "STAT3" in by_metric["枢纽基因前列"]["数值"]
    assert by_metric["枢纽基因排序方法"]["数值"] == "mcc"
    # 所有 fact 都有唯一编号与来源
    assert len({f["fact_id"] for f in facts}) == len(facts)
    assert all(f["来源文件"] and f["来源字段/定位"] for f in facts)


def test_writing_pack_with_outline_and_example(tmp_path):
    from lingshu.manuscript import build_manuscript

    rx = _make_rx(tmp_path)
    outline = tmp_path / "我的大纲.md"
    outline.write_text("# 我的论文大纲\n\n## 1 引言\n- 背景待补文献\n## 2 结果\n- 主结果数字\n", "utf-8")
    example = tmp_path / "例文.md"
    example.write_text(
        "# 某方治疗失眠的网络药理学研究\n\n## 摘要\n这是例文摘要，不应被复制。\n\n## 方法\n### 网络药理学\n示例。\n\n## 结果\n示例。\n",
        "utf-8",
    )
    out = tmp_path / "manuscript"
    res = build_manuscript(
        rx_dir=rx, out_dir=out, title="测试题目",
        outline=outline, examples=[example], target_journal="测试期刊",
    )
    pack = Path(res["writing_pack_md"])
    assert pack.exists()
    assert res["writing_pack_docx"] and Path(res["writing_pack_docx"]).exists()
    text = pack.read_text("utf-8")
    # 作者大纲原文保留
    assert "我的论文大纲" in text and "背景待补文献" in text
    # 例文只留结构/标题/哈希，不复制正文
    assert "某方治疗失眠的网络药理学研究" in text
    assert "这是例文摘要，不应被复制" not in text
    assert "只学结构" in text and "不得编造" in text
    # 事实台账与对照表、文献核验
    facts_csv = Path(res["facts_csv"]).read_text("utf-8-sig")
    assert "fact_id" in facts_csv and "方剂数" in facts_csv and "30" in facts_csv
    assert "测试期刊" in text
    assert "事实引文对照表模板.csv" in [p.name for p in out.iterdir()]
    ref_csv = Path(res["references_check_csv"]).read_text("utf-8-sig")
    assert "内置方法学引用" in ref_csv and "请作者核对原文" in ref_csv
    # manifest 记录输入与输出
    manifest = json.loads((out / "manifest.json").read_text("utf-8"))
    assert manifest["inputs"]["outline"].endswith("我的大纲.md")
    assert manifest["n_facts"] >= 10
    assert manifest["outputs"]["writing_pack_md"].endswith("写作工作包.md")


def test_writing_pack_without_outline_or_examples_prompts(tmp_path):
    from lingshu.manuscript import build_manuscript

    rx = _make_rx(tmp_path)
    out = tmp_path / "m2"
    res = build_manuscript(rx_dir=rx, out_dir=out)
    text = Path(res["writing_pack_md"]).read_text("utf-8")
    assert "未提供大纲" in text
    assert "未提供参考例文" in text
    assert "默认建议采用 IMRaD" in text
    assert "不得编造" in text
    # 没有大纲/例文也能生成事实台账
    assert res["n_facts"] >= 10


def test_missing_outline_raises(tmp_path):
    from lingshu.manuscript import build_manuscript

    rx = _make_rx(tmp_path)
    try:
        build_manuscript(rx_dir=rx, out_dir=tmp_path / "m3", outline=tmp_path / "不存在.md")
    except FileNotFoundError as exc:
        assert "大纲" in str(exc)
    else:
        raise AssertionError("缺少大纲文件应报错")


def test_docs_and_cli_expose_writing_workflow():
    guide = _read("AI协作指南.md")
    for key in ("第 8 步", "论文写作专项", "事实台账.csv", "文献核验清单.csv",
                "事实引文对照表模板.csv", "模板 F", "模板 G", "不编造文献与引文"):
        assert key in guide, key
    manual = _read("使用说明.md")
    for key in ("3.4 论文写作工作包", "--outline", "--examples", "--target-journal",
                "事实台账.csv", "事实引文对照表模板.csv"):
        assert key in manual, key
    readme = _read("README.md")
    assert "--outline" in readme and "写作工作包" in readme
    skill = _read("SKILL.md")
    assert "论文写作工作包" in skill and "--outline" in skill and "事实台账.csv" in skill
    teach = _read("学习与教学指南.md")
    assert "路径 D" in teach and "事实台账.csv" in teach
    # CLI 参数真实存在
    from lingshu.cli import build_parser
    parser = build_parser()
    ns = parser.parse_args(["manuscript", "--rx", "rx", "--outline", "o.md", "--examples", "a.pdf", "--target-journal", "J"])
    assert ns.outline == "o.md" and ns.examples == ["a.pdf"] and ns.target_journal == "J"


def test_dl_unscreened_not_listed_as_applied_threshold(tmp_path):
    from lingshu.writing import collect_facts

    np = _make_np(tmp_path)
    (np / "methods_zh.md").write_text(
        "按 OB ≥ 30% 筛选；该数据源不提供 DL 字段，未施加 DL 筛选。", "utf-8"
    )
    facts = collect_facts(np_dir=np)
    metrics = {f["指标"]: f for f in facts}
    assert "DL 筛选阈值" not in metrics
    assert "未施加 DL 筛选" in metrics["DL 筛选口径"]["数值"]
    assert "未施加 DL 筛选" in metrics["DL 筛选口径"]["备注"]
