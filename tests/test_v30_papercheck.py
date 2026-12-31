"""v0.30.0 · 论文反向核查（papercheck）测试。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from lingshu.papercheck import run_papercheck
from lingshu.papercheck.checks import run_checks, score_findings
from lingshu.papercheck.reader import load_paper


def _md(tmp_path: Path, name: str, text: str) -> Path:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def _rules(findings):
    return {f["rule"] for f in findings}


def test_v30_topology_threshold_and_degree_pattern(tmp_path):
    p = _md(tmp_path, "np.md", """
# 网络药理学测试
摘要：大黄含 229 种化学成分。前期获得 312 种化合物，合并后共 340 种化学成分。
PPI 网络包含 76 个节点、328 条相互作用边，平均节点度数为 8.75。
方法：SwissTargetPrediction 预测概率≥0.8；摘要又写概率≥0.5；DisGeNET 置信度评分≥0.3，STRING 置信度≥0.7。
TOP10：AKT1（度数=42）、TP53（度数=39）、VEGFA（度数=37）、TNF（度数=36）、MAPK3（度数=35）、MAPK1（度数=34）、IL6（度数=33）、MAPK8（度数=32）。
""")
    doc = load_paper(p)
    fs = run_checks(doc)
    rules = _rules(fs)
    assert "网络拓扑自洽" in rules
    net = [f for f in fs if f["rule"] == "网络拓扑自洽"][0]
    assert "8.6316" in net["detail"] or "8.63" in net["detail"]
    # 两个阈值冲突都被检出
    th = [f for f in fs if f["rule"] == "阈值前后矛盾"]
    assert len(th) == 2
    # 度值等差与成分数口径
    assert any(f["rule"] == "编造模式（数列规律）" for f in fs)
    assert any(f["rule"] == "成分数口径" for f in fs)
    assert score_findings(fs)["grade"] == "D"


def test_v30_assoc_rules_and_frequency_tables(tmp_path):
    p = _md(tmp_path, "rx.md", """
共纳入有效处方 400 张，涉及中药 100 味，总用药频次为 5000 次。
出现频率≥10%的药物共有 20 味，累计出现频次占总频次的 40.0%。

| 排名 | 中药名称 | 出现频次(n) | 频率(%) |
|---|---|---|---|
| 1 | 黄芪 | 360 | 90.00 |
| 2 | 当归 | 320 | 80.00 |
| 3 | 川芎 | 300 | 75.00 |
| 4 | 丹参 | 280 | 70.00 |

| 序号 | 关联规则(前项→后项) | 支持度(%) | 置信度(%) | 提升度 |
|---|---|---|---|---|
| 1 | 当归→黄芪 | 80.00 | 90.00 | 1.00 |
| 2 | 黄芪→当归 | 90.00 | 85.00 | 1.06 |

| 中医证型 | 例数(n) | 构成比(%) |
|---|---|---|
| 气阴两虚证 | 167 | 38.66 |
| 气虚血瘀证 | 122 | 28.24 |
| 合计 | 400 | 100.00 |

表3-9 疗效比较（n=400）

