"""v0.13：科研流程与报告规范自检（checklist）测试。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from lingshu import checklist, wet
from lingshu.pipeline import run_rx


def _contract_csv(tmp_path: Path) -> Path:
    rows = [
        ("F001", "甘草海藻汤", "甘草", 6, "g", "炙", "使"),
        ("F001", "甘草海藻汤", "海藻", 10, "g", "", "佐"),
        ("F002", "当归补血汤", "黄芪", 30, "g", "", "君"),
        ("F002", "当归补血汤", "当归", 6, "g", "", "臣"),
        ("F003", "四君子汤", "云苓", 10, "g", "", "臣"),
        ("F003", "四君子汤", "双花", 10, "g", "", "佐"),
        ("F004", "四君子汤", "白术", 10, "g", "", "君"),
        ("F005", "六味汤", "熟地黄", 15, "g", "", "君"),
        ("F005", "六味汤", "山药", 12, "g", "", "臣"),
        ("F005", "六味汤", "山茱萸", 10, "g", "", "臣"),
    ]
    p = tmp_path / "rx.csv"
    pd.DataFrame(rows, columns=[
        "prescription_id", "prescription_name", "herb_name", "dose", "unit", "processing", "role",
    ]).to_csv(p, index=False, encoding="utf-8-sig")
    return p


def test_checklist_rx_normalized_all_ok(tmp_path: Path):
    rx_out = tmp_path / "rx"
    run_rx(_contract_csv(tmp_path), rx_out, normalize_terms=True, liang_grams=30)
    assert (rx_out / "normalization" / "normalization_summary.json").exists()
    dirs = checklist.discover(rx_out)
    assert dirs["rx"] == rx_out
    rows = checklist.run_checklist(dirs)
    by_item = {r["item"]: r for r in rows}
    assert by_item["术语规范化逐条留痕（原词→正名→炮制→剂量状态）"]["status"] == "ok"
    assert by_item["十八反/十九畏/马兜铃酸整方拦截审计"]["status"] == "ok"
    assert by_item["关联规则阈值与算法已记录（支持度/置信度/提升度）"]["status"] == "ok"
    assert by_item["改进互信息（MIE）药对关联度 + 核心药组 + 候选新方"]["status"] == "ok"
    assert by_item["候选新方/核心药组已标注为数据挖掘假说（非临床推荐）"]["status"] == "ok"
    # 独立 rx 目录不要求 manuscript，也不该标缺
    assert by_item["论文素材包（草稿 md/docx + BibTeX + 图表副本 + manifest）"]["status"] == "na"
    assert sum(1 for r in rows if r["status"] == "missing") == 0
    out = checklist.write_checklist(dirs, tmp_path / "check.md")
    txt = out.read_text("utf-8")
    assert "科研流程与报告规范自检" in txt and "处方数据与清洗" in txt and "接下来要补或要确认的" in txt
    # CLI JSON
    from lingshu.cli import main

    argv = sys.argv[:]
    try:
        sys.argv = ["lingshu", "--json", "checklist", "--rx", str(rx_out), "--out", str(tmp_path / "c2.md")]
        assert main() in (None, 0)
    finally:
        sys.argv = argv
    assert (tmp_path / "c2.md").exists()


def test_checklist_rx_without_normalization_flags_missing(tmp_path: Path):
    rx_out = tmp_path / "rx"
    run_rx(_contract_csv(tmp_path), rx_out, normalize_terms=False)
    dirs = checklist.discover(rx_out)
    rows = checklist.run_checklist(dirs)
    by_item = {r["item"]: r for r in rows}
    assert by_item["术语规范化逐条留痕（原词→正名→炮制→剂量状态）"]["status"] == "missing"
    assert "normalize-terms" in by_item["术语规范化逐条留痕（原词→正名→炮制→剂量状态）"]["note"]
    assert by_item["十八反/十九畏/马兜铃酸整方拦截审计"]["status"] == "missing"


def test_checklist_wet_audit_and_unreviewed_outlier(tmp_path: Path):
    cal = tmp_path / "cal.csv"
    pd.DataFrame({"concentration": [1, 2, 5, 10, 20], "response": [102, 204, 498, 1005, 1998]}).to_csv(
        cal, index=False, encoding="utf-8-sig")
    prec = tmp_path / "prec.csv"
    rows = []
    for c, base in [(10, 1000.0), (50, 5000.0)]:
        for day, f in [("D1", 1.0), ("D2", 1.01)]:
            for v in [base * f, base * f * 1.005, base * f * 0.995]:
                rows.append({"concentration": c, "day": day, "measured": v})
    rows[-1]["measured"] = 6500.0
    pd.DataFrame(rows).to_csv(prec, index=False, encoding="utf-8-sig")
    proj = tmp_path / "wet"
    wet.run_validation(proj, calibration=cal, precision=prec)
    dirs = checklist.discover(proj)
    assert dirs["wet"] == proj
    by_item1 = {r["item"]: r for r in checklist.run_checklist(dirs)}
    assert by_item1["原始数据只读留痕（SHA-256 副本 + 追加式审计日志）"]["status"] == "ok"
    assert by_item1["方法学验证报告（线性/LOD/LOQ、精密度、回收率）"]["status"] == "ok"
    assert by_item1["异常值候选已逐条人工审核（keep/exclude + 理由）"]["status"] == "manual"
    wet.review_outlier(proj, "O001", "exclude", "进样瓶破损，复测替代", reviewer="张三")
    by_item2 = {r["item"]: r for r in checklist.run_checklist(dirs)}
    assert by_item2["异常值候选已逐条人工审核（keep/exclude + 理由）"]["status"] == "ok"


def test_checklist_np_manifest_checks(tmp_path: Path):
    """构造最小 np 目录（不联网）：验证 manifest/表字段检查逻辑。"""
    np_dir = tmp_path / "np"
    (np_dir / "tables").mkdir(parents=True)
    (np_dir / "cytoscape").mkdir()
    (np_dir / "cytoscape" / "ppi.sif").write_text("A pp B\n", "utf-8")
    man = {
        "tool": "lingshu v0.13.0", "command": "lingshu np run", "params": {"ob": 30, "dl": 0.18, "ppi_score": 400, "fdr": 0.05},
        "counts": {"n_compounds": 10, "n_shared": 5, "n_ctp_nodes": 3, "n_ctp_edges": 2},
        "data_sources": [{"name": "STRING", "url": "https://string-db.org", "retrieved_at": "2026-12-30"}],
        "output_sha256": {"a": "b"},
    }
    (np_dir / "run_manifest.json").write_text(json.dumps(man, ensure_ascii=False), "utf-8")
    pd.DataFrame({"term": ["x"], "background_size": [20000], "qvalue": [0.01]}).to_csv(
        np_dir / "tables" / "kegg.csv", index=False)
    cols = ["degree", "betweenness", "bottleneck", "closeness", "clustering", "eccentricity",
            "radiality", "stress", "mcc", "mnc", "dmnc", "epc", "method"]
    pd.DataFrame([{c: 1 for c in cols}]).to_csv(np_dir / "tables" / "hub_genes.csv", index=False)
    pd.DataFrame({"node": ["a"]}).to_csv(np_dir / "tables" / "ctp_nodes.csv", index=False)
    pd.DataFrame({"source": ["a"], "target": ["b"]}).to_csv(np_dir / "tables" / "ctp_edges.csv", index=False)
    (np_dir / "合规自检.md").write_text("# 合规自检\n", "utf-8")
    rows = {r["item"]: r for r in checklist.run_checklist(checklist.discover(np_dir))}
    assert rows["运行参数快照完整（OB/DL/PPI 置信度/FDR）"]["status"] == "ok"
    assert rows["数据来源可追溯（库名 + URL + 检索日期）"]["status"] == "ok"
    assert rows["富集背景集显式 + 多重校正列"]["status"] == "ok"
    assert rows["核心靶点拓扑指标与选择依据（cytoHubba 12 项 + 方法）"]["status"] == "ok"
    assert rows["成分-靶点-通路网络可回溯（节点表 + 边表）"]["status"] == "ok"
    assert rows["Cytoscape 交换文件（便于复核/出图）"]["status"] == "ok"
    assert rows["SCM 0061—2021 合规自检表"]["status"] == "ok"
    # 缺敏感性分析应明确标缺
    assert rows["参数敏感性分析（SCM 0061—2021 B3.4.2）"]["status"] == "missing"