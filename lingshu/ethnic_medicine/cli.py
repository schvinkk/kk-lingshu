"""CLI：lingshu ethnic init | check | run | guard | lib | methods。"""

from __future__ import annotations

import json
from pathlib import Path

from . import contract as C
from . import guard as G
from . import vocab
from .pipeline import run_ethnic
from .report import save_all

TEMPLATE_ROWS = {
    "记录表": [dict(zip(C.RECORD_COLUMNS, [
        "EX-001", "tibetan", "（原文病名）", "（转写）", "《典籍名》第X章（请填真实出处）",
        "（证候原文名，可空）", "（转写）", "（证候出处，有证候名时必填）", "rlung", "（方名原文）", "（方名转写）",
        "（体系内治则原文，可空）", "（治则出处，填了治则必填）", "《四部医典》第三卷 第X章 第X页（示例占位，请替换为真实定位）",
        "填表人", "复核人", "（标准名称+版本号，须核实后填写）"])),
        dict(zip(C.RECORD_COLUMNS, [
            "EX-002", "mongolian", "（原文病名）", "（转写）", "《典籍名》第X章（请填真实出处）",
            "", "", "", "hey", "（方名原文）", "（方名转写）", "", "",
            "《蒙医经典》第X章（示例占位，请替换）", "填表人", "复核人", "（标准名称+版本号）"]))],
    "药味表": [dict(zip(C.HERB_COLUMNS, ["EX-001", "（民族药名原文）", "（转写）", "（中医名，可空）", "（拉丁学名，可空）",
                                          "unmapped", "（映射依据；mapped 时必填）", ""]))],
    "映射表": [dict(zip(C.MAPPING_COLUMNS, ["tibetan", "（民族医术语）", "tcm", "（中医术语）", "analogous",
                                             "（类比依据，必填）", "low", "（重叠维度|差异维度）", "（文献出处）"]))],
}

GUIDE = [
    ("记录表", "每行一条民族医记录。system ∈ tibetan/mongolian/uyghur/dai/other；theoretical_framework 只能填该体系的受控词（藏医 rlung/mkhris_pa/bad_kan；蒙医 hey/xila/badagan；维医 mizaj/hilit；傣医 wind/fire/water/earth），不接受中医寒热虚实。"),
    ("药味表", "每行一味药。mapping_status ∈ mapped/partial/unmapped；mapped 必须写 mapping_basis。"),
    ("映射表", "跨体系映射。Mapping_type ∈ equivalent/partial/analogous/unmapped；equivalent 必须给出指向标准/专家共识的 mapping_basis；partial/analogous 必须写 differences；unmapped 单列不合并。usable_for_downstream 由规则自动推导，不采信输入。"),
    ("待核实声明", "本模板与受控词表均为教学整理，所有标准号、典籍页码、术语条数在核实前一律标【待核实】，不得直接写入论文。"),
]


def cmd_init(args) -> int:
    import pandas as pd
    out = Path(args.project)
    out.mkdir(parents=True, exist_ok=True)
    p = out / "民族医记录模板.xlsx"
    with pd.ExcelWriter(p, engine="openpyxl") as xw:
        for sheet, rows in TEMPLATE_ROWS.items():
            cols = {"记录表": C.RECORD_COLUMNS, "药味表": C.HERB_COLUMNS, "映射表": C.MAPPING_COLUMNS}[sheet]
            pd.DataFrame(rows, columns=cols).to_excel(xw, sheet_name=sheet, index=False)
        pd.DataFrame(GUIDE, columns=["工作表", "填写说明"]).to_excel(xw, sheet_name="填写说明", index=False)
    print(f"已生成模板：{p}")
    print("工作表：记录表 / 药味表 / 映射表 / 填写说明")
    return 0


def _print_issues(c: C.Contract) -> None:
    for i in c.blocks:
        print(f"  [阻断] {i.code}  {i.message}")
    for i in c.warnings:
        print(f"  [警告] {i.code}  {i.message}")


def cmd_check(args) -> int:
    data = C.read_ethnic(args.data)
    c = C.validate(data)
    if args.json:
        print(json.dumps({"ok": c.ok, "n_records": len(c.records), "n_herbs": len(c.herbs), "n_mappings": len(c.mappings),
                          "blocks": [i.as_dict() for i in c.blocks], "warnings": [i.as_dict() for i in c.warnings]},
                         ensure_ascii=False, indent=2))
    else:
        print(f"记录 {len(c.records)} 条 / 药味 {len(c.herbs)} 味 / 映射 {len(c.mappings)} 条")
        print(f"阻断 {len(c.blocks)} 项，警告 {len(c.warnings)} 项")
        _print_issues(c)
    return 2 if c.blocks else 0