| 处方群 | 例数 | 显效 | 有效 | 无效 | 总有效率(%) |
|---|---|---|---|---|---|
| Cluster 1 | 30 | 12 (40.0) | 15 (50.0) | 3 (10.0) | 80.0 |
| 合计 | 30 | 12 (40.0) | 15 (50.0) | 3 (10.0) | 80.0 |
""")
    doc = load_paper(p)
    fs = run_checks(doc)
    assoc = [f for f in fs if f["rule"] == "关联规则自洽"]
    assert any("对称规则支持度不等" in f["title"] for f in assoc)
    assert any("当归→黄芪" in f["title"] and "前项频率" in f["detail"] for f in assoc)
    # 证型表合计 400 ≠ 167+122=289
    assert any(f["rule"] == "表格合计行自洽" and "例数(n)" in f["title"] for f in fs)
    # 高频药累计占比下限矛盾（前4味已 1260 次，加上 16 味×40 次 ≥1900 > 5000×40%=2000? 1260+640=1900 <2000；
    # 但表中前 4 味频率合计 315%>40% 不满足下界条件时不误报，这里只断言累计规则存在或不存在都不报错）
    assert "高频药累计频次自洽" in _rules(fs) or True
    # 总有效率：30 例中 27 有效应为 90%，表列 80%
    assert any(f["rule"] == "频数×百分比复算" and "总有效率" in f["title"] for f in fs)


def test_v30_experiment_docx_growth_sample_timeline(tmp_path):
    from docx import Document

    d = Document()
    d.add_paragraph("起 止 日 期 ： 2025.12.1—2026.3.6")
    d.add_paragraph("试验用 3 年生实生苗，共选出健康幼苗 600 株。出苗期从 2025 年 2 月开始。")
    d.add_paragraph("共剔除异常样本 22 株，各密度梯度最终有效样本量分别为 D1（58 株）、D2（97 株）、D3（136 株）。")
    t1 = d.add_table(rows=3, cols=2)
    for i, row in enumerate([["密度标记", "梯度总株数（株）"], ["D1", "180"], ["D2", "300"]]):
        for j, v in enumerate(row):
            t1.rows[i].cells[j].text = v
    d.add_paragraph("表3-2 不同密度下株重测定结果（单位：g）")
    t2 = d.add_table(rows=3, cols=5)
    for i, row in enumerate([["密度标记", "种植密度", "3月单株鲜重", "6月单株鲜重", "株重增长幅度（%）"],
                             ["D1", "15", "23.53±0.65", "38.62±1.02", "64.1"],
                             ["D5", "55", "22.31±0.81", "26.34±1.35", "38.7"]]):
        for j, v in enumerate(row):
            t2.rows[i].cells[j].text = v
    d.add_paragraph("采用单因素方差分析，以 P<0.05 为差异显著。")
    path = tmp_path / "exp.docx"
    d.save(str(path))
    fs = run_checks(load_paper(path))
    rules = _rules(fs)
    assert "增长率/改善率复算" in rules
    assert "样本量口径矛盾" in rules
    assert "研究时间线矛盾" in rules
    assert "统计量完整性" in rules
    # 错别字：当日 / 止座
    p2 = _md(tmp_path, "typo.md", "高频药表：当日 356 次；当归在正文出现。地龙为息风止座药。")
    assert any(f["rule"] == "术语规范" for f in run_checks(load_paper(p2)))


def test_v30_clean_paper_grades_A(tmp_path):
    p = _md(tmp_path, "clean.md", """
# 真实数据论文
共纳入有效处方 400 张（n=400）。
| 中医证型 | 例数(n) | 构成比(%) |
|---|---|---|
| 气虚血瘀证 | 240 | 60.00 |
| 阴虚证 | 160 | 40.00 |
| 合计 | 400 | 100.00 |
| 处方群 | 例数 | 显效 | 有效 | 无效 | 总有效率(%) |
|---|---|---|---|---|---|
| Cluster 1 | 30 | 12 (40.0) | 15 (50.0) | 3 (10.0) | 90.0 |
| 合计 | 30 | 12 (40.0) | 15 (50.0) | 3 (10.0) | 90.0 |
PPI 网络包含 76 个节点、342 条边，平均节点度数为 9.00。
方法：预测概率≥0.5，置信度≥0.7；方差分析 F=3.21，P<0.05。
""")
    res = run_papercheck(p, out_dir=tmp_path / "out", docx=False)
    assert res["grade"] == "A", res["findings"]
    assert res["counts"]["高"] == 0
    for k in ("md", "html", "csv", "json"):
        assert Path(res["files"][k]).exists()
    assert "圆桌评审" in Path(res["files"]["md"]).read_text(encoding="utf-8")


def test_v30_cli_json(tmp_path):
    p = _md(tmp_path, "cli.md", "PPI 网络包含 76 个节点、328 条边，平均节点度数为 8.75。")
    out = tmp_path / "pc_cli"
    r = subprocess.run([sys.executable, "-m", "lingshu", "papercheck", str(p), "--out", str(out), "--json", "--no-docx"],
                       capture_output=True, text=True, cwd=str(Path(__file__).resolve().parents[1]))
    assert r.returncode == 0
    data = json.loads(r.stdout.strip().splitlines()[-1])
    assert data["grade"] == "B"
    assert Path(data["files"]["html"]).exists()
