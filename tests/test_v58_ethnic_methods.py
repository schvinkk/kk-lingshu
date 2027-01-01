"""v0.58.0：民族药投稿级方法学与伦理合规章节生成器。"""

from __future__ import annotations

import json

import pytest

from lingshu.ethnic_medicine import methods as M


def test_m1_four_major_systems_render():
    for sysname in ("tibetan", "mongolian", "uyghur", "dai"):
        doc = M.build(M.MethodsRequest(system=sysname, tk_holders="示例知识持有人"))
        assert "研究设计与体系归属" in doc.markdown
        assert "English version" in doc.markdown
        assert "2.9 AI-use statement" in doc.markdown
        assert any(k in doc.markdown for k in ("藏医", "蒙医", "维医", "傣医"))


def test_m2_placeholders_instead_of_fabrication():
    doc = M.build(M.MethodsRequest(system="tibetan", tk_holders="某藏医院藏医科"))
    assert "【待填：" in doc.markdown
    assert "待补清单" in doc.markdown
    for g in doc.gaps:
        assert g in doc.markdown


def test_m3_human_involved_without_ethics_blocks():
    doc = M.build(M.MethodsRequest(system="dai", involves_human=True, tk_holders="某傣医医院"))
    assert doc.ok is False
    assert any("伦理批号" in b for b in doc.blocks)


def test_m4_missing_tk_holders_blocks():
    doc = M.build(M.MethodsRequest(system="uyghur"))
    assert doc.ok is False
    assert any("传统知识持有人" in b for b in doc.blocks)


def test_m5_complete_input_passes():
    doc = M.build(M.MethodsRequest(
        system="tibetan", ethics_no="XZ-ETH-2027-001", involves_human=True,
        tk_holders="西藏某藏医院藏医科知识持有人（含署名方式）",
        tk_consent="PIC 文件 2 份", data_sources="《四部医典》藏文版（版本已核实）",
        software="TCMSP 2.3；Cytoscape 3.10.2", framework_note="rlung/mkhris_pa/bad_kan",
        translit_note="THL 简化转写", vocab_version="lingshu ethnic lib v0.58",
        stats="Mann-Whitney U；BH-FDR；α=0.05", data_availability="GitHub 仓库 + 附录 S1",
        benefit_sharing="成果共享与联合署名",
    ))
    assert doc.ok is True and not doc.blocks
    assert "XZ-ETH-2027-001" in doc.markdown


def test_m6_ai_statement_switch():
    with_ai = M.build(M.MethodsRequest(system="mongolian", tk_holders="x", ai_tools="灵素 Lingshu v0.58"))
    assert "灵素 Lingshu v0.58" in with_ai.markdown
    no_ai = M.build(M.MethodsRequest(system="mongolian", tk_holders="x"))
    assert "未使用生成式 AI" in no_ai.markdown


def test_m7_reporting_standard_by_study_type():
    clin = M.build(M.MethodsRequest(system="dai", tk_holders="x", study_type="clinical"))
    assert "CONSORT" in clin.markdown and "STROBE" in clin.markdown
    rev = M.build(M.MethodsRequest(system="dai", tk_holders="x", study_type="review"))
    assert "PRISMA 2020" in rev.markdown


def test_m8_save_stamps_watermark(tmp_path):
    doc = M.build(M.MethodsRequest(system="tibetan", tk_holders="某藏医院"))
    paths = M.save(doc, str(tmp_path))
    text = open(paths["md"], encoding="utf-8").read()
    assert "Schvinkk · ZFluentK" in text
    assert "非商业使用许可" in text


def test_m9_cli_methods(tmp_path, capsys):
    from lingshu import cli

    rc = cli.main(["ethnic", "methods", "--system", "dai", "--tk-holders", "某傣医医院傣医科",
                   "--lang", "en", "--out", str(tmp_path / "o"), "--json"])
    out = capsys.readouterr().out
    data = json.loads(out[out.index("{"):])
    assert rc == 0 and data["ok"] is True
    assert data["files"]["md"].endswith(".md")


def test_m10_cli_blocks_return_code(tmp_path):
    from lingshu import cli

    rc = cli.main(["ethnic", "methods", "--system", "uyghur", "--involves-human",
                   "--out", str(tmp_path / "o"), "--json"])
    assert rc == 2


def test_m11_ui_has_ethnic_methods_tab():
    from lingshu import ui

    page = ui.HTML_PAGE if hasattr(ui, "HTML_PAGE") else None
    if page is None:
        # 兼容：页面以常量或函数形式存在
        cands = [getattr(ui, n) for n in dir(ui) if isinstance(getattr(ui, n), str) and "panelETHNIC" in str(getattr(ui, n))]
        assert cands, "未找到内置页面模板"
        page = max(cands, key=len)
    assert "tabETHMETHOD" in page and "/api/ethnic-methods" in page
