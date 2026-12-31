"""tcm_clinic 命令行：init / check / run / guard / lib。"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, List

from . import contract as C
from .guard import require_clean
from . import libraries as L


def _print_issues(res: C.ContractResult) -> None:
    for i in res.issues:
        tag = "⛔ 阻断" if i.severity == "block" else "⚠️ 警告"
        print(f"  {tag} [{i.code}] {i.case_id}  {i.message}")


def cmd_init(args) -> int:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    proj = Path(args.project)
    proj.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "病例表"
    ws.append(C.CASE_COLUMNS)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="D1FAE5")
    tx = wb.create_sheet("症状表")
    tx.append(["case_id", "term", "severity", "frequency", "duration", "onset"])
    to = wb.create_sheet("疗效表")
    to.append(["case_id", "measure_name", "tool_version", "timepoint", "value", "unit"])
    tc = wb.create_sheet("体质得分表")
    tc.append(["case_id", "dimension", "score", "scale_version"])
    wb.save(proj / "病例模板.xlsx")

    (proj / "使用说明.md").write_text(
        "# tcm_clinic 病例表填写说明\n\n"
        "## 工作表\n"
        "- **病例表**（每行一个病例）：字段见表头，逐列说明见 `docs/中医诊疗逻辑.md`。\n"
        "- **症状表**（每行一个症状）：case_id, term（受控术语）, severity(0-3), frequency, duration, onset。\n"
        "- **疗效表**（每行一次测量）：case_id, measure_name, tool_version, timepoint（治疗前/治疗后）, value, unit。\n"
        "- **体质得分表**（可选）：case_id, dimension, score, scale_version。\n\n"
        "## 硬阻断（出现即不得进入分析）\n"
        "- deidentified 必须为 是/true；临床病例必须有 ethics_approval；syndrome_standard 必须在证候术语库中；\n"
        "- 舌质/舌苔/脉象必须在受控词表内（见 `lingshu/data/tcm_syndrome_starter.csv` 同目录下 vocab 说明）；\n"
        "- pathogenesis_completeness=missing 只阻断方证匹配，不阻断其他链路。\n\n"
        "## 运行\n"
        "```\nlingshu clinic check --cases 病例模板.xlsx\nlingshu clinic run --cases 病例模板.xlsx --out clinic_out\n```\n",
        encoding="utf-8")
    print(f"✅ 已创建项目目录：{proj}")
    print(f"   模板：{proj / '病例模板.xlsx'}")
    print(f"   说明：{proj / '使用说明.md'}")
    return 0


def cmd_check(args) -> int:
    syn = L.load_syndrome_library(args.syndrome_lib)
    data = C.read_cases(args.cases)
    res = C.validate(data, syn)
    print(f"证候库：{syn['version'] or '⚠️ 无版本号'}（{syn['n_entries']} 条，待核实 {syn['n_unverified']} 条）")
    print(f"病例 {res.n_input} 条；可进入分析 {len(res.usable)} 条；阻断 {len(res.blocks)} 条；警告 {len(res.warnings)} 条")
    _print_issues(res)
    if args.json:
        print(json.dumps({"ok": res.ok, "n_input": res.n_input, "n_usable": len(res.usable),
                          "issues": [i.as_dict() for i in res.issues]}, ensure_ascii=False, indent=2))
    return 0 if res.ok else 2


def cmd_run(args) -> int:
    from .pipeline import run_clinic
    from .report import save_all

    out = Path(args.out) if args.out else Path("clinic_out")
    cmd = "lingshu clinic " + " ".join(sys.argv[1:]) if sys.argv else "lingshu clinic run"
    run = run_clinic(args.cases, syndrome_lib=args.syndrome_lib, herb_lib=args.herb_lib,
                     thresholds=None, correction=args.correction, mcid=args.mcid, command=cmd)
    files = save_all(run, out, command=cmd)
    c = run["contract"]
    print(f"\n{'=' * 62}\n中医诊疗逻辑分析（tcm_clinic）\n{'=' * 62}")
    print(f"  病例 {c['n_input']}｜进入分析 {c['n_usable']}｜阻断 {len(c['blocks'])}｜警告 {len(c['warnings'])}")
    for i in c["blocks"][:12]:
        print(f"  ⛔ [{i['code']}] {i['case_id']} {i['message']}")
    lv = {}
    for a in run["syndrome_audit"]:
        lv[a.get("match_level")] = lv.get(a.get("match_level"), 0) + 1
    print(f"  证候审计：{lv}")
    ms = [m["match_score"] for m in run["formula_match"] if not m.get("blocked")]
    n_blk = sum(1 for m in run["formula_match"] if m.get("blocked"))
    print(f"  方证匹配：可匹配 {len(ms)} 例，均分 {sum(ms) / len(ms):.2f}" if ms else "  方证匹配：无可匹配病例", end="")
    print(f"；被阻断 {n_blk} 例" if n_blk else "")
    a = run["constitution_assoc"]
    if a.get("contingency_table"):
        print(f"  体质—证候：{a['test_method']} p={a.get('p_value')} q={a.get('q_value')} V={a['effect_size']['value']} underpowered={a.get('underpowered')}")
    else:
        print(f"  体质—证候：{a.get('error_code') or a.get('note')}")
    for m in run["outcome_audit"]["measures"]:
        print(f"  疗效[{m['measure_name']}] n={m['n_pairs']} {m.get('test_method')} p={m.get('p_value')} "
              f"效应={m.get('effect_size', {}).get('value') if m.get('effect_size') else None} "
              f"临床意义={m.get('clinical_significance')}")
    print(f"  报告：{files.get('html')}")
    print(f"        {files.get('docx') or files.get('md')}")
    if files.get("excel"):
        print(f"        {files['excel']}")
    if args.json:
        print(json.dumps({"ok": run["ok"], "contract": {"blocks": c["blocks"], "warnings": c["warnings"]}, "audit_levels": lv,
                          "match_scores": ms, "constitution": {k: a.get(k) for k in
                          ("test_method", "p_value", "q_value", "underpowered", "error_code", "note")},
                          "outcomes": [{k: m.get(k) for k in ("measure_name", "n_pairs", "test_method", "p_value",
                                                              "clinical_significance", "underpowered")}
                                       for m in run["outcome_audit"]["measures"]]},
                         ensure_ascii=False, indent=2))
    return 0 if run["ok"] else 2


def cmd_guard(args) -> int:
    text = Path(args.text).read_text(encoding="utf-8") if Path(args.text).exists() else str(args.text)
    res = require_clean(text, context="cli guard", mcid_missing=bool(args.mcid_missing), log_path=args.log)
    if res["ok"]:
        print("✅ 未触发 AI 边界（5 条规则全部通过）")
        return 0
    print("⛔ 触发 AI 边界，拒绝该输出：")
    for v in res["violations"]:
        print(f"  [{v['code']}] 命中『{v['match']}』— {v['message']}")
    if args.log:
        print(f"  审计日志：{args.log}")
    return 1


def cmd_lib(args) -> int:
    syn = L.load_syndrome_library(args.syndrome_lib)
    herb = L.load_herb_library(args.herb_lib)
    print(f"证候术语库：{syn['source']}")
    print(f"  版本：{syn['version'] or '⚠️ 无版本号'}｜条目 {syn['n_entries']}｜待核实 {syn['n_unverified']}｜内置 {syn['is_builtin']}")
    for k, v in list(syn["entries"].items())[: args.limit]:
        print(f"  - {k}（{v['entry_id']}）：症状 {'、'.join(v['symptoms'])}｜舌 {'、'.join(v['tongue'])}｜脉 {'、'.join(v['pulse'])}｜治法 {'、'.join(v['treatment_principle'])}")
    print(f"药物功用库：{herb['source']}")
    print(f"  版本：{herb['version'] or '⚠️ 无版本号'}｜药味 {herb['n_herbs']}｜内置 {herb['is_builtin']}")
    for k, v in list(herb["herbs"].items())[: args.limit]:
        print(f"  - {k}：{'、'.join(v['functions'])}")
    return 0
