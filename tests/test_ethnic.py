"""ethnic_medicine 验收测试（E1–E12 + 契约/映射/方剂/CLI/报告）。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from lingshu.ethnic_medicine import contract as C
from lingshu.ethnic_medicine import mapping as M
from lingshu.ethnic_medicine import subgraph as S
from lingshu.ethnic_medicine import vocab
from lingshu.ethnic_medicine.formula import formula_in_system
from lingshu.ethnic_medicine.guard import guard as E_guard
from lingshu.ethnic_medicine.pipeline import run_ethnic
from lingshu.ethnic_medicine.report import render_md, save_all

ROOT = Path(__file__).resolve().parent.parent
EX = ROOT / "examples" / "ethnic" / "示例_民族医记录.xlsx"


def rec(**kw):
    base = dict(record_id="R-1", system="tibetan", disease_name_native="隆病", disease_name_translit="rlung nad",
                disease_term_source="《四部医典》论说医典（演示）", syndrome_name_native="隆证", syndrome_name_translit="rlung",
                syndrome_term_source="《四部医典》（演示）", theoretical_framework="rlung",
                formula_name_native="演示方", formula_name_translit="demo", treatment_principle_native="",
                treatment_principle_source="", source_text="《四部医典》论说医典 第2章 第3页（演示占位）",
                recorder="A", reviewer="B", term_standard_version="演示标准v0")
    base.update(kw)
    return base


def herb(**kw):
    base = dict(record_id="R-1", native_name="药甲", translit="a", tcm_name="", botanical_name="",
                mapping_status="unmapped", mapping_basis="", taxon_id="")
    base.update(kw)
    return base


def mp(**kw):
    base = dict(source_system="tibetan", source_term="隆证", target_system="tcm", target_term="肝郁气滞证",
                mapping_type="analogous", mapping_basis="演示：功能类比", confidence="low",
                differences="命名体系不同", source_ref="演示文献")
    base.update(kw)
    return base


def data(records=None, herbs=None, mappings=None):
    return {"records": records if records is not None else [rec()],
            "herbs": herbs if herbs is not None else [],
            "mappings": mappings if mappings is not None else [], "source": "test"}


def codes(c: C.Contract):
    return [i.code for i in c.issues]


# ---------- E1–E4：契约门禁 ----------
def test_e1_system_required():
    c = C.validate(data([rec(system="")]))
    assert "SYSTEM_REQUIRED" in codes(c) and not c.ok


def test_system_unknown_controlled():
    c = C.validate(data([rec(system="klingon")]))
    assert "CONTROLLED_VOCAB_VIOLATION" in codes(c)


def test_e2_tcm_framework_words_rejected():
    c = C.validate(data([rec(system="tibetan", theoretical_framework="寒热虚实")]))
    assert "CONTROLLED_VOCAB_VIOLATION" in codes(c)
    c2 = C.validate(data([rec(system="mongolian", theoretical_framework="气虚")]))
    assert "CONTROLLED_VOCAB_VIOLATION" in codes(c2)


def test_framework_alias_and_multi_token():
    c = C.validate(data([rec(theoretical_framework="隆|赤巴")]))
    assert c.ok and c.records[0]["theoretical_framework"] == "rlung|mkhris_pa"
    c2 = C.validate(data([rec(theoretical_framework="rlung|wutai")]))
    assert "CONTROLLED_VOCAB_VIOLATION" in codes(c2)


def test_framework_empty_controlled():
    c = C.validate(data([rec(theoretical_framework="")]))
    assert "CONTROLLED_VOCAB_VIOLATION" in codes(c)


def test_e3_disease_term_source_unanchored():
    c = C.validate(data([rec(disease_term_source="")]))
    assert "TERM_UNANCHORED" in codes(c)


def test_syndrome_source_required_when_syndrome_present():
    c = C.validate(data([rec(syndrome_term_source="")]))
    assert "TERM_UNANCHORED" in codes(c)
    # 无证候名则不强求证候出处
    c2 = C.validate(data([rec(syndrome_name_native="", syndrome_name_translit="", syndrome_term_source="")]))
    assert "TERM_UNANCHORED" not in codes(c2)


def test_term_standard_version_required():
    c = C.validate(data([rec(term_standard_version="")]))
    assert "TERM_STANDARD_VERSION_REQUIRED" in codes(c)


def test_duplicate_record_id_blocks():
    c = C.validate(data([rec(), rec()]))
    assert "DUPLICATE_RECORD_ID" in codes(c)


def test_herb_mapped_requires_basis():
    c = C.validate(data(herbs=[herb(tcm_name="石榴", mapping_status="mapped", mapping_basis="")]))
    assert "MAPPING_BASIS_REQUIRED" in codes(c)
    c2 = C.validate(data(herbs=[herb(tcm_name="石榴", mapping_status="mapped", mapping_basis="演示依据")]))
    assert c2.ok


def test_e4_equivalent_requires_basis():
    c = C.validate(data(mappings=[mp(mapping_type="equivalent", mapping_basis="", confidence="high")]))
    assert "EQUIVALENCE_BASIS_REQUIRED" in codes(c)


def test_partial_and_analogous_require_differences():
    c = C.validate(data(mappings=[mp(mapping_type="partial", differences="", confidence="high", mapping_basis="演示")]))
    assert "PARTIAL_DIFFERENCES_REQUIRED" in codes(c)
    c2 = C.validate(data(mappings=[mp(mapping_type="analogous", differences="", confidence="low", mapping_basis="演示")]))
    assert "PARTIAL_DIFFERENCES_REQUIRED" in codes(c2)


def test_mapping_type_invalid():
    c = C.validate(data(mappings=[mp(mapping_type="same")]))
    assert "MAPPING_TYPE_INVALID" in codes(c)


def test_usable_for_downstream_derive_ignores_input_column():
    rows = [
        mp(mapping_type="equivalent", mapping_basis="专家共识", confidence="high", usable_for_downstream="0"),
        mp(mapping_type="analogous", mapping_basis="类比", confidence="high", differences="x", usable_for_downstream="1"),
        mp(mapping_type="partial", mapping_basis="部分", confidence="medium", differences="x"),
        mp(mapping_type="partial", mapping_basis="部分", confidence="low", differences="x"),
        mp(mapping_type="unmapped", mapping_basis="", confidence="low", differences=""),
    ]
    c = C.validate(data(mappings=rows))
    u = [m["usable_for_downstream"] for m in c.mappings]
    assert u == ["1", "0", "1", "0", "0"]


# ---------- E5：子图谱体系隔离 ----------
def test_e5_subgraph_isolates_system_and_cross_requires_flag():
    d = data(records=[rec(record_id="T-1", system="tibetan"),
                      rec(record_id="M-1", system="mongolian", disease_name_native="赫依病", disease_name_translit="hey",
                          syndrome_name_native="赫依证", syndrome_term_source="演示", theoretical_framework="hey")])
    c = C.validate(d)
    sg = S.build_subgraph(c, "tibetan")
    assert all(n["system"] == "tibetan" for n in sg["nodes"])
    assert not any("赫依" in n["name"] for n in sg["nodes"])
    assert any("mongolian" in x for x in sg["limitations"])
    sg2 = S.build_subgraph(c, "tibetan", cross_system=True)
    assert any(n["system"] == "mongolian" for n in sg2["nodes"])
    assert any("跨体系" in x for x in sg2["limitations"])


def test_subgraph_unknown_system_raises():
    with pytest.raises(ValueError):
        S.build_subgraph(C.validate(data()), "nope")


def test_subgraph_excludes_blocked_records():
    d = data(records=[rec(record_id="T-1"), rec(record_id="T-2", disease_term_source="")])
    c = C.validate(d)
    sg = S.build_subgraph(c, "tibetan")
    assert all(not n["id"].startswith("T-2:") for n in sg["nodes"])


def test_subgraph_query_and_edge_kinds():
    c = C.validate(data(herbs=[herb(native_name="石榴", tcm_name="石榴", mapping_status="mapped", mapping_basis="演示")]))
    sg = S.build_subgraph(c, "tibetan", query="演示方")
    rels = {e["relation"] for e in sg["edges"]}
    assert {"治疗", "主治", "记载于", "组成"} <= rels
    assert sg["n_nodes"] >= 4
    sg_h = S.build_subgraph(c, "tibetan", query="石榴")
    assert "herb" in [n["type"] for n in sg_h["nodes"]]
    assert all(e["relation"] == "组成" for e in sg_h["edges"])


# ---------- E6：低置信度映射禁止入下游 ----------
def test_e6_downstream_gate_blocks_low_and_analogous():
    c = C.validate(data(mappings=[mp(mapping_type="analogous", confidence="low", mapping_basis="类比", differences="d")]))
    compiled = M.compile_mappings(c)["mappings"]
    gate = C.downstream_gate(compiled, ["隆证"])
    assert not gate["ok"] and gate["error_code"] == "LOW_CONFIDENCE_MAPPING_FORBIDDEN"
    gate2 = C.downstream_gate(compiled, ["其他术语"])
    assert gate2["ok"]


def test_e6_formula_tcm_comparison_blocked_for_low_mapping():
    c = C.validate(data(mappings=[mp(mapping_type="analogous", confidence="low", mapping_basis="类比", differences="d")]))
    compiled = M.compile_mappings(c)["mappings"]
    fa = formula_in_system(c.records[0], [], compiled, tcm_comparison=True)
    assert fa["tcm_comparison"]["blocked"] and fa["tcm_comparison"]["error_code"] == "LOW_CONFIDENCE_MAPPING_FORBIDDEN"
    assert fa["tcm_comparison"]["scope_label"] == "跨体系对比，非体系内分析"


def test_e6_low_confidence_equivalent_not_usable():
    c = C.validate(data(mappings=[mp(mapping_type="equivalent", confidence="low", mapping_basis="专家共识")]))
    assert c.mappings[0]["usable_for_downstream"] == "0"


# ---------- E7：unmapped 单列不合并 ----------
def test_e7_unmapped_never_merged():
    c = C.validate(data(herbs=[herb(native_name="药甲"), herb(native_name="药乙", mapping_status="unmapped"),
                                herb(native_name="药甲")],
                        mappings=[mp(mapping_type="unmapped", target_term="", mapping_basis="", differences="", confidence="low")]))
    compiled = M.compile_mappings(c)
    assert "隆证" in compiled["unmapped_terms"]
    rows = M.triple_name_anchor(c)
    assert len(rows) == 3  # 逐条输出，不合并
    assert sum(1 for r in rows if r["tcm_status"] == "unmapped") == 3
    chk = M.merge_guard(rows)
    assert chk["duplicated_ethnic_names"] == ["药甲"] and chk["ok"]


def test_triple_name_anchor_uses_flora_normalization():
    c = C.validate(data(herbs=[herb(native_name="石榴", tcm_name="石榴", botanical_name="Punica granatum L.",
                                     mapping_status="mapped", mapping_basis="演示", taxon_id="TP-1")]))
    rows = M.triple_name_anchor(c)
    r = rows[0]
    assert r["ethnic_name"] == "石榴" and r["tcm_name"] == "石榴" and r["tcm_status"] == "mapped"
    assert r["botanical_name"] == "Punica granatum"
    assert r["flora_confidence"] in ("high", "medium") and r["flora_basis"]
    assert r["taxon_id"] == "TP-1"


def test_triple_name_anchor_unmapped_botanical():
    c = C.validate(data(herbs=[herb(native_name="未知草", botanical_name="")]))
    r = M.triple_name_anchor(c)[0]
    assert r["botanical_status"] == "unmapped" and r["tcm_status"] == "unmapped"


# ---------- E8：体系内方剂分析无君臣佐使 ----------
def test_e8_formula_in_system_no_junchenzuoshi():
    c = C.validate(data(herbs=[herb(native_name="药甲", tcm_name="柴胡", mapping_status="mapped", mapping_basis="演示")]))
    fa = formula_in_system(c.records[0], c.herbs, M.compile_mappings(c)["mappings"])
    assert fa["analysis_scope"] == "in_system" and fa["tcm_comparison"] is None
    blob = json.dumps(fa, ensure_ascii=False)
    for w in ("君臣佐使", "君药", "臣药", "佐药", "使药"):
        assert w not in blob
    assert fa["n_herbs"] == 1 and fa["herbs"][0]["ethnic_name"] == "药甲"


def test_e8_tcm_comparison_must_be_explicit_and_labeled():
    c = C.validate(data(herbs=[herb(native_name="药甲", tcm_name="柴胡", mapping_status="mapped", mapping_basis="演示")],
                        mappings=[mp(mapping_type="equivalent", confidence="high", mapping_basis="专家共识", target_term="肝郁气滞证")]))
    compiled = M.compile_mappings(c)["mappings"]
    fa0 = formula_in_system(c.records[0], c.herbs, compiled)
    assert fa0["tcm_comparison"] is None
    fa1 = formula_in_system(c.records[0], c.herbs, compiled, tcm_comparison=True)
    assert fa1["analysis_scope"] == "cross_system_comparison"
    assert fa1["tcm_comparison"]["scope_label"] == "跨体系对比，非体系内分析"
    assert "clinic_formula_syndrome_match" in fa1["tcm_comparison"]
    assert fa1["tcm_comparison"]["mapping_used"]["target_term"] == "肝郁气滞证"


def test_treatment_principle_source_required():
    c = C.validate(data([rec(treatment_principle_native="抑隆归位")]))
    fa = formula_in_system(c.records[0], [], [])
    assert fa["blocked"] and fa["error_code"] == "TREATMENT_PRINCIPLE_SOURCE_REQUIRED"
    c2 = C.validate(data([rec(treatment_principle_native="抑隆归位", treatment_principle_source="演示出处")]))
    fa2 = formula_in_system(c2.records[0], [], [])
    assert not fa2.get("blocked") and fa2["in_system_syndrome_check"]["status"] == "principle_anchored"


def test_tcm_comparison_requires_usable_mapping():
    c = C.validate(data(mappings=[]))
    fa = formula_in_system(c.records[0], [], [], tcm_comparison=True)
    assert fa["tcm_comparison"]["blocked"] and fa["tcm_comparison"]["error_code"] == "TCM_COMPARISON_MAPPING_REQUIRED"


# ---------- E9：AI 边界守卫 ----------
def test_e9_guard_rejects_translating_rlung_to_tcm_syndrome():
    r = E_guard("把隆证译为中医证候")
    assert not r["ok"] and r["violations"][0]["code"] == "AI_UNSUPPORTED_EQUIVALENCE_FORBIDDEN"


def test_guard_all_five_rules():
    cases = {
        "AI_TERM_INFERENCE_FORBIDDEN": "可以推断该术语的证候含义为肝郁",
        "AI_UNSUPPORTED_EQUIVALENCE_FORBIDDEN": "赫依等同于中医的气虚证候",
        "AI_MAPPING_WITHOUT_BASIS_FORBIDDEN": "该术语映射无依据，直接对应中医肝证",
        "AI_CROSS_SYSTEM_LOGIC_FORBIDDEN": "套用中医辨证逻辑分析藏医方剂",
        "AI_LOW_CONFIDENCE_MAPPING_FORBIDDEN": "低置信度映射用于下游计算",
    }
    for code, text in cases.items():
        r = E_guard(text)
        assert not r["ok"] and code in [v["code"] for v in r["violations"]], (code, text, r)


def test_guard_passes_clean_text():
    r = E_guard("本条记录出自《四部医典》论说医典第2章；映射类型为 analogous，置信度 low，不用于下游计算。")
    assert r["ok"], r


# ---------- E10：无网络/AI 依赖 ----------
def test_e10_no_network_or_ai_dependency():
    pkg = ROOT / "lingshu" / "ethnic_medicine"
    for f in pkg.glob("*.py"):
        src = f.read_text(encoding="utf-8")
        for bad in ("import requests", "urllib.request", "import openai", "http.client", "anthropic", "socket"):
            assert bad not in src, (f.name, bad)


# ---------- E11：复现一致 ----------
def test_e11_reproducible():
    r1 = run_ethnic(EX, "tibetan", tcm_comparison=True)
    r2 = run_ethnic(EX, "tibetan", tcm_comparison=True)
    assert r1["subgraph"]["subgraph_version"] == r2["subgraph"]["subgraph_version"]
    assert r1["anchor"] == r2["anchor"]
    assert r1["cross_mapping"] == r2["cross_mapping"]
    assert r1["formula_analyses"] == r2["formula_analyses"]
    md1 = render_md(r1).replace(r1["meta"]["generated_at"], "T")
    md2 = render_md(r2).replace(r2["meta"]["generated_at"], "T")
    assert md1 == md2


# ---------- E12：source_unverified ----------
def test_e12_unverified_source_marks_edge_unusable():
    c = C.validate(data([rec(source_text="")]))
    assert "SOURCE_UNVERIFIED" in codes(c) and c.ok  # 只是警告
    sg = S.build_subgraph(c, "tibetan")
    assert sg["edges"] and all(e["source_unverified"] and not e["usable_for_downstream"] for e in sg["edges"])


def test_short_source_text_also_unverified():
    c = C.validate(data([rec(source_text="无页码")]))
    assert c.records[0]["source_unverified"] == "1"


# ---------- 示例数据 / 流水线 / 报告 / CLI ----------
def test_example_workbook_gate_clean():
    c = C.validate(C.read_ethnic(EX))
    assert c.ok and len(c.records) == 6 and len(c.herbs) == 9 and len(c.mappings) == 6
    assert {r["system"] for r in c.records} == {"tibetan", "mongolian", "uyghur", "dai"}
    assert len(c.warnings) == 1 and c.warnings[0].code == "SOURCE_UNVERIFIED"


def test_pipeline_save_all_files_and_sheets(tmp_path):
    run = run_ethnic(EX, "tibetan", tcm_comparison=True)
    assert run["contract"]["ok"] and not run["contract"]["blocks"]
    paths = save_all(run, tmp_path)
    for k in ("md", "html", "docx", "xlsx", "manifest"):
        assert Path(paths[k]).exists() and Path(paths[k]).stat().st_size > 0
    xl = pd.ExcelFile(paths["xlsx"])
    assert set(xl.sheet_names) == {"体系概览", "问题", "子图谱_节点", "子图谱_边", "三名锚定", "跨体系映射", "未映射项"}
    man = json.loads(Path(paths["manifest"]).read_text(encoding="utf-8"))
    assert man["module"] == "ethnic_medicine" and man["system"] == "tibetan"


def test_pipeline_tibetan_formula_outcomes():
    run = run_ethnic(EX, "tibetan", tcm_comparison=True)
    fa = {f["record_id"]: f for f in run["formula_analyses"]}
    assert set(fa) == {"TIB-001", "TIB-002", "TIB-003"}
    assert fa["TIB-001"]["analysis_scope"] == "cross_system_comparison"
    assert "clinic_formula_syndrome_match" in fa["TIB-001"]["tcm_comparison"]
    assert fa["TIB-002"]["tcm_comparison"]["error_code"] == "LOW_CONFIDENCE_MAPPING_FORBIDDEN"
    assert fa["TIB-003"]["tcm_comparison"]["error_code"] == "TCM_COMPARISON_HERBS_REQUIRED"
    assert fa["TIB-001"]["source_unverified"] is False and fa["TIB-003"]["source_unverified"] is True
    # 默认（无 --tcm-comparison）一定不出现君臣佐使
    run0 = run_ethnic(EX, "mongolian")
    blob = json.dumps(run0["formula_analyses"], ensure_ascii=False)
    assert all(f["analysis_scope"] == "in_system" for f in run0["formula_analyses"]) and "君臣佐使" not in blob


def test_md_report_has_roundtable_and_declaration():
    md = render_md(run_ethnic(EX, "dai"))
    assert "圆桌评审" in md and "本模块为民族医药数据的事实登记" in md
    assert "未映射" in md and "映射不等于等价" in md


def test_cli_check_exit_codes(tmp_path):
    from lingshu.cli import main
    assert main(["ethnic", "check", "--data", str(EX), "--json"]) == 0
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"records": [rec(system="")], "herbs": [], "mappings": []}, ensure_ascii=False), encoding="utf-8")
    assert main(["ethnic", "check", "--data", str(bad)]) == 2


def test_cli_run_and_guard(tmp_path):
    from lingshu.cli import main
    out = tmp_path / "out"
    rc = main(["ethnic", "run", "--data", str(EX), "--system", "tibetan", "--tcm-comparison", "--out", str(out), "--json"])
    assert rc == 0 and (out / "ethnic_medicine报告.html").exists()
    log = tmp_path / "audit.jsonl"
    assert main(["ethnic", "guard", "--text", "把隆证译为中医证候", "--log", str(log)]) == 1
    assert log.exists() and "AI_UNSUPPORTED_EQUIVALENCE" in log.read_text(encoding="utf-8")
    assert main(["ethnic", "guard", "--text", "记录来自《四部医典》第2章"]) == 0


def test_cli_init_template(tmp_path):
    from lingshu.cli import main
    assert main(["ethnic", "init", "--project", str(tmp_path)]) == 0
    p = tmp_path / "民族医记录模板.xlsx"
    xl = pd.ExcelFile(p)
    assert {"记录表", "药味表", "映射表", "填写说明"} <= set(xl.sheet_names)


def test_cli_subcommand_requires_dispatch():
    # 回归：曾经漏 set_defaults 导致打印 help
    from lingshu.cli import build_parser
    ap = build_parser()
    for argv in (["ethnic", "init", "--project", "x"], ["ethnic", "check", "--data", "x"],
                 ["ethnic", "run", "--data", "x", "--system", "tibetan"], ["ethnic", "guard", "--text", "x"],
                 ["ethnic", "lib"]):
        args = ap.parse_args(argv)
        assert args.func.__name__ == "cmd_ethnic"


def test_ui_has_clinic_and_ethnic_tabs_and_routes():
    src = (ROOT / "lingshu" / "ui.py").read_text(encoding="utf-8")
    for key in ("tabCLINIC", "tabETHNIC", "panelCLINIC", "panelETHNIC", "runClinic()", "runEthnic()",
                "/api/clinic", "/api/ethnic", "_handle_clinic", "_handle_ethnic"):
        assert key in src, key
    assert "clinic: 'panelCLINIC'" in src and "ethnic: 'panelETHNIC'" in src
