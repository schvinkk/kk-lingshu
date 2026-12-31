"""v0.34.0：圆桌评审由固定模板升级为数据驱动（按实际检出问题分角色发言）。"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _f(rule, level, title, suggestion="改法"):
    return {"rule": rule, "level": level, "title": title, "detail": "d", "evidence": "",
            "location": "正文", "suggestion": suggestion}


def test_roundtable_roles_follow_actual_findings():
    from lingshu.papercheck.report import build_roundtable
    res = {"findings": [
        _f("网络拓扑自洽", "高", "平均度不自洽", "改为 8.63"),
        _f("编造模式（数列规律）", "中", "度值等差"),
        _f("术语规范", "低", "错别字"),
        _f("关联规则自洽", "高", "支持度不等", "重算"),
    ]}
    talks = {t["role"]: t for t in build_roundtable(res)}
    stat = talks["统计审稿人"]["points"]
    assert any("网络拓扑自洽" in p for p in stat) and any("关联规则自洽" in p for p in stat)
    assert not any("术语规范" in p for p in stat)
    honesty = talks["科研诚信审查员"]["points"]
    assert any("编造模式" in p for p in honesty) and not any("术语规范" in p for p in honesty)
    author = talks["作者/导师（用户视角）"]["points"]
    assert any("改为 8.63" in p for p in author) and any("重算" in p for p in author)
    assert any("共同边界" in r for r in talks)


def test_roundtable_empty_findings_says_pass():
    from lingshu.papercheck.report import build_roundtable
    talks = {t["role"]: t for t in build_roundtable({"findings": []})}
    assert "未检出内部一致性问题" in talks["作者/导师（用户视角）"]["points"][0]
    assert "未发现问题" in talks["统计审稿人"]["points"][0]


def test_reports_embed_roundtable_and_compare():
    src = (ROOT / "lingshu" / "papercheck" / "report.py").read_text(encoding="utf-8")
    assert "build_roundtable(res)" in src and src.count("build_roundtable(res)") >= 3
    assert "与裸 AI 的对比" in src and "共同边界" in src


def test_md_report_uses_data_driven_roundtable(tmp_path):
    from lingshu.papercheck import run_papercheck
    doc = tmp_path / "a.md"
    doc.write_text("# 研究\n\n构建了 8 个节点的网络，共 20 条边，平均度 8.75。\n", encoding="utf-8")
    res = run_papercheck(doc, out_dir=tmp_path / "out", docx=False)
    md = Path(res["files"]["md"]).read_text("utf-8")
    assert "### 统计审稿人" in md and "[高]" in md and "已改为" not in md
    html = Path(res["files"]["html"]).read_text("utf-8")
    assert "统计审稿人" in html and "共同边界" in html
