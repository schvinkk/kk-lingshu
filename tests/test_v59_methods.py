"""v0.59.0：中医药主流研究类型的方法学与报告规范章节生成器。"""

from __future__ import annotations

import json

import pytest

from lingshu import methods as M


def _full_values(domain: str) -> dict:
    return {f.key: f"（示例）{f.cn}" for f in M.DOMAINS[domain].fields}


def test_v59_01_six_domains_exist():
    assert set(M.DOMAINS) == {"np", "rx", "clinic", "flora", "dock", "wet"}
    for d in M.DOMAINS.values():
        assert d.fields and d.sections and d.reporting_cn and d.reporting_en


def test_v59_02_all_domains_render_bilingual_without_crash():
    for key in M.DOMAINS:
        out = M.build(M.MethodsRequest(domain=key, values=_full_values(key), data_availability="GitHub 仓库"))
        assert out.ok is True, out.blocks
        assert "中文版" in out.markdown and "English version" in out.markdown
        assert "Data and code availability" in out.english
        assert "AI-use statement" in out.english


def test_v59_03_missing_fields_become_placeholders_and_gap_list():
    out = M.build(M.MethodsRequest(domain="np", values={"databases": "TCMSP 2.3"}))
    assert "TCMSP 2.3" in out.markdown
    assert "【待填：" in out.markdown
    assert "待补清单" in out.markdown
    assert any("PPI" in g for g in out.gaps)
    assert out.ok is True  # 缺字段只是待补，不是阻断


def test_v59_04_claim_dock_without_receptor_blocks():
    out = M.build(M.MethodsRequest(domain="np", claim_dock=True, values={}))
    assert out.ok is False
    assert any("分子对接" in b and "PDB" in b for b in out.blocks)


def test_v59_05_claim_dock_with_receptor_but_no_redock_blocks():
    out = M.build(M.MethodsRequest(domain="np", claim_dock=True,
                                   values={"docking_general": "PDB 3K8Q，分辨率 2.10 Å，AutoDock Vina 1.2.5",
                                           "redock": ""}))
    assert out.ok is False
    assert any("重对接" in b for b in out.blocks)


def test_v59_06_claim_dock_complete_passes():
    out = M.build(M.MethodsRequest(domain="np", claim_dock=True,
                                   values={"docking_general": "PDB 3K8Q，2.10 Å，Vina 1.2.5",
                                           "redock": "重对接 RMSD = 1.12 Å（≤ 2.0 Å 通过）"}))
    assert out.ok is True


def test_v59_07_involves_human_without_ethics_blocks():
    out = M.build(M.MethodsRequest(domain="clinic", involves_human=True, values={"design": "回顾性队列"}))
    assert out.ok is False
    assert any("伦理批件号" in b for b in out.blocks)


def test_v59_08_is_animal_without_ethics_blocks():
    out = M.build(M.MethodsRequest(domain="wet", is_animal=True, values={}))
    assert out.ok is False
    assert any("动物" in b for b in out.blocks)


def test_v59_09_claim_wet_without_validation_blocks():
    out = M.build(M.MethodsRequest(domain="wet", claim_wet=True, values={"model": "A549 细胞（STR 已鉴定）"}))
    assert out.ok is False
    assert any("方法学验证" in b for b in out.blocks)


def test_v59_10_ai_statement_switches():
    with_ai = M.build(M.MethodsRequest(domain="rx", ai_tools="灵素 Lingshu v0.59", values=_full_values("rx")))
    assert "灵素 Lingshu v0.59" in with_ai.markdown
    no_ai = M.build(M.MethodsRequest(domain="rx", values=_full_values("rx")))
    assert "未使用生成式 AI" in no_ai.markdown


def test_v59_11_reporting_standard_text():
    np_out = M.build(M.MethodsRequest(domain="np", values=_full_values("np"), ai_tools="x"))
    assert "PRISMA 2020" in np_out.markdown and "TRIPOD+AI" in np_out.markdown
    clinic_out = M.build(M.MethodsRequest(domain="clinic", values=_full_values("clinic")))
    assert "CONSORT 2010" in clinic_out.markdown and "CONSORT–CHM Formulas 2017" in clinic_out.markdown
    assert "STRIDE" not in clinic_out.markdown


def test_v59_12_save_stamps_provenance(tmp_path):
    out = M.build(M.MethodsRequest(domain="flora", values=_full_values("flora")))
    paths = M.save(out, str(tmp_path))
    text = open(paths["md"], encoding="utf-8").read()
    assert "Schvinkk · ZFluentK" in text and "非商业使用许可" in text


def test_v59_13_cli_set_and_return_codes(tmp_path, capsys):
    from lingshu import cli

    rc = cli.main(["methods", "--domain", "np", "--set", "databases=TCMSP 2.3", "--set", "species=人源",
                   "--out", str(tmp_path / "o"), "--json"])
    out = capsys.readouterr().out
    data = json.loads(out[out.index("{"):])
    assert rc == 0 and data["domain"] == "np"
    rc2 = cli.main(["methods", "--domain", "np", "--claim-dock", "--out", str(tmp_path / "o2"), "--json"])
    out2 = capsys.readouterr().out
    assert rc2 == 2 and json.loads(out2[out2.index("{"):])["blocks"]


def test_v59_14_cli_bad_set_format(tmp_path, capsys):
    from lingshu import cli

    rc = cli.main(["methods", "--domain", "np", "--set", "noequals", "--out", str(tmp_path / "o")])
    assert rc == 2
    assert "key=value" in capsys.readouterr().out


def test_v59_15_schema_and_ui_tab():
    s = M.schema("np")
    assert s["np"]["cn"] == "网络药理学" and len(s["np"]["fields"]) == len(M.DOMAINS["np"].fields)
    from lingshu import ui

    page = max((getattr(ui, n) for n in dir(ui) if isinstance(getattr(ui, n), str) and "panelETHNIC" in str(getattr(ui, n))), key=len)
    assert "tabMETHODS" in page and "/api/methods" in page and "loadMethodsSchema" in page
