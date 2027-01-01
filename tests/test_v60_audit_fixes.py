"""v0.60.0：圆桌复审后的修复回归（报告规范名称、可选字段、文档口径一致性）。"""

from __future__ import annotations

from pathlib import Path

from lingshu import methods as M

ROOT = Path(__file__).resolve().parents[1]


def test_v60_01_clinic_uses_verified_consort_chm_formula_guideline():
    out = M.build(M.MethodsRequest(domain="clinic", values={}))
    assert "CONSORT–CHM Formulas 2017" in out.markdown
    assert "STRIDE" not in out.markdown  # STRIDE 是安全威胁建模术语，不是中医报告规范


def test_v60_02_np_without_docking_has_no_docking_gaps():
    out = M.build(M.MethodsRequest(domain="np", values={"databases": "TCMSP 2.3"}))
    assert "本研究未进行分子对接验证，未报告任何结合能数值。" in out.markdown
    assert not any("对接" in g for g in out.gaps)
    assert out.gaps_optional == []


def test_v60_03_tcm_placeholder_country_names_no_en_duplicates():
    out = M.build(M.MethodsRequest(domain="np", values={}))
    assert all(not g.isascii() for g in out.gaps), out.gaps


def test_v60_04_optional_fields_go_to_optional_gap_list():
    out = M.build(M.MethodsRequest(domain="clinic", values={}))
    assert any("注册号" in g for g in out.gaps_optional)
    assert not any("注册号" in g for g in out.gaps)
    assert "【待填·可选】" in out.markdown
    assert out.ok is True


def test_v60_05_flora_conditional_lab_fields_are_optional():
    out = M.build(M.MethodsRequest(domain="flora", values={}))
    opt = " ".join(out.gaps_optional)
    assert "分子标记" in opt and "化学成分" in opt
    assert "分类学依据" in " ".join(out.gaps)


def test_v60_06_stale_rule_counts_are_fixed():
    for rel in ("docs/投稿前总检.md", "docs/论文反向核查.md"):
        txt = (ROOT / rel).read_text("utf-8")
        assert "14 类" not in txt, rel
    cli_py = (ROOT / "lingshu" / "cli.py").read_text("utf-8")
    assert "中文 14 类" not in cli_py and "中文 17 类" in cli_py
    rs = (ROOT / "lingshu" / "report_standards.py").read_text("utf-8")
    assert "16 类中文" not in rs


def test_v60_07_provenance_docstring_matches_actual_license():
    prov = (ROOT / "lingshu" / "provenance.py").read_text("utf-8")
    assert "PolyForm" not in prov
    assert "Lingshu Non-Commercial License 1.0" in prov
    from lingshu import licensing, provenance

    assert licensing.LICENSE_NAME == provenance.LICENSE_NAME


def test_v60_08_agents_md_lists_new_methods_commands():
    txt = (ROOT / "AGENTS.md").read_text("utf-8")
    assert "lingshu ethnic methods" in txt and "lingshu methods --domain" in txt
    nums = [ln.split(".", 1)[0] for ln in txt.split("## 当用户把仓库链接")[1].split("## 目录约定")[0].splitlines() if ln[:2].strip().rstrip(".").isdigit()]
    assert nums == [str(i) for i in range(1, len(nums) + 1)], nums


def test_v60_09_cli_json_has_gaps_optional(tmp_path, capsys):
    import json

    from lingshu import cli

    rc = cli.main(["methods", "--domain", "clinic", "--out", str(tmp_path / "o"), "--json"])
    out = capsys.readouterr().out
    data = json.loads(out[out.index("{"):])
    assert rc == 0 and "gaps_optional" in data and data["gaps_optional"]


def test_v60_10_ui_tab_count_claims_are_current():
    readme = (ROOT / "README.md").read_text("utf-8")
    assert "12 个页签" not in readme and "14 个页签" in readme
    doc = (ROOT / "docs" / "批量与界面.md").read_text("utf-8")
    assert "当前共 11 个" not in doc and "当前共 14 个" in doc
    skill = (ROOT / "SKILL.md").read_text("utf-8")
    assert "三个页签" not in skill.split("## 网页界面")[1].split("##")[0]