def cmd_run(args) -> int:
    run = run_ethnic(args.data, args.system, query=args.query, cross_system=args.cross_system,
                     tcm_comparison=args.tcm_comparison, tcm_syndrome=args.tcm_syndrome)
    out = args.out or "ethnic_out"
    paths = save_all(run, out)
    if args.json:
        print(json.dumps({"meta": run["meta"], "contract": run["contract"], "subgraph": {
            "n_nodes": run["subgraph"]["n_nodes"], "n_edges": run["subgraph"]["n_edges"],
            "subgraph_version": run["subgraph"]["subgraph_version"]},
            "anchor": run["anchor"]["check"], "cross_mapping": {k: run["cross_mapping"][k] for k in
                                                                  ("n_mappings", "n_usable_for_downstream", "unmapped_terms")},
            "formula_analyses": run["formula_analyses"], "files": paths}, ensure_ascii=False, indent=2))
    else:
        c = run["contract"]
        print(f"[ethnic] 体系 {run['meta']['system']}（{run['meta']['system_cn']}） 记录 {c['n_records']} / 药味 {c['n_herbs']} / 映射 {c['n_mappings']}")
        print(f"[ethnic] 门禁：阻断 {c['n_blocks']}，警告 {c['n_warnings']}")
        _print_issues(C.Contract(issues=[C.Issue(**b) for b in c["blocks"]] + [C.Issue(**w) for w in c["warnings"]]))
        sg = run["subgraph"]
        print(f"[ethnic] 子图谱：节点 {sg['n_nodes']}，边 {sg['n_edges']}，版本 {sg['subgraph_version']}")
        print(f"[ethnic] 三名锚定 {run['anchor']['check']['n_rows']} 条（未映射 {run['anchor']['check']['n_unmapped']}）")
        print(f"[ethnic] 映射 {run['cross_mapping']['n_mappings']} 条，可用于下游 {run['cross_mapping']['n_usable_for_downstream']} 条，未映射：{'、'.join(run['cross_mapping']['unmapped_terms']) or '无'}")
        for fa in run["formula_analyses"]:
            print(f"  - 方剂 {fa['formula_name_native'] or fa['formula_name_translit']}：范围={fa['analysis_scope']}，"
                  f"药味 {fa['n_herbs']}" + (f"，阻断 {fa['error_code']}" if fa.get("blocked") else "")
                  + (f"，跨体系对比 {'阻断 ' + fa['tcm_comparison']['error_code'] if fa['tcm_comparison'].get('blocked') else '完成'}" if fa.get("tcm_comparison") else ""))
        print("[ethnic] 输出：")
        for k, v in paths.items():
            print(f"  {k}: {v}")
    return 0 if run["contract"]["ok"] else 2


def cmd_guard(args) -> int:
    p = Path(args.text)
    text = p.read_text(encoding="utf-8") if p.exists() else args.text
    res = G.require_clean(text, log_path=args.log)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        if res["ok"]:
            print("通过：未触发 5 条民族医药 AI 边界")
        else:
            print(f"拒绝：触发 {res['n_violations']} 条边界")
            for v in res["violations"]:
                print(f"  {v['code']}  «{v['match']}»  {v['message']}")
    return 0 if res["ok"] else 1



def cmd_methods(args) -> int:
    from . import methods as M
    req = M.MethodsRequest(
        system=args.system, study_type=args.study_type, lang=args.lang,
        study_title=args.title or "", data_sources=args.data_sources or "",
        software=args.software or "", framework_note=args.framework or "",
        translit_note=args.translit or "", vocab_version=args.vocab_version or "",
        stats=args.stats or "", ethics_no=args.ethics_no or "",
        consent_statement=args.consent or "", involves_human=bool(args.involves_human),
        tk_holders=args.tk_holders or "", tk_consent=args.tk_consent or "",
        benefit_sharing=args.benefit_sharing or "", data_availability=args.data_availability or "",
        ai_tools=args.ai_tools or "",
    )
    req.study_type_cn = args.study_type_cn or req.study_type_cn
    doc = M.build(req)
    out = args.out or "ethnic_out"
    paths = M.save(doc, out)
    if args.json:
        print(json.dumps({"ok": doc.ok, "gaps": doc.gaps, "blocks": doc.blocks, "files": paths,
                          "system": args.system, "study_type": args.study_type}, ensure_ascii=False, indent=2))
    else:
        print(f"[ethnic methods] 体系 {args.system} ｜ 研究类型 {args.study_type} ｜ 语言 {args.lang}")
        print(f"[ethnic methods] 必填未填 {len(doc.gaps)} 项，阻断 {len(doc.blocks)} 项")
        for g in doc.gaps:
            print(f"  [待填] {g}")
        for b in doc.blocks:
            print(f"  [阻断] {b}")
        print(f"[ethnic methods] 输出：{paths['md']}")
    return 0 if doc.ok else 2


def cmd_lib(args) -> int:
    rows = []
    for k, v in vocab.SYSTEMS.items():
        rows.append({"system": k, "cn": v["cn"], "en": v.get("en", ""), "frameworks": "|".join(v["frameworks"]),
                     "aliases": "|".join(v["aliases"].keys())})
    if getattr(args, "json", False):
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for r in rows:
            print(f"{r['system']:<10} {r['cn']:<8} {r['en']:<48} 框架字段：{r['frameworks'] or '—'}　别称：{r['aliases'] or '—'}")
        print("（词表为教学整理【待核实】，正式发表前须核对标准原文）")
    return 0
