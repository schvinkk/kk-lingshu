"""tcm_clinic 验收测试（对应策划书 T1–T12 + 统计量已知答案）。"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd
import pytest

from lingshu.tcm_clinic import analyses as A
from lingshu.tcm_clinic import contract as C
from lingshu.tcm_clinic.guard import guard as G_guard, require_clean as G_require_clean, write_audit_log as G_write_audit
from lingshu.tcm_clinic import libraries as L
from lingshu.tcm_clinic.pipeline import run_clinic
from lingshu.tcm_clinic.report import save_all


def case(**kw):
    base = {
        "case_id": "TCM-P-001", "project_id": "P", "source_type": "literature",
        "collection_date": "2025-01-02", "collector": "A", "deidentified": "是",
        "ethics_approval": "", "syndrome_raw": "肝郁气滞证", "syndrome_standard": "肝郁气滞证",
        "syndrome_mapping_basis": "教材", "syndrome_mapping_reviewer": "A",
        "pathogenesis_completeness": "complete",
        "tongue_body": "淡红", "tongue_coating": "薄白",
        "pulse_position": "中", "pulse_rate": "平", "pulse_strength": "实", "pulse_shape": "弦",
        "tongue_pulse_device": "人工记录",
        "constitution_type": "气郁质", "constitution_scale_version": "GB/T 46939—2025",
        "formula_name": "示例方", "formula_herbs": "柴胡|香附|白芍", "mcid": "",
    }
    base.update(kw)
    return base


def data_of(cases, symptoms=None, outcomes=None):
    return {"cases": cases, "symptoms": symptoms or [], "outcomes": outcomes or [],
            "constitution": [], "source": "test"}


def sym(cid, terms):
    return [{"case_id": cid, "term": t, "severity": "2"} for t in terms]


# ------------------------------------------------------------------ 门禁 T1–T5
def test_T1_deidentified_false_blocks():
    syn = L.load_syndrome_library()
    res = C.validate(data_of([case(deidentified="否")]), syn)
    assert res.blocks and res.blocks[0].code == C.DEIDENTIFICATION_REQUIRED
    assert not res.usable


def test_T2_clinical_without_ethics_blocks():
    syn = L.load_syndrome_library()
    res = C.validate(data_of([case(source_type="clinical", ethics_approval="")]), syn)
    assert any(i.code == C.ETHICS_APPROVAL_REQUIRED for i in res.blocks)
    assert not res.usable


def test_T2b_clinical_with_ethics_passes():
    syn = L.load_syndrome_library()
    res = C.validate(data_of([case(source_type="clinical", ethics_approval="ETH-001")]), syn)
    assert res.ok and len(res.usable) == 1


def test_T3_syndrome_unanchored_blocks():
    syn = L.load_syndrome_library()
    res = C.validate(data_of([case(syndrome_standard="不存在的证")]), syn)
    assert any(i.code == C.SYNDROME_TERM_UNANCHORED for i in res.blocks)


def test_T3b_alias_is_anchored():
    syn = L.load_syndrome_library()
    res = C.validate(data_of([case(syndrome_raw="肝气郁结证", syndrome_standard="肝气郁结证")]), syn)
    assert res.ok


def test_T4_pathogenesis_missing_blocks_formula_match_only():
    syn = L.load_syndrome_library()
    herb = L.load_herb_library()
    rec = C.validate(data_of([case(pathogenesis_completeness="missing")],
                             sym("TCM-P-001", ["胁肋胀痛", "善太息", "情志抑郁"])), syn).usable[0]
    m = A.formula_syndrome_match(rec, syn, herb)
    assert m["blocked"] and m["error_code"] == "PATHOGENESIS_CHAIN_INCOMPLETE"
    # 其他链路不受影响
    a = A.syndrome_audit(rec, syn)
    assert a["match_level"] in ("partial_match", "full_match")


def test_T5_library_without_version_blocks(tmp_path):
    src = L.DEFAULT_SYNDROME_LIB.read_text(encoding="utf-8").splitlines()
    header = src[0].split(",")
    rows = [r.split(",") for r in src[1:]]
    vi = header.index("library_version")
    for r in rows:
        r[vi] = ""
    p = tmp_path / "noversion.csv"
    p.write_text("\n".join([",".join(header)] + [",".join(r) for r in rows]), encoding="utf-8")
    syn = L.load_syndrome_library(p)
    assert syn["version"] == ""
    res = C.validate(data_of([case()]), syn)
    assert any(i.code == C.TERM_LIBRARY_VERSION_REQUIRED for i in res.blocks)


def test_controlled_vocab_violation_blocks():
    syn = L.load_syndrome_library()
    res = C.validate(data_of([case(tongue_body="蓝")]), syn)
    assert any(i.code == C.CONTROLLED_VOCAB_VIOLATION for i in res.blocks)
    res2 = C.validate(data_of([case(pulse_shape="跳")]), syn)
    assert any(i.code == C.CONTROLLED_VOCAB_VIOLATION for i in res2.blocks)


# ------------------------------------------------------------------ 链路 A
def test_syndrome_audit_known_coverage():
    syn = L.load_syndrome_library()
    # 肝郁气滞证标准：症状 5 个（胁肋胀痛/善太息/情志抑郁/胸闷/脘腹胀满），舌 2，脉 1 → 共 8 条
    rec = C.validate(data_of([case()], sym("TCM-P-001", ["胁肋胀痛", "善太息", "情志抑郁", "胸闷", "纳差"])), syn).usable[0]
    a = A.syndrome_audit(rec, syn)
    # 命中：4 症状 + 2 舌 + 1 脉 = 7；未记录：1 症状（脘腹胀满）；额外：纳差 1（脉位/脉率/脉势不算额外）
    assert a["n_matched"] == 7 and a["n_unmatched"] == 1 and a["n_extra"] == 1
    assert a["coverage_ratio"] == pytest.approx(7 / 8, abs=1e-4)
    assert a["extra_ratio"] == pytest.approx(1 / 8, abs=1e-4)
    assert a["match_level"] == "full_match"
    assert a["evidence_type"] == "computed_association" and a["requires_human_review"] is True
    # 不出现『确诊』措辞
    assert "确诊" not in json.dumps(a, ensure_ascii=False)
    assert any("待核实" in x for x in a["limitations"])


def test_syndrome_audit_insufficient_when_few_matches():
    syn = L.load_syndrome_library()
    rec = C.validate(data_of([case(pulse_shape="细")], sym("TCM-P-001", ["耳鸣"])), syn).usable[0]
    a = A.syndrome_audit(rec, syn)
    assert a["match_level"] == "insufficient_evidence"
    assert a["coverage_ratio"] < 0.5


def test_syndrome_audit_thresholds_configurable():
    syn = L.load_syndrome_library()
    rec = C.validate(data_of([case()], sym("TCM-P-001", ["胁肋胀痛", "善太息", "情志抑郁", "胸闷", "纳差"])), syn).usable[0]
    a = A.syndrome_audit(rec, syn, thresholds={"full_coverage": 0.95})
    assert a["match_level"] == "partial_match" and a["thresholds"]["full_coverage"] == 0.95


# ------------------------------------------------------------------ 链路 B
def test_formula_match_direct_and_partial():
    syn = L.load_syndrome_library()
    herb = L.load_herb_library()
    rec = C.validate(data_of([case()], sym("TCM-P-001", ["胁肋胀痛"])), syn).usable[0]
    m = A.formula_syndrome_match(rec, syn, herb)
    # 治法：疏肝理气（1 个维度）；柴胡『疏肝』→ direct；香附『疏肝』→ direct；白芍不匹配
    assert not m.get("blocked")
    assert m["match_score"] == pytest.approx(1.0)
    assert m["matched_dimensions"][0]["relation"] == "direct"
    assert "术语匹配不等于疗效判定" in m["limitations"]
    assert m["requires_human_review"] is True
    txt = json.dumps(m, ensure_ascii=False)
    assert "有效" not in txt and "证明方证对应" not in txt


def test_formula_match_partial_scores_half():
    syn = L.load_syndrome_library()
    herb = L.load_herb_library()
    # 肝郁气滞证 治法 疏肝理气；只用 黄芪（益气…）看看是否 partial/none
    rec = C.validate(data_of([case(formula_herbs="黄芪")], sym("TCM-P-001", ["胁肋胀痛"])), syn).usable[0]
    m = A.formula_syndrome_match(rec, syn, herb)
    rel = m["matched_dimensions"][0]["relation"] if m["matched_dimensions"] else "none"
    assert rel in ("partial", "none")
    assert m["match_score"] in (0.0, 0.5)


def test_formula_match_unmapped_herb_listed():
    syn = L.load_syndrome_library()
    herb = L.load_herb_library()
    rec = C.validate(data_of([case(formula_herbs="柴胡|神秘草药")], sym("TCM-P-001", ["胁肋胀痛"])), syn).usable[0]
    m = A.formula_syndrome_match(rec, syn, herb)
    assert m["unmapped_herbs"] == ["神秘草药"]
    assert any("神秘草药" in x for x in m["limitations"])


def test_formula_match_herb_source_required(tmp_path):
    p = tmp_path / "herb.csv"
    p.write_text("herb,functions,source,source_status,library_version\n柴胡,疏肝,,待核实,v1\n", encoding="utf-8")
    herb = L.load_herb_library(p)
    syn = L.load_syndrome_library()
    rec = C.validate(data_of([case(formula_herbs="柴胡")]), syn).usable[0]
    m = A.formula_syndrome_match(rec, syn, herb)
    assert m["blocked"] and m["error_code"] == "HERB_FUNCTION_SOURCE_REQUIRED"


def test_parse_herbs_handles_dose():
    assert A.parse_herbs("黄芪 30g|当归10g；柴胡") == ["黄芪", "当归", "柴胡"]


# ------------------------------------------------------------------ 链路 C
def test_T7_no_correction_blocked():
    syn = L.load_syndrome_library()
    recs = C.validate(data_of([case()]), syn).usable
    r = A.constitution_syndrome_assoc(recs, correction="none")
    assert r.get("error_code") == "MULTIPLE_TESTING_CORRECTION_REQUIRED"


def test_bh_hand_checked():
    q = A._bh([0.01, 0.04, 0.03, 0.002])
    # 排序：0.002(1) → 0.008；0.01(2) → 0.02；0.03(3) → 0.04；0.04(4) → 0.04；再取单调 min
    assert q == pytest.approx([0.02, 0.04, 0.04, 0.008])


def test_constitution_assoc_chi_square_known():
    syn = L.load_syndrome_library()
    cases = []
    # 2×2：气郁质 20 例中 18 例肝郁气滞证；平和质 20 例中 2 例肝郁气滞证（其余为脾气虚证）
    for i in range(20):
        cases.append(case(case_id=f"A{i}", constitution_type="气郁质",
                          syndrome_standard="肝郁气滞证" if i < 18 else "脾气虚证"))
    for i in range(20):
        cases.append(case(case_id=f"B{i}", constitution_type="平和质",
                          syndrome_standard="肝郁气滞证" if i < 2 else "脾气虚证"))
    recs = C.validate(data_of(cases), syn).usable
    r = A.constitution_syndrome_assoc(recs, correction="bh")
    assert r["test_method"] == "chi_square"
    tb = r["contingency_table"]
    row = {name: tb["data"][i] for i, name in enumerate(tb["index"])}
    assert row["气郁质"][tb["columns"].index("肝郁气滞证")] == 18
    assert row["气郁质"][tb["columns"].index("脾气虚证")] == 2
    assert row["平和质"][tb["columns"].index("肝郁气滞证")] == 2
    assert row["平和质"][tb["columns"].index("脾气虚证")] == 18
    # 手算：chi2 = n(ad-bc)^2 / ((a+b)(c+d)(a+c)(b+d)) = 40*(324-4)^2/(20*20*20*20)=25.6
    assert r["statistic"] == pytest.approx(25.6, abs=0.01)
    assert r["effect_size"]["value"] == pytest.approx(math.sqrt(25.6 / 40), abs=1e-3)
    assert r["underpowered"] is False
    ors = [x for x in r["odds_ratios"] if x["constitution"] == "气郁质" and x["syndrome"] == "肝郁气滞证"][0]
    assert ors["odds_ratio"] == pytest.approx(18 * 18 / (2 * 2), abs=0.01)


def test_constitution_assoc_fisher_when_small():
    syn = L.load_syndrome_library()
    cases = [case(case_id=f"A{i}", constitution_type="气郁质",
                  syndrome_standard="肝郁气滞证" if i < 4 else "脾气虚证") for i in range(5)]
    cases += [case(case_id=f"B{i}", constitution_type="平和质",
                   syndrome_standard="脾气虚证") for i in range(5)]
    recs = C.validate(data_of(cases), syn).usable
    r = A.constitution_syndrome_assoc(recs, correction="bh")
    assert r["test_method"] == "fisher_exact"
    assert r["underpowered"] is True  # n<30 且期望频数<5
    assert any("underpowered" in x for x in r["limitations"])


def test_constitution_assoc_single_type_no_test():
    syn = L.load_syndrome_library()
    recs = C.validate(data_of([case(case_id="A1"), case(case_id="A2")]), syn).usable
    r = A.constitution_syndrome_assoc(recs)
    assert r["test_method"] == "none" and r["contingency_table"] is None


# ------------------------------------------------------------------ 链路 D
def _outcomes(meas, pairs, unit="分", tool="v1"):
    rows = []
    for i, (a, b) in enumerate(pairs):
        rows.append({"case_id": f"C{i}", "measure_name": meas, "tool_version": tool,
                     "timepoint": "治疗前", "value": a, "unit": unit})
        rows.append({"case_id": f"C{i}", "measure_name": meas, "tool_version": tool,
                     "timepoint": "治疗后", "value": b, "unit": unit})
    return rows


def test_T8_mcid_missing_not_assessable_and_with_mcid():
    pairs = [(10, 7.0), (9, 6.5), (8, 5.0), (10, 8.0), (7, 5.5), (9, 6.0), (8, 4.0), (10, 7.5), (6, 4.5), (9, 6.5)]
    r = A.outcome_audit(_outcomes("VAS", pairs), mcid=None)
    m = r["measures"][0]
    assert m["n_pairs"] == 10 and m["mcid"] is None
    assert m["clinical_significance"] == "not_assessable"
    assert "mcid_missing 时不得输出临床意义判定" in m["limitations"]
    r2 = A.outcome_audit(_outcomes("VAS", pairs), mcid=2.0)
    m2 = r2["measures"][0]
    assert m2["mcid"] == 2.0 and m2["clinical_significance"] == "mcid_reached"
    assert m2["mean_change"] == pytest.approx(-2.55, abs=1e-6)


def test_outcome_normality_drives_method():
    # 差值近似正态、无极端值 → Shapiro 不显著 → paired_t
    pairs = [(10 + i * 0.1, 10 + i * 0.1 - (1.5 + 0.3 * (i % 5 - 2))) for i in range(12)]
    m = A.outcome_audit(_outcomes("X", pairs), mcid=1.0)["measures"][0]
    assert m["normality_test"]["method"] == "shapiro_wilk"
    assert m["normality_test"]["p_value"] is not None
    assert m["test_method"] in ("paired_t", "wilcoxon")
    # 手算效应量 dz = mean(diff)/sd(diff)
    import numpy as np
    d = np.array([b - a for a, b in pairs], dtype=float)
    if m["test_method"] == "paired_t":
        assert m["effect_size"]["type"] == "cohens_d"
        assert m["effect_size"]["value"] == pytest.approx(d.mean() / d.std(ddof=1), abs=1e-3)
    else:
        assert m["effect_size"]["type"] == "r"


def test_outcome_wilcoxon_for_skewed():
    pairs = [(5, 4), (5, 4.5), (6, 3), (5, 4.8), (4, 3.9), (5, 4.9), (5, 0), (5, 4.7), (6, 5.9), (5, 4.6)]
    m = A.outcome_audit(_outcomes("X", pairs), mcid=None)["measures"][0]
    if m["normality_test"]["p_value"] is not None and m["normality_test"]["p_value"] < 0.05:
        assert m["test_method"] == "wilcoxon" and m["effect_size"]["type"] == "r"


def test_outcome_underpowered_below_10():
    pairs = [(10, 8), (9, 8), (8, 7), (7, 6)]
    m = A.outcome_audit(_outcomes("X", pairs))["measures"][0]
    assert m["underpowered"] is True
    assert any("underpowered" in x for x in m["limitations"])


def test_outcome_timepoint_chinese_variants():
    rows = [{"case_id": "c1", "measure_name": "M", "tool_version": "v", "timepoint": "治疗前（0周）", "value": "10", "unit": "分"},
            {"case_id": "c1", "measure_name": "M", "tool_version": "v", "timepoint": "治疗后（4周）", "value": "7", "unit": "分"},
            {"case_id": "c2", "measure_name": "M", "tool_version": "v", "timepoint": "基线", "value": "9", "unit": "分"},
            {"case_id": "c2", "measure_name": "M", "tool_version": "v", "timepoint": "终点", "value": "6", "unit": "分"}]
    m = A.outcome_audit(rows)["measures"][0]
    assert m["n_pairs"] == 2 and m["mean_change"] == pytest.approx(-3.0)


# ------------------------------------------------------------------ T6 / T9 guard
def test_T6_efficacy_claims_rejected():
    for text in ["该方对肝郁气滞证有效", "本方疗效显著", "结果证明方证对应", "该处方确有疗效"]:
        r = G_guard(text)
        assert not r["ok"] and any(v["code"] == "AI_EFFICACY_CLAIM_FORBIDDEN" for v in r["violations"]), text


def test_T9_syndrome_diagnosis_rejected():
    for text in ["根据症状辨证为肝郁气滞证", "辨为肝郁气滞证", "患者证属脾胃湿热证", "确诊为消渴病"]:
        r = G_guard(text)
        assert not r["ok"] and any(v["code"] == "AI_SYNDROME_DIAGNOSIS_FORBIDDEN" for v in r["violations"]), text


def test_guard_fabrication_and_causality_and_mcid():
    assert any(v["code"] == "AI_DATA_FABRICATION_FORBIDDEN" for v in G_guard("可推测患者舌象应为舌红")["violations"])
    assert any(v["code"] == "AI_CAUSAL_OVERREACH_FORBIDDEN" for v in G_guard("气郁质必然导致肝郁气滞证")["violations"])
    r_off = G_guard("该指标达到 MCID，有临床意义")
    assert r_off["ok"] is True  # 未启用 mcid_missing 检查
    r_on = G_guard("该指标达到 MCID，有临床意义", mcid_missing=True)
    assert not r_on["ok"] and any(v["code"] == "AI_MCID_REQUIRED" for v in r_on["violations"])


def test_guard_clean_text_passes_and_log(tmp_path):
    clean = "本报告只输出术语匹配程度与统计检验结果；统计显著不等于临床意义，MCID 缺失时不做判定。"
    r = G_require_clean(clean)
    assert r["ok"]
    assert "AI_MCID_REQUIRED" not in r["checked_rules"]
    log = tmp_path / "audit.jsonl"
    G_require_clean("该方有效", log_path=log, context="test")
    G_write_audit(r, log, context="test")
    lines = log.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2 and json.loads(lines[0])["codes"] == ["AI_EFFICACY_CLAIM_FORBIDDEN"]


# ------------------------------------------------------------------ T10 / T11 / T12
def _example_workbook(tmp_path: Path) -> Path:
    """小型 3 例数据（全链路可跑）。"""
    cases = [
        case(case_id="T1", constitution_type="气郁质", syndrome_standard="肝郁气滞证", formula_herbs="柴胡|香附"),
        case(case_id="T2", constitution_type="湿热质", syndrome_standard="脾胃湿热证", formula_herbs="苍术|黄柏|薏苡仁",
             tongue_body="红", tongue_coating="黄腻", pulse_shape="滑", pulse_rate="数"),
        case(case_id="T3", constitution_type="阳虚质", syndrome_standard="脾肾阳虚证", formula_herbs="黄芪|杜仲",
             tongue_body="淡", tongue_coating="白", pulse_position="沉", pulse_rate="迟", pulse_strength="虚", pulse_shape="弱"),
    ]
    symptoms = sym("T1", ["胁肋胀痛", "善太息"]) + sym("T2", ["口苦", "纳呆"]) + sym("T3", ["畏寒肢冷", "便溏"])
    outcomes = []
    for i, (a, b) in enumerate([(8, 5), (7, 5), (9, 6), (6, 4)]):
        outcomes += [{"case_id": f"O{i}", "measure_name": "VAS", "tool_version": "v1", "timepoint": "治疗前", "value": a, "unit": "分"},
                     {"case_id": f"O{i}", "measure_name": "VAS", "tool_version": "v1", "timepoint": "治疗后", "value": b, "unit": "分"}]
    p = tmp_path / "cases.xlsx"
    with pd.ExcelWriter(p, engine="openpyxl") as xw:
        pd.DataFrame(cases).to_excel(xw, sheet_name="病例表", index=False)
        pd.DataFrame(symptoms).to_excel(xw, sheet_name="症状表", index=False)
        pd.DataFrame(outcomes).to_excel(xw, sheet_name="疗效表", index=False)
    return p


def test_T10_T11_deterministic_no_ai(tmp_path):
    wb = _example_workbook(tmp_path)
    r1 = run_clinic(wb, command="x")
    r2 = run_clinic(wb, command="x")
    for k in ("syndrome_audit", "formula_match", "constitution_assoc", "outcome_audit", "contract"):
        assert json.dumps(r1[k], ensure_ascii=False, sort_keys=True, default=str) == \
               json.dumps(r2[k], ensure_ascii=False, sort_keys=True, default=str)
    # 无网络/AI 依赖：模块源码不含 requests / urllib / openai 调用
    src_dir = Path(__file__).resolve().parent.parent / "lingshu" / "tcm_clinic"
    for f in src_dir.glob("*.py"):
        txt = f.read_text(encoding="utf-8")
        for bad in ("import requests", "urllib.request", "openai", "http.client", "socket."):
            assert bad not in txt, f"{f.name} 含 {bad}"
    # meta 写明了溯源信息
    m = r1["meta"]
    assert m["syndrome_lib"]["version"] and m["cases_sha256_16"] and m["thresholds"]["full_coverage"] == 0.8


def test_T12_report_physically_separates_stat_and_clinical(tmp_path):
    wb = _example_workbook(tmp_path)
    run = run_clinic(wb)
    files = save_all(run, tmp_path / "out", command="pytest")
    md = Path(files["md"]).read_text(encoding="utf-8")
    html = Path(files["html"]).read_text(encoding="utf-8")
    i_md1, i_md2 = md.index("7.1 统计检验结果"), md.index("7.2 临床意义判定")
    assert i_md1 < i_md2 and "not_assessable" not in md[i_md1:i_md2] and "not_assessable" in md[i_md2:]
    i_h1, i_h2 = html.index("7.1 统计检验结果"), html.index("7.2 临床意义判定")
    assert i_h1 < i_h2 and "not_assessable" not in html[i_h1:i_h2] and "not_assessable" in html[i_h2:]
    assert Path(files["docx"]).exists() and Path(files["excel"]).exists()
    # docx 中两节是独立标题
    from docx import Document
    doc = Document(files["docx"])
    heads = [p.text for p in doc.paragraphs if p.style.name.startswith("Heading")]
    assert any("5.1 统计检验结果" in h for h in heads) and any("5.2 临床意义判定" in h for h in heads)


def test_report_html_escapes_and_contains_boundaries(tmp_path):
    wb = _example_workbook(tmp_path)
    run = run_clinic(wb)
    files = save_all(run, tmp_path / "out2")
    html = Path(files["html"]).read_text(encoding="utf-8")
    assert "AI_SYNDROME_DIAGNOSIS_FORBIDDEN" in html and "不输出证候诊断" in html
    assert "MCID 缺失时 clinical_significance 一律" in html


def test_cli_entry(tmp_path):
    from lingshu.cli import main
    wb = _example_workbook(tmp_path)
    assert main(["clinic", "check", "--cases", str(wb)]) == 0
    assert main(["clinic", "run", "--cases", str(wb), "--out", str(tmp_path / "cli_out"), "--json"]) == 0
    assert (tmp_path / "cli_out" / "tcm_clinic报告.html").exists()
    assert main(["clinic", "init", "--project", str(tmp_path / "proj")]) == 0
    assert (tmp_path / "proj" / "病例模板.xlsx").exists()
    assert main(["clinic", "guard", "--text", "根据症状辨证为肝郁气滞证"]) == 1
    assert main(["clinic", "lib"]) == 0


def test_cli_check_returns_2_when_blocked(tmp_path):
    from lingshu.cli import main
    p = tmp_path / "bad.xlsx"
    with pd.ExcelWriter(p, engine="openpyxl") as xw:
        pd.DataFrame([case(deidentified="否")]).to_excel(xw, sheet_name="病例表", index=False)
    assert main(["clinic", "check", "--cases", str(p)]) == 2


def test_builtin_libraries_flagged_unverified():
    syn = L.load_syndrome_library()
    herb = L.load_herb_library()
    assert syn["is_builtin"] and syn["n_unverified"] == syn["n_entries"]
    assert herb["is_builtin"] and herb["n_herbs"] >= 40
    assert all(h["source"] for h in herb["herbs"].values())
