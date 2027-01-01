"""命令行入口：lingshu np / rx / data / doctor。"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import pandas as pd

from .config import APP_CN, APP_NAME, DEFAULTS, VERSION
from .datasets import DataPack, list_builtin_packs, load_pack
from .pipeline import NPOptions, run_np, run_rx


def _herbs(raw: str) -> list:
    for sep in ("，", "、", ";", "；"):
        raw = raw.replace(sep, ",")
    return [h.strip() for h in raw.split(",") if h.strip()]


def _print_df(df: pd.DataFrame, n: int = 10) -> None:
    if df is None or df.empty:
        print("  （无）")
        return
    with pd.option_context("display.max_colwidth", 48, "display.width", 150):
        print(df.head(n).to_string(index=False))


def cmd_np_check(args) -> int:
    from .datasets import PackError, load_pack
    from .qc import check_pack, format_qc

    try:
        pack = load_pack(args.pack)
        herbs = [h.strip() for h in (args.herbs or "").split(",") if h.strip()] or None
        res = check_pack(pack, herbs=herbs, ob=args.ob, dl=args.dl)
    except (PackError, ValueError, FileNotFoundError) as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 1
    print("\n" + APP_NAME + " · 数据包体检")
    print(format_qc(res))
    return 0 if res["ok"] else 1


def cmd_np(args) -> int:
    out = Path(args.out)
    herbs = _herbs(args.herbs) if args.herbs else []
    auto_info = None
    if not getattr(args, "no_auto_pack", False):
        from .sources.symmap import ensure_pack_for_herbs

        pack, auto_info = ensure_pack_for_herbs(
            args.pack, herbs, auto=True, out_dir=out / "data_pack_symmap", ob=args.ob, dl=args.dl,
        )
    else:
        pack = load_pack(args.pack)
    opt = NPOptions(
        pack=pack,
        herbs=herbs,
        disease=args.disease,
        out=out,
        disease_genes=args.disease_genes,
        ob=args.ob,
        dl=args.dl,
        ppi_score=args.ppi_score,
        top_pathways=args.top_pathways,
        hub_n=args.hub_n,
        hub_method=args.hub_method,
        disease_max_targets=args.disease_targets,
        disease_merge=args.disease_merge,
        fdr=args.fdr,
        title=args.title,
        keep_missing=not args.drop_missing,
        drop_review=getattr(args, "drop_review", False),
        compare_review=getattr(args, "compare_review", False),
        verify_enrichr=args.verify_enrichr,
        libraries=tuple(x.strip() for x in args.libraries.split(",") if x.strip()),
    )
    res = run_np(opt)
    ctx = res["ctx"]
    if args.json:
        print(json.dumps(
            {
                "out": str(out),
                "report": str(res["report"]),
                "excel": str(res["excel"]),
                "counts": ctx["counts"],
                "disease": ctx["disease"],
                "figures": {k: str(v) for k, v in res["figures"].items()},
                "auto_pack": str(auto_info["out"]) if auto_info else None,
            },
            ensure_ascii=False,
        ))
        return 0

    c = ctx["counts"]
    print(f"\n{APP_NAME} · 网络药理学分析完成\n" + "-" * 52)
    print(f"数据包      : {ctx['pack_name']}" + (f"（SymMap 自动构建：{auto_info['out']}）" if auto_info else ""))
    print(f"药材        : {'、'.join(ctx['herbs'])}")
    print(f"疾病        : {ctx['disease']}（{ctx['disease_source']}）")
    print(f"活性成分    : {c['n_compounds']}    成分靶点: {c['n_target_genes']}")
    print(f"疾病靶点    : {c['n_disease_targets']}   共同靶点: {c['n_shared']}")
    print(f"PPI 网络    : {c['n_ppi_nodes']} 节点 / {c['n_ppi_edges']} 边   MCODE 模块: {c['n_modules']}")
    print(f"显著 GO/KEGG: {c['n_go_sig']} / {c['n_kegg_sig']}")
    print("-" * 52)
    print(f"枢纽基因（{args.hub_method.upper()} Top 10）:")
    _print_df(res["tables"].get("hub_genes"), 10)
    print("\nKEGG 通路（前 10）:")
    kegg = res["tables"].get("kegg")
    if kegg is not None and not kegg.empty:
        _print_df(kegg[["description", "gene_count", "p_adjust", "fold_enrichment"]], 10)
    print(f"\n结果目录: {out}\nHTML 报告: {res['report']}\nExcel    : {res['excel']}")
    docx = Path(out) / "网络药理学报告.docx"
    if docx.exists():
        print(f"Word 报告: {docx}")
    return 0


def cmd_rx(args) -> int:
    res = run_rx(
        input_path=args.input,
        out=Path(args.out),
        min_support=args.min_support,
        min_confidence=args.min_confidence,
        min_lift=args.min_lift,
        top=args.top,
        min_count=args.min_count,
        title=args.title,
        herb_properties=getattr(args, "herb_properties", None),
        normalize_processing=getattr(args, "normalize_processing", False),
        mie=not getattr(args, "no_mie", False),
        corr_degree=getattr(args, "corr_degree", 6),
        penalty_degree=getattr(args, "penalty_degree", 2),
        core_min_support=getattr(args, "core_min_support", 0.05),
        normalize_terms=getattr(args, "normalize_terms", False),
        liang_grams=getattr(args, "liang_grams", None),
        herb_aliases=getattr(args, "herb_aliases", None),
        term_overrides=getattr(args, "overrides", None),
    )
    if args.json:
        print(json.dumps({"out": str(args.out), "counts": res["counts"]}, ensure_ascii=False))
        return 0
    c = res["counts"]
    print(f"\n{APP_NAME} · 处方分析完成\n" + "-" * 52)
    print(f"方剂数      : {c['n_formulas']}")
    print(f"药物数      : {c['n_herbs']}    总用药次数: {c['n_records']}")
    print(f"关联规则    : {c['n_rules']} 条（支持度≥{args.min_support:.0%}，置信度≥{args.min_confidence:.0%}）")
    print(f"共现网络    : {c['n_nodes']} 节点 / {c['n_edges']} 边")
    if c.get("n_attr_herbs"):
        print(f"性味归经    : 匹配 {c['n_attr_herbs']} 味药（属性表可自定义 --herb-properties）；PMI 药对 {c.get('n_pmi_pairs', 0)} 对")
    if c.get("n_mie_pairs"):
        print(f"改进互信息  : {c['n_mie_pairs']} 对药对；核心药组 {c.get('n_core_groups', 0)} 个；候选新方 {c.get('n_new_formulas', 0)} 首")
    if getattr(args, "normalize_terms", False):
        print(f"术语规范化  : 匹配率 {c.get('term_match_rate', 0):.1%}；待复核 {c.get('n_needs_review', 0)} 条；"
              f"阻断方剂 {c.get('n_blocked_formulas', 0)} 首（已排除，见 {Path(args.out) / 'normalization' / 'normalization_report.md'}）")
    print("-" * 52)
    print("高频药物（前 10）:")
    _print_df(res["tables"].get("herb_frequency"), 10)
    if res["tables"].get("rules") is not None and not res["tables"]["rules"].empty:
        print("\n关联规则（按提升度前 8）:")
        _print_df(res["tables"]["rules"][["rule", "support", "confidence", "lift"]], 8)
    print(f"\n结果目录: {args.out}\nHTML 报告: {res['report']}")
    excel = Path(args.out) / "处方分析结果.xlsx"
    if excel.exists():
        print(f"Excel    : {excel}")
    docx = Path(args.out) / "处方分析报告.docx"
    if docx.exists():
        print(f"Word 报告: {docx}")
    return 0


def cmd_np_batch(args) -> int:
    from .pipeline import run_np_batch

    res = run_np_batch(
        spec_path=args.spec,
        out_dir=Path(args.out),
        pack_name=args.pack,
        hub_method=args.hub_method,
        hub_n=args.hub_n,
        ppi_score=args.ppi_score,
        top_pathways=args.top_pathways,
        fdr=args.fdr,
    )
    if args.json:
        print(json.dumps({"out": str(args.out), "jobs": res["rows"]}, ensure_ascii=False))
        return 0
    print(f"\n{APP_NAME} · 批量网络药理学分析完成")
    _print_df(res["summary"], 30)
    print(f"\n汇总表: {res['summary_path']}")
    return 0


def cmd_rx_normalize(args) -> int:
    from .rx import normalize as rxn

    res = rxn.normalize_file(
        input_path=args.input, out_dir=Path(args.out),
        extra_alias_path=getattr(args, "herb_aliases", None),
        overrides_path=getattr(args, "overrides", None),
        liang_grams=getattr(args, "liang_grams", None),
    )
    c = res["counts"]
    if args.json:
        print(json.dumps({"out": str(args.out), "counts": c, "report": str(res["report"])}, ensure_ascii=False))
        return (3 if (getattr(args, "fail_on_block", False) and c["n_blocked_formulas"] > 0) else 0)
    print(f"\n{APP_NAME} · 处方术语规范化完成\n" + "-" * 52)
    print(f"方剂数      : {c['n_formulas']}（放行 {c['n_pass_formulas']} / 阻断 {c['n_blocked_formulas']}）")
    print(f"用药记录    : {c['n_records']}    规范匹配率: {c['match_rate']:.1%}    待人工复核: {c['n_needs_review']} 条")
    print(f"药名匹配    : " + "、".join(f"{k}={v}" for k, v in res["records"]["match_type"].value_counts().items()))
    print(f"剂量状态    : " + ("、".join(f"{k}={v}" for k, v in res["records"]["dose_status"].value_counts().items())))
    if c["n_blocked_formulas"]:
        print(f"⚠ 禁忌阻断  : {c['n_blocked_formulas']} 首（ROUTE_BLOCKED_CONTRAINDICATION，未进入分析输入）")
        for _, r in res["contraindications"].drop_duplicates("formula_id").head(10).iterrows():
            print(f"   - {r['formula_name']}（{r['formula_id']}）：{r['rule_detail']} → {r['matched_herbs']}")
    if c["n_warnings"]:
        print(f"安全警告    : {c['n_warnings']} 条（见 safety_warnings.csv）")
    print("-" * 52)
    print(f"报告        : {res['report']}")
    print(f"分析输入    : {res['analysis_path']}（已排除阻断方剂）")
    print(f"审计明细    : {Path(args.out) / 'normalization_audit.csv'}")
    if getattr(args, "fail_on_block", False) and c["n_blocked_formulas"] > 0:
        return 3
    return 0


def cmd_rx_check(args) -> int:
    from .rx.core import check_formulas

    res = check_formulas(args.input, normalize=args.normalize_processing,
                         props_path=getattr(args, "herb_properties", None))
    if args.json:
        print(json.dumps({k: v for k, v in res.items() if k != "df"}, ensure_ascii=False, default=str))
        return 0
    print(f"\n{APP_NAME} · 处方数据体检：{res['path']}")
    print("-" * 52)
    print(f"方剂数      : {res['n_formulas']}")
    print(f"药物数      : {res['n_herbs']}    用药记录: {res['n_records']}    平均每方: {res['avg_herbs_per_formula']} 味")
    print(f"剂量信息    : {'有，' + str(res['n_dose_records']) + ' 条带剂量' if res['has_dose'] else '无（不影响频次/关联规则/聚类等分析）'}")
    print(f"性味归经匹配: {res['n_attr_matched']}/{res['n_herbs']} 味")
    if res["suspicious_herbs"]:
        print(f"可疑药名    : {'、'.join(res['suspicious_herbs'][:20])}（单字/含数字字母/过长，建议核对原表）")
    else:
        print("可疑药名    : 无")
    if res["missing_in_attr_table"]:
        print(f"属性表未收录: {'、'.join(res['missing_in_attr_table'][:30])}")
    print("高频前 10   : " + "、".join(f"{k}({v})" for k, v in list(res["top10"].items())[:10]))
    print("-" * 52)
    print("可继续执行： lingshu rx run --input " + str(args.input) + " --out ./rx_out")
    return 0


def cmd_manuscript(args) -> int:
    from .manuscript import build_manuscript

    try:
        res = build_manuscript(
            np_dir=args.np, rx_dir=args.rx, dock_dir=args.dock,
            out_dir=args.out, title=args.title, author=args.author,
            outline=getattr(args, "outline", None),
            examples=getattr(args, "examples", None),
            target_journal=getattr(args, "target_journal", None),
            refs=getattr(args, "refs", None),
            refs_text=getattr(args, "refs_text", None),
            refs_offline=bool(getattr(args, "refs_offline", False)),
        )
    except (ValueError, FileNotFoundError) as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 1
    if args.json:
        payload = {
            "out": str(res["out"]),
            "markdown": str(res["markdown"]),
            "docx": str(res["docx"]) if res["docx"] else None,
            "bibtex": str(res["bibtex"]),
            "n_figures": res["n_figures"],
            "n_tables": res["n_tables"],
            "writing_pack_md": str(res["writing_pack_md"]),
            "writing_pack_docx": str(res["writing_pack_docx"]) if res.get("writing_pack_docx") else None,
            "facts_csv": str(res["facts_csv"]),
            "materials_csv": str(res["materials_csv"]),
            "references_check_csv": str(res["references_check_csv"]),
            "claim_map_template_csv": str(res["claim_map_template_csv"]),
            "n_facts": res["n_facts"],
            "n_materials": res["n_materials"],
            "submission_skeleton_md": res.get("submission_skeleton_md"),
            "refs_styles_md": str(res["refs_styles_md"]) if res.get("refs_styles_md") else None,
            "submission_skeleton_docx": res.get("submission_skeleton_docx"),
            "refs_summary": res.get("refs_summary"),
            "refs_dir": str(res["refs_dir"]) if res.get("refs_dir") else None,
        }
        print(json.dumps(payload, ensure_ascii=False))
        return 0
    print(f"\n{APP_NAME} · 论文素材包")
    print(f"Markdown : {res['markdown']}")
    print(f"Word     : {res['docx'] if res['docx'] else '未生成（安装 python-docx 后可输出 .docx）'}")
    print(f"BibTeX   : {res['bibtex']}")
    if res.get("refs_styles_md"):
        print(f"多格式文献: {res['refs_styles_md']}（GB/T 7714 / Vancouver / APA 7 / AMA 11）")
    print(f"收录图片 : {res['n_figures']} 张；关键表格 : {res['n_tables']} 个")
    print(f"写作工作包: {res['writing_pack_md']}")
    if res.get("submission_skeleton_md"):
        print(f"投稿稿骨架: {res['submission_skeleton_md']}")
        if res.get("submission_skeleton_docx"):
            print(f"Word 投稿骨架: {res['submission_skeleton_docx']}")
    if res.get("writing_pack_docx"):
        print(f"Word 工作包: {res['writing_pack_docx']}")
    print(f"事实台账 : {res['facts_csv']}（{res['n_facts']} 条）")
    print(f"材料登记 : {res['materials_csv']}（{res['n_materials']} 份）")
    print(f"文献核验 : {res['references_check_csv']}")
    print(f"对照表模板: {res['claim_map_template_csv']}")
    if res.get("refs_summary"):
        rs = res["refs_summary"]["counts"]
        print(f"参考文献核验: {res['refs_dir']}（已核实 {rs['verified']} / 疑似吻合 {rs['probable']} / DOI 不符 {rs['mismatch']} / "
              f"DOI 查无此号 {rs['doi_not_found']} / 未检索到 {rs['not_found']} / 未核验 {rs['not_checked_offline'] + rs['network_error']}）")
    print(f"说明     : 方法/结果数字均取自运行 manifest 与 tables；写作时每个数字须引用事实台账 fact_id，不得编造文献。")
    return 0


def cmd_study(args) -> int:
    from .study import run_study

    herbs = _herbs(args.herbs) if args.herbs else []
    try:
        res = run_study(
            pack=args.pack,
            herbs=herbs,
            disease=args.disease,
            out=args.out,
            rx_input=args.rx_input,
            disease_genes=args.disease_genes,
            disease_merge=args.disease_merge,
            disease_max_targets=args.disease_targets,
            ob=args.ob,
            dl=args.dl,
            ppi_score=args.ppi_score,
            fdr=args.fdr,
            hub_method=args.hub_method,
            hub_n=args.hub_n,
            sensitivity=None if args.skip_sensitivity is None else (not args.skip_sensitivity),
            proximity=args.proximity,
            proximity_permutations=args.proximity_permutations,
            dock=args.dock,
            run_vina=args.run_vina,
            top_genes=args.top_genes,
            top_compounds=args.top_compounds,
            manuscript=not args.no_manuscript,
            title=args.title,
            outline=args.outline,
            examples=args.examples,
            target_journal=args.target_journal,
            refs=getattr(args, "refs", None),
            refs_text=getattr(args, "refs_text", None),
            refs_offline=bool(getattr(args, "refs_offline", False)),
            normalize_processing=args.normalize_processing,
            normalize_terms=args.normalize_terms,
            liang_grams=args.liang_grams,
            herb_aliases=args.herb_aliases,
            term_overrides=args.overrides,
            auto_pack=not getattr(args, "no_auto_pack", False),
            herbs_from_rx=getattr(args, "herbs_from_rx", None),
            level=getattr(args, "level", None),
        )
    except (RuntimeError, SystemExit, ValueError, FileNotFoundError) as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({
            "out": str(res["out"]),
            "steps": res["steps"],
            "outputs": res["outputs"],
            "summary_md": str(res["summary_md"]),
            "manifest": str(res["manifest"]),
        }, ensure_ascii=False))
        return 0
    print(f"\n{APP_NAME} · 一键工作流完成")
    print("-" * 52)
    for st in res["steps"]:
        print(f"  [{st['status']}] {st['step']}: {st['detail']}")
    print("-" * 52)
    print(f"汇总说明: {res['summary_md']}")
    print(f"结果目录: {res['out']}")
    return 0


def cmd_rx_to_np(args) -> int:
    from .datasets import load_pack
    from .pipeline import run_np_batch
    from .rx.bridge import build_rx_np_jobs, candidate_herbs_for_rx_np, normalize_herb_set

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    pack_spec = args.pack
    auto_info = None
    if getattr(args, "no_auto_pack", False):
        pack = load_pack(args.pack)
    else:
        from .sources.symmap import ensure_pack_for_herbs

        cand = normalize_herb_set(candidate_herbs_for_rx_np(
            args.rx_run, top_pairs=args.top_pairs, top_herbs=args.top_herbs,
            top_communities=args.top_communities, top_mie_core=args.top_mie_core,
            top_new_formulas=args.top_new_formulas,
        ))
        pack, auto_info = ensure_pack_for_herbs(
            args.pack, cand, auto=True, out_dir=out / "data_pack_symmap",
            ob=args.ob, dl=args.dl, workers=getattr(args, "workers", 4),
        )
        if auto_info:
            pack_spec = str(auto_info["out"])
            am = auto_info["meta"]
            print(f"[灵素·SymMap] 为联动候选药自动建包：{am['n_herbs']} 味 / {am['n_compounds']} 成分 / "
                  f"{am['n_pairs']} 条成分-靶点（免注册；未执行 DL 筛选，见 pack.json）")
    res = build_rx_np_jobs(
        args.rx_run, pack.herb_names(), args.disease,
        top_pairs=args.top_pairs, top_herbs=args.top_herbs, top_communities=args.top_communities,
        top_mie_core=getattr(args, "top_mie_core", 5), top_new_formulas=getattr(args, "top_new_formulas", 0),
    )
    jobs = res["jobs"]
    jobs_path = out / "jobs.csv"
    jobs.to_csv(jobs_path, index=False, encoding="utf-8-sig")
    if args.json and args.spec_only:
        print(json.dumps({"jobs": str(jobs_path), "n_jobs": len(jobs), "notes": res["notes"]}, ensure_ascii=False))
        return 0 if len(jobs) else 2
    print(f"\n{APP_NAME} · 处方 → 网络药理学 任务生成（数据包：{pack_spec}）")
    print(f"处方药 {res['n_rx_herbs']} 味，数据包覆盖 {len(res['matched_herbs'])} 味；生成任务 {len(jobs)} 条")
    if not jobs.empty:
        _print_df(jobs, 30)
    for n in res["notes"]:
        print("提示：" + n)
    print(f"任务表: {jobs_path}")
    if jobs.empty or args.spec_only:
        if not jobs.empty:
            print(f"下一步： lingshu np batch --spec {jobs_path} --pack {pack_spec} --out {out / 'batch'}")
        return 0 if len(jobs) else 2
    br = run_np_batch(
        jobs_path, out / "batch", pack_name=pack_spec,
        hub_method=args.hub_method, hub_n=args.hub_n,
    )
    print(f"\n批量汇总: {br['summary_path']}\n子目录  : {out / 'batch'}")
    return 0


def cmd_np_benchmark(args) -> int:
    from .benchmark import run_benchmark

    try:
        res = run_benchmark(
            args.run, args.ref, args.out, kind=args.kind, ref_col=args.ref_col,
        )
    except Exception as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({
            "out": res["out"], "summary_path": res["summary_path"], "report_path": res["report_path"],
            "summary": res["summary"].to_dict("records"),
        }, ensure_ascii=False))
        return 0
    print(f"\n{APP_NAME} · 跨工具结果对照（kind={args.kind}）")
    _print_df(res["summary"], 20)
    print(f"汇总表  : {res['summary_path']}")
    print(f"报告    : {res['report_path']}")
    print("提示：参考集被视为参考标准时 precision/recall/F1 才有意义；不同平台数据版本/筛选口径不同，"
          "差异需逐项解释，不能简单判定谁对谁错。")
    return 0


def cmd_rx_demo(args) -> int:
    import shutil

    from .config import data_file

    src = data_file("formulas_insomnia.csv")
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    # 导出可复用的示例处方文件，方便继续 study --rx-input 或替换成自己的数据做对比
    target = out_dir / "demo_input.csv"
    try:
        if Path(src).resolve() != target.resolve():
            shutil.copyfile(src, target)
    except OSError:
        pass
    args.input = str(src)
    return cmd_rx(args)


def cmd_np_sensitivity(args) -> int:
    from .np.sensitivity import run_sensitivity

    res = run_sensitivity(
        pack_name=args.pack,
        herbs=_herbs(args.herbs) if args.herbs else None,
        disease=args.disease,
        out=Path(args.out),
        disease_genes=args.disease_genes,
        disease_merge=args.disease_merge,
        ob=args.ob,
        dl=args.dl,
        ppi_score=args.ppi_score,
        hub_method=args.hub_method,
        hub_n=args.hub_n,
        fdr=args.fdr,
    )
    if args.json:
        print(json.dumps({"out": str(args.out), "table": str(res["table_path"])}, ensure_ascii=False))
        return 0
    print(f"\n{APP_NAME} · 参数敏感性分析")
    _print_df(res["table"], 20)
    print(f"\n结果表: {res['table_path']}\n说明: {Path(args.out) / 'sensitivity.md'}")
    return 0


def cmd_np_dock(args) -> int:
    from .np.dock import prep_docking

    run_dir = Path(args.run) if args.run else None
    hub_csv = (run_dir / "tables" / "hub_genes.csv") if run_dir else None
    comp_csv = Path(args.compounds) if args.compounds else None
    if comp_csv is None and run_dir:
        cand = run_dir / "tables" / "compounds.csv"
        comp_csv = cand if cand.exists() else None
    res = prep_docking(
        out=Path(args.out),
        genes=_herbs(args.genes) if args.genes else None,
        compounds_csv=comp_csv,
        hub_csv=hub_csv,
        top_genes=args.top_genes,
        top_compounds=args.top_compounds,
        max_resolution=args.max_resolution,
        run=args.run_vina,
        exhaustiveness=getattr(args, "exhaustiveness", 16),
        n_poses=getattr(args, "n_poses", 9),
        resume=getattr(args, "resume", False),
        jobs=getattr(args, "jobs", 1),
    )
    if args.json:
        print(json.dumps({"out": str(args.out), "pairs": len(res["summary"]),
                          "setup": str(res["summary_path"])}, ensure_ascii=False))
        return 0
    print(f"\n{APP_NAME} · 分子对接输入准备完成")
    _print_df(res["summary"], 10)
    print(f"\n对接目录: {res['docking_dir']}\n配置表  : {res['summary_path']}\n脚本    : {res['script']}")
    if res.get("executed"):
        print("对接已实际执行，下一步可运行： lingshu np dock-analyze --dir " + str(res["out"]))
    if not res["vina_found"] and not res.get("obabel_found"):
        print("提示：本机未检测到 AutoDock Vina / OpenBabel，已生成输入文件与运行脚本；"
              "装好后进入对接目录执行 bash run_dock.sh")
    return 0


def cmd_np_redock(args) -> int:
    from .np.dock_results import validate_redock

    res = validate_redock(args.dir, out_dir=args.out)
    if args.json:
        print(json.dumps({k: v for k, v in res.items() if k != "rows"}, ensure_ascii=False, default=str))
    else:
        print(res.get("md_body") or "未找到 redock/redock_setup.csv：请先运行 lingshu np dock")
        if res.get("csv"):
            print("已输出：" + str(res["csv"]))
    return 0


def cmd_np_dock_analyze(args) -> int:
    from .np.dock_results import analyze_docking

    res = analyze_docking(args.dir, out_dir=args.out, make_figures=not args.no_figures)
    if args.json:
        print(json.dumps({"out": str(res["out_dir"]), "pairs": res["n_pairs"], "ok": res["n_ok"],
                          "results": str(res["results_path"])}, ensure_ascii=False))
        return 0
    print(f"\n{APP_NAME} · 分子对接结果分析完成（成功解析 {res['n_ok']}/{res['n_pairs']} 对）")
    df = res["results"]
    cols = [c for c in ("gene", "compound", "best_affinity_kcal_mol", "n_poses",
                        "hbond_residues", "hydrophobic_residues") if c in df.columns]
    if cols:
        _print_df(df[cols].head(20), 20)
    print(f"\n结果表  : {res['results_path']}\n报告    : {res['report_path']}\n图目录  : {res['out_dir'] / 'interactions'}")
    return 0


def cmd_np_fingerprint(args) -> int:
    from .np.fingerprint import build_fingerprint

    res = build_fingerprint(args.results, args.out)
    if args.json:
        print(json.dumps(res, ensure_ascii=False))
        return 0
    print(f"\n{APP_NAME} · 结果指纹")
    print("-" * 52)
    print(f"{res['n_counts']} 个关键数字、{res['n_sources']} 条数据源、{res['n_files']} 个文件哈希")
    print(f"输出：{res['out']}")
    return 0


def cmd_np_audit(args) -> int:
    from .np.audit import run_audit

    res = run_audit(args.results, args.paper, args.out, args.extra or ())
    if args.json:
        print(json.dumps(res, ensure_ascii=False, default=str))
        return 0 if res["ok"] else 1
    print(f"\n{APP_NAME} · 论文核验")
    print("-" * 52)
    print(f"论文：{res['paper']}")
    print(f"台账：{res['ledger']['tables']} 张表 / {res['ledger']['genes']} 个基因 / "
          f"{res['ledger']['pathways']} 条通路 / {res['ledger']['compounds']} 个成分")
    print(f"结论：{res['grade']} 级   可溯源 {res['n_green']}、待核 {res['n_yellow']}、"
          f"红线 {res['n_red']}、豁免 {res['n_exempt']}（可溯源率 {res['rate']:.1%}）")
    print(f"\n报告：{res['report']}\n明细：{res['detail']}")
    return 0 if res["ok"] else 1


def cmd_np_proximity(args) -> int:
    from .np.proximity import run_proximity

    res = run_proximity(
        out=args.out,
        run_dir=args.run,
        herb_targets_file=args.herb_targets,
        disease_gene_files=args.disease_genes,
        ppi_edges=args.ppi_edges,
        ppi_score=args.ppi_score,
        permutations=args.permutations,
        seed=args.seed,
        disease_merge=args.disease_merge,
        universe_size=args.universe_size,
    )
    sm = res["summary"]
    if args.json:
        print(json.dumps({"out": str(res["out"]), "summary": sm,
                          "table": str(res["table_path"]), "report": str(res["report"])},
                         ensure_ascii=False))
        return 0
    print(f"\n{APP_NAME} · 网络邻近度分析完成")
    print("-" * 52)
    print(f"药材靶点 {sm['n_herb_targets']} 个；疾病靶点 {sm['n_disease_targets']} 个；重合 {sm['n_overlap']} 个")
    print(f"PPI 网络：{sm['n_network_nodes']} 节点 / {sm['n_network_edges']} 边")
    print(f"平均最近距离 d(A,B) = {sm['d_ab']}（随机 {sm['null_mean_d_ab']} ± {sm['null_sd_d_ab']}）"
          f"  z = {sm['z_d_ab']}  p = {sm['p_d_ab']}")
    print(f"分离度 s = {sm['separation']}（随机 {sm['null_mean_separation']} ± {sm['null_sd_separation']}）"
          f"  z = {sm['z_separation']}  p = {sm['p_separation']}")
    _op = sm.get("overlap_hypergeom_p")
    _op_s = ("NA" if _op is None else (f"{_op:.2e}" if float(_op) < 1e-4 else f"{float(_op):.4f}"))
    print(f"重合靶点 {sm['n_overlap']}：超几何 p = {_op_s}，富集倍数 {sm['overlap_fold_enrichment']}")
    if sm.get("design_limited"):
        print(f"注意：疾病靶点占网络节点 {sm['disease_coverage'] * 100:.1f}%，置换检验零分布失真，"
              "请勿引用 z/p，优先看超几何检验或缩小疾病靶点集合后重跑")
    print(f"结论：{sm['interpretation']}")
    print(f"\n结果表: {res['table_path']}\n报告  : {res['report']}")
    return 0


def cmd_ui(args) -> int:
    from .ui import serve

    serve(host=args.host, port=args.port, open_browser=not args.no_browser)
    return 0


def cmd_data(args) -> int:
    if args.data_cmd == "list":
        print(f"内置数据包：{list_builtin_packs()}")
        return 0
    if args.data_cmd == "auto":
        from .sources.symmap import SymMapError, build_pack

        try:
            res = build_pack(
                herbs=[h.strip() for h in str(args.herbs).replace("，", ",").split(",") if h.strip()],
                out=args.out, ob=args.ob, dl=args.dl,
                include_ob_missing=getattr(args, "include_ob_missing", False),
                max_ingredients=getattr(args, "max_ingredients", None),
                workers=getattr(args, "workers", 4),
            )
        except SymMapError as exc:
            print(f"[错误] {exc}", file=sys.stderr)
            return 1
        meta = res["meta"]
        if getattr(args, "json", False):
            print(json.dumps({"out": str(res["out"]), "meta": meta}, ensure_ascii=False, default=str))
            return 0
        print(f"SymMap 自动数据包已生成：{res['out']}")
        print(f"  药材 {meta['n_herbs']} 味；成分 {meta['n_compounds']} 个；成分-靶点 {meta['n_pairs']} 条；"
              f"无靶点成分 {meta['n_compounds_without_targets']} 个")
        if meta.get("unresolved_herbs"):
            print(f"  未检索到（已跳过）：{'、'.join(meta['unresolved_herbs'])}")
        print("  注意：SymMap 不提供 DL 字段，本自动包未执行 DL 筛选（详见 pack.json 的 filters）")
        print(f"  下一步：lingshu np run --pack {res['out']} --herbs {args.herbs} --disease \"diabetic nephropathy\" --out ./out")
        return 0
    if args.data_cmd == "import":
        from .sources.importer import import_tables

        pack = import_tables(
            paths=args.files,
            out_dir=args.out,
            pack_name=args.name,
            source=args.source,
            herb=args.herb,
            preset=getattr(args, "preset", "auto"),
        )
        print(f"数据包已生成：{args.out}")
        print(f"  药材 {len(pack.herb_names())} 味；成分 {len(pack.compounds)} 个；成分-靶点 {len(pack.compound_targets)} 条")
        print(f"  建议下一步：lingshu np check --pack {args.out}   （先做数据体检）")
        return 0
    return 1


def cmd_checklist(args) -> int:
    from . import checklist

    if getattr(args, "study", None):
        dirs = checklist.discover(args.study)
    else:
        dirs = {k: None for k in ("study", "rx", "np", "sensitivity", "proximity", "dock", "wet", "manuscript")}
        if not any(getattr(args, k, None) for k in ("rx", "np", "wet", "dock", "sensitivity", "proximity", "manuscript")):
            dirs = checklist.discover(".")
    for key in ("rx", "np", "wet", "dock", "sensitivity", "proximity", "manuscript"):
        v = getattr(args, key, None)
        if v:
            dirs[key] = Path(v)
    rows = checklist.run_checklist(dirs)
    cnt = checklist.summarize(rows)
    out = checklist.write_checklist(dirs, getattr(args, "out", None))
    if getattr(args, "json", False):
        print(json.dumps({"report": str(out), "summary": cnt, "checks": rows}, ensure_ascii=False, default=str))
        return 0
    print(f"\n{APP_NAME} · 科研流程与报告规范自检")
    print("-" * 52)
    print(f"有证据 {cnt['ok']} 项 | 需人工确认 {cnt['manual']} 项 | 缺证据 {cnt['missing']} 项 | 不适用 {cnt['na']} 项")
    todo = [r for r in rows if r["status"] in ("missing", "manual")]
    for r in todo[:12]:
        print(f"  {'[缺]' if r['status'] == 'missing' else '[确认]'} {r['stage']} · {r['item']}")
    if len(todo) > 12:
        print(f"  … 其余 {len(todo) - 12} 项见报告")
    print("-" * 52)
    print(f"报告：{out}")
    return 0


def cmd_wet(args) -> int:
    from . import wet

    if args.wet_cmd == "validate":
        res = wet.run_validation(args.project, calibration=args.calibration, precision=args.precision,
                                 recovery=args.recovery, analyte=args.analyte, alpha=args.alpha)
        if getattr(args, "json", False):
            print(json.dumps({
                "project": str(res["project"]), "report": str(res["report"]),
                "outliers": int(len(res["outliers_df"])), "review_flags": res["review_flags"],
                "tables": {k: (v.to_dict(orient="records") if hasattr(v, "to_dict") else v)
                           for k, v in res["tables"].items()},
            }, ensure_ascii=False, default=str))
            return 0
        print(f"\n{APP_NAME} · 湿实验方法学验证完成\n" + "-" * 52)
        t = res["tables"]
        if "slope" in t:
            print(f"标准曲线    : y = {t['slope']:.6g} x + {t['intercept']:.6g}；R² = {t['r2']:.4f}；"
                  f"LOD = {('NA' if t['lod'] is None else format(t['lod'], '.4g'))}；LOQ = {('NA' if t['loq'] is None else format(t['loq'], '.4g'))}")
        if "precision" in t:
            print(f"精密度      : {len(t['precision'])} 个浓度组；" +
                  "；".join(f"{r['concentration']:g}: RSD {r['rsd_pct']:.2f}%" for _, r in t["precision"].iterrows()))
        if "recovery" in t:
            print(f"回收率      : " + "；".join(f"{r['level']}: {r['mean_recovery_pct']:.1f}% (RSD {r['rsd_pct']:.2f}%)"
                                              for _, r in t["recovery"].iterrows()))
        print(f"异常值提示  : {len(res['outliers_df'])} 个（Grubbs，仅提示不剔除；见 derived/outliers.csv）")
        if res["review_flags"]:
            print("提示        : " + "；".join(res["review_flags"]))
        print("-" * 52)
        print(f"报告        : {res['report']}")
        print(f"原始数据    : {res['project'] / 'raw'}（只读副本 + SHA-256）")
        print(f"审计日志    : {res['project'] / 'audit_log.jsonl'}")
        return 0
    if args.wet_cmd == "review":
        rec = wet.review_outlier(args.project, args.outlier, args.decision, args.reason, args.reviewer)
        if getattr(args, "json", False):
            print(json.dumps(rec, ensure_ascii=False, default=str))
            return 0
        print(f"已记录人工审核：{rec['outlier_id']} → {rec['decision']}（审核人：{rec['reviewer'] or '未填写'}）")
        print(f"审计日志：{Path(args.project) / 'audit_log.jsonl'}")
        return 0
    if args.wet_cmd == "import":
        rec = wet.register_raw(args.project, args.file, kind=args.kind)
        print(f"已登记原始文件：{rec['raw_file']}（SHA-256 {rec['sha256'][:16]}…，只读）")
        return 0
    if args.wet_cmd == "log":
        p = Path(args.project) / "audit_log.jsonl"
        if not p.exists():
            print(f"未找到审计日志：{p}")
            return 1
        lines = p.read_text("utf-8").splitlines()
        for ln in lines[-args.last:]:
            ev = json.loads(ln)
            print(f"{ev.get('time')}  {ev.get('action')}  " + json.dumps({k: v for k, v in ev.items() if k not in ('time', 'action', 'version')}, ensure_ascii=False)[:180])
        return 0
    return 1


def cmd_doctor(args) -> int:
    """体检：检查网络、关键 API 与缓存状态。"""
    from .cache import cache_dir
    from .sources import chembl, genesets, opentargets, string

    rows = []
    checks = [
        ("STRING", lambda: string.version()),
        ("Open Targets", lambda: (opentargets.resolve_disease("type 2 diabetes") or {}).get("id", "?")),
        ("ChEMBL", lambda: (chembl.molecule_by_smiles("C1=CC(=C(C=C1C2=C(C(=O)C3=C(C=C(C=C3O2)O)O)O)O)O") or {}).get(
            "chembl_id", "?"
        )),
        ("GO/KEGG 基因集", lambda: len(genesets.load_library("KEGG").terms)),
    ]
    for name, fn in checks:
        try:
            rows.append({"组件": name, "状态": "OK", "详情": str(fn())})
        except Exception as exc:
            rows.append({"组件": name, "状态": "FAIL", "详情": str(exc)[:80]})
    # 可选依赖（不影响主流程；缺失时给安装提示）
    for mod, label, hint in [
        ("docx", "python-docx（Word 报告/读取 .docx）", "pip install python-docx"),
        ("pdfplumber", "pdfplumber（PDF 反向核查）", "pip install 'lingshu[pdf]' 或 pip install pdfplumber"),
    ]:
        try:
            __import__(mod)
            rows.append({"组件": label, "状态": "OK", "详情": "已安装"})
        except Exception:
            rows.append({"组件": label, "状态": "WARN", "详情": f"未安装（可选）：{hint}"})
    cache_note = ""
    try:
        cdir = cache_dir()
        cache_note = str(cdir)
        if os.name == "nt":
            from .config import is_c_drive
            cwd = Path.cwd()
            ok = (not is_c_drive(cwd)) and (not is_c_drive(cdir))
            rows.insert(0, {
                "组件": "Windows 非 C 盘保护",
                "状态": "OK" if ok else "FAIL",
                "详情": f"当前目录={cwd}；缓存={cdir}",
            })
    except Exception as exc:
        cache_note = f"不可用：{exc}"
        rows.insert(0, {"组件": "Windows 非 C 盘保护", "状态": "FAIL", "详情": str(exc)[:120]})
    df = pd.DataFrame(rows)
    install_dir = Path(__file__).resolve().parent.parent
    print(f"{APP_NAME} v{VERSION} 环境体检")
    print(f"安装位置：{install_dir}")
    print(f"当前目录：{Path.cwd()}")
    _print_df(df, 12)
    print(f"\n缓存目录：{cache_note}")
    return 0 if df["状态"].isin(["OK", "WARN"]).all() else 2


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="lingshu",
        description=f"{APP_NAME}（{APP_CN}）— 开源中药科研引擎：网络药理学 · 处方分析 · 药用植物 · 原创性自检 · 中医诊疗逻辑 · 民族医药 · 参考文献核验 · 投稿前总检 · 论文反向核查 · 开放获取 · 文化资源保护",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""常用示例：
  lingshu np demo --disease "diabetic nephropathy" --out ./out
  lingshu np run --pack ./my_pack --herbs 黄芪,丹参 --disease "diabetic nephropathy" --out ./out
  lingshu rx run --input formulas.csv --out ./rx_out
  lingshu data import --files tcmsp_ingredients.xlsx tcmsp_targets.xlsx --out ./my_pack
  lingshu doctor""",
    )
    ap.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION}")
    ap.add_argument("--json", action="store_true", help="输出 JSON 摘要（供 AI/脚本调用）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    ac = sub.add_parser("activate", help="激活灵素：使用作者 Schvinkk · ZFluentK 发放的兑换码（免费非商业）")
    ac.add_argument("--code", required=True, help="兑换码，格式 SF-XXXX-XXXX-XXXX-XXXX")
    ac.set_defaults(func=cmd_activate)
    stt = sub.add_parser("status", aliases=["license"], help="查看灵素激活状态 / 有效期 / 作者与许可")
    stt.add_argument("--json", action="store_true")
    stt.set_defaults(func=cmd_status)

    pv = sub.add_parser("provenance", help="原创标识核验：检查报告/文档是否带灵素水印（Schvinkk · ZFluentK / kk-lingshu）")
    pv.add_argument("--file", required=True, help="待校验文件（.md/.html/.docx/.txt 等）")
    pv.add_argument("--json", action="store_true", help="输出 JSON")
    pv.set_defaults(func=cmd_provenance)

    ms = sub.add_parser("manuscript", help="论文素材包：汇总 np/rx/dock 结果生成中文论文草稿(md/docx)、参考文献与图表副本")
    ms.add_argument("--np", help="网络药理学输出目录")
    ms.add_argument("--rx", help="处方分析输出目录")
    ms.add_argument("--dock", help="对接结果目录（含 analysis/docking_results.csv）")
    ms.add_argument("--out", default="./manuscript", help="输出目录")
    ms.add_argument("--title", help="论文题目（默认自动生成）")
    ms.add_argument("--author")
    ms.add_argument("--outline", default=None, help="作者论文大纲/思路文件（md/txt/docx/pdf）")
    ms.add_argument("--examples", nargs="+", default=None, help="参考例文（可多个；md/txt/docx/pdf；只抽取结构，不复制原文）")
    ms.add_argument("--target-journal", default=None, help="目标期刊/写作要求（可选）")
    ms.add_argument("--refs", default=None, help="作者提供的参考文献（.bib/.ris/.md/.txt/.docx/.csv/.xlsx），随素材包做 Crossref 核验")
    ms.add_argument("--refs-text", default=None, help="正文/初稿文件（.md/.txt/.docx），核对 [n] 引用编号")
    ms.add_argument("--refs-offline", action="store_true", help="参考文献核验只做结构检查，不联网")
    ms.add_argument("--json", action="store_true")
    ms.set_defaults(func=cmd_manuscript)

    # --- 网络药理学 ---
    np_ = sub.add_parser("np", help="网络药理学分析")
    np_sub = np_.add_subparsers(dest="np_cmd", required=True)
    for name, helptext in (("run", "运行完整流程"), ("demo", "用内置示例数据跑一遍")):
        p = np_sub.add_parser(name, help=helptext)
        p.add_argument("--pack", default="demo_huangqi_danshen", help="数据包名或目录（默认内置示例包）")
        p.add_argument("--herbs", default="", help="药材中文名，逗号分隔（默认整包）")
        p.add_argument("--disease", default="diabetic nephropathy", help="疾病名（Open Targets 可解析）")
        p.add_argument("--disease-genes", nargs="+", default=None,
                       help="自备疾病基因列表文件（txt/csv/xlsx，可多个），可替代在线检索")
        p.add_argument("--disease-merge", choices=["union", "intersection"], default="union",
                       help="多个基因文件的合并方式：并集（默认）/ 交集")
        p.add_argument("--hub-method", default="mcc", choices=[
            "mcc", "mnc", "dmnc", "epc", "degree", "betweenness", "bottleneck",
            "closeness", "eccentricity", "radiality", "stress", "clustering", "consensus"],
            help="枢纽基因排序指标（CytoHubba 12 指标，或 consensus 多指标投票）")
        p.add_argument("--out", default="./lingshu_out", help="输出目录")
        p.add_argument("--ob", type=float, default=DEFAULTS.ob_cutoff)
        p.add_argument("--dl", type=float, default=DEFAULTS.dl_cutoff)
        p.add_argument("--ppi-score", type=int, default=DEFAULTS.ppi_score, help="STRING 置信度 ×1000（400=0.4）")
        p.add_argument("--top-pathways", type=int, default=DEFAULTS.top_pathways)
        p.add_argument("--hub-n", type=int, default=DEFAULTS.hub_top_n)
        p.add_argument("--disease-targets", type=int, default=1200, help="保留的疾病靶点数（按 Open Targets 评分排序）")
        p.add_argument("--fdr", type=float, default=DEFAULTS.fdr_alpha)
        p.add_argument("--title", default="中药网络药理学分析报告")
        p.add_argument("--drop-missing", action="store_true",
                       help="严格丢弃 OB/DL 缺失的成分（默认保留并在表中标记）")
        p.add_argument("--drop-review", action="store_true",
                       help="删除被标记为需人工复核的成分（初级代谢物/溶剂/疑似跨药材错配，见 tables/compound_review.csv）")
        p.add_argument("--compare-review", action="store_true",
                       help="双口径对照：主口径跑完后再以「剔除复核成分」的严格口径重跑一套，"
                            "生成 review_compare.md / tables/review_compare.csv / figures/10_review_compare.png（结果在 review_strict/）")
        p.add_argument("--verify-enrichr", action="store_true",
                       help="用 Enrichr 在线服务交叉验证富集结果（写入 tables/enrichr_check.csv）")
        p.add_argument("--libraries", default="GO_BP,GO_CC,GO_MF,KEGG",
                       help="富集基因集库，逗号分隔，可选 GO_BP,GO_CC,GO_MF,KEGG,Reactome")
        p.add_argument("--no-auto-pack", action="store_true",
                       help="关闭自动补建：默认当数据包缺少所需药味时，自动从 SymMap 公开接口构建（免注册）")
        p.set_defaults(func=cmd_np)

    ck = np_sub.add_parser("check", help="数据包体检：成分/靶点/覆盖率/阈值通过率质量检查（不联网）")
    ck.add_argument("--pack", default="demo_huangqi_danshen", help="数据包名或目录")
    ck.add_argument("--herbs", default="", help="只检查其中若干味药（逗号分隔）")
    ck.add_argument("--ob", type=float, default=30.0, help="OB 阈值（默认 30）")
    ck.add_argument("--dl", type=float, default=0.18, help="DL 阈值（默认 0.18）")
    ck.add_argument("--json", action="store_true")
    ck.set_defaults(func=cmd_np_check)

    b = np_sub.add_parser("batch", help="批量：一份任务表跑多组药材×疾病，输出对比矩阵")
    b.add_argument("--spec", required=True, help="任务表 CSV，列：name, herbs, disease")
    b.add_argument("--out", default="./lingshu_batch", help="输出目录")
    b.add_argument("--pack", default="demo_huangqi_danshen")
    b.add_argument("--hub-method", default="mcc")
    b.add_argument("--hub-n", type=int, default=DEFAULTS.hub_top_n)
    b.add_argument("--ppi-score", type=int, default=DEFAULTS.ppi_score)
    b.add_argument("--top-pathways", type=int, default=DEFAULTS.top_pathways)
    b.add_argument("--fdr", type=float, default=DEFAULTS.fdr_alpha)
    b.set_defaults(func=cmd_np_batch)

    sen = np_sub.add_parser("sensitivity", help="参数敏感性分析：换阈值/PPI 置信度，看结论稳不稳")
    sen.add_argument("--pack", default="demo_huangqi_danshen")
    sen.add_argument("--herbs", default="")
    sen.add_argument("--disease", default="diabetic nephropathy")
    sen.add_argument("--disease-genes", nargs="+", default=None)
    sen.add_argument("--disease-merge", choices=["union", "intersection"], default="union")
    sen.add_argument("--out", default="./lingshu_sensitivity")
    sen.add_argument("--ob", type=float, default=DEFAULTS.ob_cutoff)
    sen.add_argument("--dl", type=float, default=DEFAULTS.dl_cutoff)
    sen.add_argument("--ppi-score", type=int, default=DEFAULTS.ppi_score)
    sen.add_argument("--hub-method", default="mcc")
    sen.add_argument("--hub-n", type=int, default=DEFAULTS.hub_top_n)
    sen.add_argument("--fdr", type=float, default=DEFAULTS.fdr_alpha)
    sen.set_defaults(func=cmd_np_sensitivity)

    bm = np_sub.add_parser("benchmark", help="跨工具结果对照：把灵素结果与其他平台/论文参考基因列表或成分列表做集合比较")
    bm.add_argument("--run", required=True, help="灵素 np 输出目录（读 tables/ 下的结果表）")
    bm.add_argument("--ref", action="append", required=True, help="参考集，格式 名称=文件路径（csv/xlsx/txt），可重复多次")
    bm.add_argument("--kind", default="shared_targets",
                    choices=["shared_targets", "disease_targets", "ppi_nodes", "hub_genes", "compounds"],
                    help="比较口径（默认 shared_targets：共同靶点基因集）")
    bm.add_argument("--ref-col", default=None, help="参考文件的列名（默认自动识别 gene/target/symbol 等常见列名）")
    bm.add_argument("--out", default="./lingshu_benchmark", help="输出目录（summary/report/差异清单）")
    bm.add_argument("--json", action="store_true")
    bm.set_defaults(func=cmd_np_benchmark)

    dk = np_sub.add_parser("dock", help="分子对接输入准备（UniProt→PDB→Vina 配置，可选调用本机 vina）")
    dk.add_argument("--run", default=None, help="网络药理学结果目录（读 tables/hub_genes.csv 与 compounds.csv）")
    dk.add_argument("--genes", default="", help="直接指定基因（逗号分隔），优先于 --run")
    dk.add_argument("--compounds", default=None, help="成分表 CSV（默认用 --run 目录里的 tables/compounds.csv）")
    dk.add_argument("--out", default="./lingshu_dock")
    dk.add_argument("--top-genes", type=int, default=5)
    dk.add_argument("--top-compounds", type=int, default=5)
    dk.add_argument("--max-resolution", type=float, default=3.0)
    dk.add_argument("--run-vina", action="store_true", help="本机装有 vina/obabel 时直接执行对接")
    dk.add_argument("--exhaustiveness", type=int, default=16, help="Vina 搜索穷举度（默认 16；越大越精确也越慢）")
    dk.add_argument("--n-poses", type=int, default=9, help="输出构象数（默认 9）")
    dk.add_argument("--resume", action="store_true", help="续跑：跳过已有 *_out.pdbqt 的配对")
    dk.add_argument("--jobs", type=int, default=1, help="并行线程数（Python Vina 回退路径；默认 1）")
    dk.set_defaults(func=cmd_np_dock)

    rd = np_sub.add_parser("redock", help="重对接（阳性对照）验证：共晶配体再对接 RMSD ≤ 2.0 Å 才算流程通过")
    rd.add_argument("--dir", required=True, help="对接目录（含 redock/redock_setup.csv，或它的上级输出目录）")
    rd.add_argument("--out", default=None, help="输出目录（默认 <对接目录>/analysis）")
    rd.add_argument("--json", action="store_true")
    rd.set_defaults(func=cmd_np_redock)

    da = np_sub.add_parser("dock-analyze", help="解析对接结果：亲和力汇总 + 残基接触表 + 2D 相互作用图")
    da.add_argument("--dir", required=True, help="对接目录（含 docking_setup.csv，或它的上级输出目录）")
    da.add_argument("--out", default=None, help="输出目录（默认 <对接目录>/analysis）")
    da.add_argument("--no-figures", action="store_true", help="只出表，不画图")
    da.add_argument("--json", action="store_true")
    da.set_defaults(func=cmd_np_dock_analyze)

    px = np_sub.add_parser("proximity", help="网络邻近度：药材靶点与疾病靶点在 PPI 网络上是否显著靠近（置换检验）")
    px.add_argument("--run", default=None, help="网络药理学结果目录（读取 compound_targets.csv 与 disease_targets.csv）")
    px.add_argument("--herb-targets", default=None, help="药材/成分靶点基因文件（txt/csv/xlsx，配 --disease-genes 使用）")
    px.add_argument("--disease-genes", nargs="+", default=None, help="疾病靶点基因文件（可多个）")
    px.add_argument("--disease-merge", choices=["union", "intersection"], default="union")
    px.add_argument("--ppi-edges", default=None, help="本地 PPI 边表 CSV（列 preferredName_A/preferredName_B 或 source/target）")
    px.add_argument("--ppi-score", type=int, default=DEFAULTS.ppi_score, help="STRING 置信度阈值 ×1000（默认 400）")
    px.add_argument("--permutations", type=int, default=1000, help="随机置换次数（默认 1000）")
    px.add_argument("--seed", type=int, default=42, help="随机种子（默认 42）")
    px.add_argument("--universe-size", type=int, default=20000,
                    help="重合靶点超几何检验的背景基因数（默认 20000，约人类蛋白编码基因数）")
    px.add_argument("--out", default="./lingshu_proximity", help="输出目录")
    px.add_argument("--json", action="store_true")
    px.set_defaults(func=cmd_np_proximity)

    au = np_sub.add_parser("audit", help="论文核验：论文里的数字/基因/通路逐条对回结果台账，找出无来源内容")
    au.add_argument("--results", required=True, help="网络药理学结果目录（含 run_manifest.json 与 tables/）")
    au.add_argument("--paper", required=True, help="论文文件（docx/md/txt），也可传目录（自动找 论文.docx）")
    au.add_argument("--out", default=None, help="核验报告输出目录（默认 结果目录/论文核验）")
    au.add_argument("--extra", nargs="+", default=None,
                    help="额外台账目录（如敏感性分析输出），其中的表也参与核验")
    au.add_argument("--json", action="store_true")
    au.set_defaults(func=cmd_np_audit)

    fp = np_sub.add_parser("fingerprint", help="结果指纹：把一次运行压成一页纸（关键数字/参数/数据源/文件哈希/复现命令）")
    fp.add_argument("--results", required=True, help="网络药理学结果目录（含 run_manifest.json）")
    fp.add_argument("--out", default=None, help="输出文件（默认 结果目录/结果指纹.md）")
    fp.add_argument("--json", action="store_true")
    fp.set_defaults(func=cmd_np_fingerprint)

    # --- 处方分析 ---
    rx = sub.add_parser("rx", help="中药处方分析（频次/关联规则/聚类/共现网络）")
    rx_sub = rx.add_subparsers(dest="rx_cmd", required=True)
    r = rx_sub.add_parser("run", help="运行处方分析")
    r.add_argument("--input", required=True, help="方剂数据（csv/xlsx，长表或宽表）")
    r.add_argument("--out", default="./lingshu_rx", help="输出目录")
    r.add_argument("--min-support", type=float, default=0.10, help="最小支持度（0-1）")
    r.add_argument("--min-confidence", type=float, default=0.60, help="最小置信度（0-1）")
    r.add_argument("--min-lift", type=float, default=1.0, help="最小提升度")
    r.add_argument("--min-count", type=int, default=3, help="共现网络最小共现次数")
    r.add_argument("--top", type=int, default=40, help="纳入分析的高频药物数")
    r.add_argument("--title", default="中药处方用药规律分析报告")
    r.add_argument("--herb-properties", default=None,
                   help="性味归经属性表 CSV（列：herb,properties,meridian,class_cn；默认用内置 190 味常用药表）")
    r.add_argument("--normalize-processing", action="store_true",
                   help="把炮制名归一到原药材（炙甘草→甘草、炒白术→白术、煅牡蛎→牡蛎等）")
    r.add_argument("--corr-degree", type=int, default=6,
                   help="改进互信息的相关度：每味药保留关联度最高的（相关度−1）个伙伴（默认 6）")
    r.add_argument("--penalty-degree", type=int, default=2,
                   help="改进互信息的惩罚度：药对共现少于该次数时施加联合熵惩罚，核心药组支持数下限（默认 2）")
    r.add_argument("--core-min-support", type=float, default=0.05,
                   help="核心药组的最小方剂支持频率（0–1，默认 0.05；重复方较多时可设为 0.10）")
    r.add_argument("--no-mie", action="store_true", help="跳过改进互信息、核心药组与候选新方")
    r.add_argument("--normalize-terms", action="store_true",
                   help="先做术语规范化（别名/炮制/剂量/十八反十九畏/马兜铃酸拦截），再分析；被阻断方剂自动排除")
    r.add_argument("--liang-grams", type=float, default=None,
                   help="“两/钱/分”折算系数：1 两 = 多少 g（不填则不换算，保留原文并标 ambiguous）")
    r.add_argument("--herb-aliases", default=None,
                   help="追加自定义别名表 CSV（列：alias, canonical[, kind, note]）")
    r.add_argument("--overrides", default=None,
                   help="人工修正表 CSV（列：raw_herb, canonical_herb[, processing]）")
    r.set_defaults(func=cmd_rx)

    rn = rx_sub.add_parser("normalize", help="处方术语规范化 + 剂量换算 + 配伍禁忌拦截（只审计不改原文件）")
    rn.add_argument("--input", required=True, help="处方数据（CSV/XLSX；契约长表/旧长表/宽表）")
    rn.add_argument("--out", default="./lingshu_terms", help="输出目录")
    rn.add_argument("--herb-aliases", default=None, help="追加自定义别名表 CSV")
    rn.add_argument("--overrides", default=None, help="人工修正表 CSV（raw_herb, canonical_herb[, processing]）")
    rn.add_argument("--liang-grams", type=float, default=None,
                   help="“两/钱/分”折算系数：1 两 = 多少 g（如汉制约 15.625、市制约 30/50；不填不换算）")
    rn.add_argument("--fail-on-block", action="store_true", help="有方剂被禁忌规则阻断时以退出码 3 结束")
    rn.set_defaults(func=cmd_rx_normalize)

    rd = rx_sub.add_parser("demo", help="用内置 30 首安神方跑一遍")
    rd.add_argument("--out", default="./lingshu_rx_demo", help="输出目录")
    rd.add_argument("--min-support", type=float, default=0.10)
    rd.add_argument("--min-confidence", type=float, default=0.60)
    rd.add_argument("--min-lift", type=float, default=1.0)
    rd.add_argument("--min-count", type=int, default=3)
    rd.add_argument("--top", type=int, default=40)
    rd.add_argument("--title", default="中药处方用药规律分析报告")
    rd.add_argument("--herb-properties", default=None, help="同 rx run")
    rd.add_argument("--normalize-processing", action="store_true", help="同 rx run")
    rd.add_argument("--corr-degree", type=int, default=6, help="同 rx run")
    rd.add_argument("--penalty-degree", type=int, default=2, help="同 rx run")
    rd.add_argument("--no-mie", action="store_true", help="同 rx run")
    rd.set_defaults(func=cmd_rx_demo)

    # --- 一键全流程 ---
    st = sub.add_parser("study", help="一键全流程：网络药理学 (+处方分析+敏感性+对接准备+论文素材包) 一条命令出全套")
    st.add_argument("--pack", default="demo_huangqi_danshen", help="数据包名或目录")
    st.add_argument("--herbs", default="", help="药材中文名，逗号分隔（默认整包）")
    st.add_argument("--disease", default="diabetic nephropathy", help="疾病名（Open Targets 可解析）或中文描述")
    st.add_argument("--rx-input", default=None, help="可选：处方数据文件（csv/xlsx），同时做处方分析并汇入论文素材")
    st.add_argument("--herbs-from-rx", nargs="?", const="auto", default=None,
                    help="从 --rx-input 的处方分析结果自动选取核心药组作为网络药理学药材：不带值或填 1 表示第 1 组 MIE 核心药组（无 MIE 时回退 Louvain 核心药组）")
    st.add_argument("--disease-genes", nargs="+", default=None, help="自备疾病基因列表文件（txt/csv/xlsx，可多个）")
    st.add_argument("--disease-merge", choices=["union", "intersection"], default="union")
    st.add_argument("--disease-targets", type=int, default=1200,
                    help="在线检索时保留的疾病靶点数（默认 1200，按 Open Targets 评分排序；调小可降低网络邻近度的抽样偏差）")
    st.add_argument("--ob", type=float, default=DEFAULTS.ob_cutoff)
    st.add_argument("--dl", type=float, default=DEFAULTS.dl_cutoff)
    st.add_argument("--ppi-score", type=int, default=DEFAULTS.ppi_score)
    st.add_argument("--fdr", type=float, default=DEFAULTS.fdr_alpha)
    st.add_argument("--hub-method", default="mcc", choices=[
        "mcc", "mnc", "dmnc", "epc", "degree", "betweenness", "bottleneck",
        "closeness", "eccentricity", "radiality", "stress", "clustering", "consensus"])
    st.add_argument("--hub-n", type=int, default=DEFAULTS.hub_top_n)
    st.add_argument("--level", default=None, choices=["bachelor", "master", "phd"],
                    help="学位层次档位：bachelor(本科=仅主流程) / master(硕士=+敏感性+邻近度+分子对接并尝试运行 Vina) / phd(博士=同硕士，核心基因/成分默认 8、置换 2000)。未显式指定的步骤开关按档位补齐")
    st.add_argument("--skip-sensitivity", action="store_true", default=None, help="跳过参数敏感性分析（更快）")
    st.add_argument("--proximity", action="store_true", default=None, help="加做网络邻近度分析（Guney 2016，置换检验；硕士/博士档默认开启）")
    st.add_argument("--proximity-permutations", type=int, default=None, help="网络邻近度置换次数（默认 1000；博士档 2000）")
    st.add_argument("--dock", action="store_true", default=None, help="同时准备分子对接输入（配合 --run-vina 可实际执行；硕士/博士档默认开启）")
    st.add_argument("--run-vina", action="store_true", default=None, help="--dock 时若本机有 vina/obabel 则实际执行对接")
    st.add_argument("--top-genes", type=int, default=None, help="对接取前 N 个核心基因（默认 5；博士档 8）")
    st.add_argument("--top-compounds", type=int, default=None, help="对接取前 N 个核心成分（默认 5；博士档 8）")
    st.add_argument("--no-manuscript", action="store_true", help="不生成论文素材包")
    st.add_argument("--outline", default=None, help="作者论文大纲/思路文件（传入论文素材包与写作工作包）")
    st.add_argument("--examples", nargs="+", default=None, help="参考例文（可多个；只抽取结构，不复制原文）")
    st.add_argument("--target-journal", default=None, help="目标期刊/写作要求（可选）")
    st.add_argument("--refs", default=None, help="作者提供的参考文献（随论文素材包做 Crossref 核验）")
    st.add_argument("--refs-text", default=None, help="正文/初稿文件，核对 [n] 引用编号")
    st.add_argument("--refs-offline", action="store_true", help="参考文献核验只做结构检查，不联网")
    st.add_argument("--normalize-processing", action="store_true", help="处方分析时归一炮制名（炙甘草→甘草 等）")
    st.add_argument("--normalize-terms", action="store_true",
                    help="处方分析前做术语规范化+剂量换算+禁忌拦截（阻断方剂自动排除）")
    st.add_argument("--liang-grams", type=float, default=None, help="两/钱/分折算：1 两 = 多少 g（不填不换算）")
    st.add_argument("--herb-aliases", default=None, help="追加自定义别名表 CSV")
    st.add_argument("--overrides", default=None, help="人工修正表 CSV（raw_herb, canonical_herb[, processing]）")
    st.add_argument("--no-auto-pack", action="store_true",
                    help="关闭自动补建：默认数据包缺少所需药味时自动从 SymMap 公开接口构建（免注册）")
    st.add_argument("--title", default=None, help="研究题目（用于报告与论文草稿）")
    st.add_argument("--out", default="./lingshu_study", help="输出目录")
    st.add_argument("--json", action="store_true")
    st.set_defaults(func=cmd_study)

    # --- 本地 Web 界面 ---
    tn = rx_sub.add_parser("to-np", help="联动：把处方高频药对/核心药组转成网络药理学批量任务")
    tn.add_argument("--rx-run", required=True, help="处方分析结果目录（rx run 的 --out）")
    tn.add_argument("--pack", default="demo_huangqi_danshen", help="数据包（内置名或目录；缺药时默认自动建包）")
    tn.add_argument("--disease", required=True, help="疾病名（Open Targets 英文名）或中文描述")
    tn.add_argument("--out", default="./lingshu_rx2np", help="输出目录（jobs.csv 与 batch/）")
    tn.add_argument("--top-pairs", type=int, default=5, help="取前 N 个核心药对（默认 5）")
    tn.add_argument("--top-mie-core", type=int, default=5, help="取前 N 个 MIE 核心药组（优先于 Louvain 社团，默认 5）")
    tn.add_argument("--top-new-formulas", type=int, default=0, help="取前 N 首候选新方作任务（数据挖掘假设，默认 0 不取）")
    tn.add_argument("--top-communities", type=int, default=3, help="取前 N 个 Louvain 核心药组（仅 MIE 无结果时回退，默认 3）")
    tn.add_argument("--top-herbs", type=int, default=5, help="高频药 TopN 合并作一个任务（默认 5）")
    tn.add_argument("--ob", type=float, default=DEFAULTS.ob_cutoff, help="自动建包时的 OB 阈值")
    tn.add_argument("--dl", type=float, default=DEFAULTS.dl_cutoff, help="仅记录到 pack.json（SymMap 无 DL 字段）")
    tn.add_argument("--workers", type=int, default=4, help="自动建包并发数（默认 4）")
    tn.add_argument("--no-auto-pack", action="store_true", help="关闭自动建包，仅使用 --pack 已有药味")
    tn.add_argument("--hub-method", default="mcc", help="枢纽基因指标（同 np run）")
    tn.add_argument("--hub-n", type=int, default=DEFAULTS.hub_top_n)
    tn.add_argument("--spec-only", action="store_true", help="只生成 jobs.csv，不立刻跑批量")
    tn.add_argument("--json", action="store_true")
    tn.set_defaults(func=cmd_rx_to_np)

    rk = rx_sub.add_parser("check", help="处方数据体检：先看解析是否干净（药名/剂量/属性匹配）")
    rk.add_argument("--input", required=True, help="方剂数据（csv/xlsx，长表或宽表）")
    rk.add_argument("--herb-properties", default=None, help="性味归经属性表 CSV（默认内置表）")
    rk.add_argument("--normalize-processing", action="store_true", help="把炮制名归一到原药材")
    rk.add_argument("--json", action="store_true")
    rk.set_defaults(func=cmd_rx_check)

    ui = sub.add_parser("ui", help="启动本地网页界面（小白也能用）")
    ui.add_argument("--host", default="127.0.0.1")
    ui.add_argument("--port", type=int, default=8765)
    ui.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    ui.set_defaults(func=cmd_ui)

    # --- 数据 ---
    data = sub.add_parser("data", help="数据包管理")
    data_sub = data.add_subparsers(dest="data_cmd", required=True)
    data_sub.add_parser("list", help="列出内置数据包").set_defaults(func=cmd_data)
    dck = data_sub.add_parser("check", help="数据包体检（同 np check）")
    dck.add_argument("--pack", required=True, help="数据包目录")
    dck.add_argument("--herbs", default="")
    dck.add_argument("--ob", type=float, default=30.0)
    dck.add_argument("--dl", type=float, default=0.18)
    dck.add_argument("--json", action="store_true")
    dck.set_defaults(func=cmd_np_check)

    da = data_sub.add_parser("auto", help="免注册自动建包：按药名从 SymMap v2.0 公开接口抓取药材-成分-靶点（带缓存）")
    da.add_argument("--herbs", required=True, help="药材中文名，逗号分隔（支持别名/炮制名，如 炙甘草,云苓）")
    da.add_argument("--out", required=True, help="输出数据包目录")
    da.add_argument("--ob", type=float, default=DEFAULTS.ob_cutoff, help="OB 阈值（默认 30；只对 SymMap 有 OB_score 的成分生效）")
    da.add_argument("--dl", type=float, default=DEFAULTS.dl_cutoff, help="仅记录到 pack.json；SymMap 不提供 DL 字段，不执行 DL 筛选")
    da.add_argument("--include-ob-missing", action="store_true", help="纳入 OB 缺失的成分（默认不纳入）")
    da.add_argument("--max-ingredients", type=int, default=None, help="每味药最多保留成分数（默认不限）")
    da.add_argument("--workers", type=int, default=4, help="并发查询数（默认 4，请勿过大）")
    da.set_defaults(func=cmd_data)

    imp = data_sub.add_parser("import", help="从 TCMSP/ETCM 等导出表生成数据包")
    imp.add_argument("--files", nargs="+", required=True, help="成分表 / 靶点表（csv/xlsx，可多个）")
    imp.add_argument("--out", required=True, help="输出数据包目录")
    imp.add_argument("--name", default="imported")
    imp.add_argument("--source", default="TCMSP", help="数据来源标注（TCMSP/ETCM/SymMap/…）")
    imp.add_argument("--herb", default=None, help="若表里没有药名列，可整体标注为某味药")
    imp.add_argument("--preset", default="auto", choices=["auto", "tcmsp", "batman", "herb", "etcm", "symmap"],
                     help="导出表来源预设（自动识别失败时指定：batman=BATMAN-TCM、herb=HERB、etcm=ETCM、symmap=SymMap）")
    imp.set_defaults(func=cmd_data)

    # --- 湿实验数据管理 ---
    wt = sub.add_parser("wet", help="湿实验数据管理：原始数据登记(SHA-256)/方法学验证统计/异常值人工审核/审计日志")
    wt_sub = wt.add_subparsers(dest="wet_cmd", required=True)
    wv = wt_sub.add_parser("validate", help="方法学验证：线性/LOD/LOQ、精密度、加样回收率、Grubbs 异常值提示")
    wv.add_argument("--project", required=True, help="项目目录（自动建 raw/derived/figures/audit_log.jsonl）")
    wv.add_argument("--calibration", default=None, help="标准曲线 CSV/XLSX（列 concentration, response）")
    wv.add_argument("--precision", default=None, help="精密度 CSV/XLSX（列 concentration, measured[, day]）")
    wv.add_argument("--recovery", default=None, help="回收率 CSV/XLSX（列 added, found[, sample, level]）")
    wv.add_argument("--analyte", default="", help="分析物名称（写入报告）")
    wv.add_argument("--alpha", type=float, default=0.05, help="Grubbs 检验显著性水平（默认 0.05）")
    wv.set_defaults(func=cmd_wet)
    wr = wt_sub.add_parser("review", help="人工审核异常值（keep/exclude + 理由，写入审计日志）")
    wr.add_argument("--project", required=True)
    wr.add_argument("--outlier", required=True, help="outliers.csv 中的 outlier_id，如 O001")
    wr.add_argument("--decision", required=True, choices=["keep", "exclude"])
    wr.add_argument("--reason", required=True, help="人工判断依据（必填）")
    wr.add_argument("--reviewer", default="", help="审核人")
    wr.set_defaults(func=cmd_wet)
    wi = wt_sub.add_parser("import", help="登记任意原始文件（仪器导出/色谱图等）：只读副本 + SHA-256")
    wi.add_argument("--project", required=True)
    wi.add_argument("--file", required=True)
    wi.add_argument("--kind", default="raw", help="文件类别（hplc/谱图/原始记录等）")
    wi.set_defaults(func=cmd_wet)
    wl = wt_sub.add_parser("log", help="查看审计日志（最近 N 条）")
    wl.add_argument("--project", required=True)
    wl.add_argument("--last", type=int, default=20)
    wl.set_defaults(func=cmd_wet)

    # --- 科研流程与报告规范自检 ---
    ck = sub.add_parser("checklist", help="按论文/指南步骤核对输出目录：有证据/缺证据/需人工确认")
    ck.add_argument("--study", default=None, help="study 输出目录（自动发现 rx/np/wet/dock/manuscript 等）")
    ck.add_argument("--rx", default=None, help="处方分析输出目录")
    ck.add_argument("--np", default=None, help="网络药理学输出目录")
    ck.add_argument("--wet", default=None, help="湿实验项目目录")
    ck.add_argument("--dock", default=None, help="对接目录")
    ck.add_argument("--sensitivity", default=None, help="敏感性分析目录")
    ck.add_argument("--proximity", default=None, help="网络邻近度目录")
    ck.add_argument("--manuscript", default=None, help="论文素材包目录")
    ck.add_argument("--out", default=None, help="输出报告路径（默认 <study>/科研流程与报告自检.md）")
    ck.set_defaults(func=cmd_checklist)

    # --- flora：药用植物与中药资源研究 ---
    from .flora.types import TYPES as _FLORA_TYPES
    fl = sub.add_parser("flora", help="药用植物与中药资源研究（12 个类型：分类/遗传/生理/生态/栽培/代谢/微生物/育种/保护/加工/生物技术/民族植物学）")
    fl_sub = fl.add_subparsers(dest="flora_cmd", required=True)
    fl_sub.add_parser("types", help="列出 12 个研究类型与必填字段").set_defaults(func=cmd_flora)

    fi = fl_sub.add_parser("init", help="建项目目录 + 样本表模板 + 使用说明（含着色错误码表）")
    fi.add_argument("--project", required=True, help="项目目录（不要放 C 盘系统盘）")
    fi.add_argument("--type", default="general", choices=list(_FLORA_TYPES))
    fi.set_defaults(func=cmd_flora)

    fc = fl_sub.add_parser("check", help="样本表门禁自检：先看能不能算（不产出结果）")
    fc.add_argument("--samples", required=True, help="样本表 csv/xlsx")
    fc.add_argument("--type", default="general", choices=list(_FLORA_TYPES))
    fc.add_argument("--allow-synthetic", action="store_true", help="允许合成/演示数据（默认拦截）")
    fc.add_argument("--json", action="store_true")
    fc.set_defaults(func=cmd_flora)

    fru = fl_sub.add_parser("run", help="运行分析：统计表 + 图 + Word/HTML 报告 + 复现清单")
    fru.add_argument("--samples", required=True)
    fru.add_argument("--type", default="general", choices=list(_FLORA_TYPES))
    fru.add_argument("--project", default=None, help="项目目录（结果默认写入 <project>/results/）")
    fru.add_argument("--out", default=None, help="指定输出目录（优先于 project）")
    fru.add_argument("--title", default="", help="报告标题")
    fru.add_argument("--alpha", type=float, default=0.05)
    fru.add_argument("--abundance", default=None, help="丰度表（sample × taxon 或长表 sample/taxon/count）")
    fru.add_argument("--genotype", default=None, help="基因型表（individual × locus，值形如 A/T）")
    fru.add_argument("--references", default=None, help="参考序列表（ref_species, ref_sequence）")
    fru.add_argument("--gene-sets", default=None, help="基因集 JSON：{通路: [基因,...]}")
    fru.add_argument("--genes", default=None, help="差异基因列表 txt（一行一个）")
    fru.add_argument("--species-ref", default=None, help="用户物种参考表 csv（species_cn,latin,aliases,family）")
    fru.add_argument("--allow-synthetic", action="store_true")
    fru.add_argument("--json", action="store_true", help="额外输出机器可读摘要（供 AI 助手读取）")
    fru.set_defaults(func=cmd_flora)

    fsp = fl_sub.add_parser("species", help="物种名归一查询 / 导出内置参考表")
    fsp.add_argument("--query", default="", help="要查询的中文名、别名或拉丁名")
    fsp.add_argument("--out", default="", help="导出 csv 路径")
    fsp.set_defaults(func=cmd_flora)

    # --- orig：原创性自检（AI 风格 + 查重自查 + 改写） ---
    og = sub.add_parser("orig", help="原创性自检：AI 风格自检（可解释特征）+ 查重自查（n-gram）+ 改写建议/修订稿")
    og_sub = og.add_subparsers(dest="orig_cmd", required=True)

    def _orig_args(p, rewrite_default):
        p.add_argument("--text", required=True, help="待检文本（.md/.txt/.docx）或目录")
        p.add_argument("--corpus", action="append", default=[],
                       help="比对语料（文件或目录，可多次）；不给则只做文内重复检测")
        p.add_argument("--shingle", type=int, default=13, help="连续 N 字相同即判重（默认 13，对应知网公开口径）")
        p.add_argument("--out", default=None, help="输出目录（默认 orig_check/check_<时间>/）")
        p.add_argument("--rewrite", action="store_true", default=rewrite_default,
                       help="同时生成修订稿（数字/英文/引文守恒校验）")
        p.add_argument("--json", action="store_true", help="输出机器可读摘要")

    oc = og_sub.add_parser("check", help="检查：风格风险分 + 特征明细 + 查重自查 + 修改清单")
    _orig_args(oc, False)
    oc.set_defaults(func=cmd_orig)

    orw = og_sub.add_parser("rewrite", help="检查并生成修订稿（.md + .docx）；改写只动句法、不动数字")
    _orig_args(orw, True)
    orw.set_defaults(func=cmd_orig)

    # --- clinic：中医诊疗逻辑分析（tcm_clinic） ---
    cl = sub.add_parser("clinic", help="中医诊疗逻辑分析：证候判定依据审计 / 方证术语匹配 / 体质—证候关联 / 疗效统计审计")
    cl_sub = cl.add_subparsers(dest="clinic_cmd", required=True)

    cli_init = cl_sub.add_parser("init", help="生成病例表模板（xlsx）与填写说明")
    cli_init.add_argument("--project", required=True, help="项目目录")
    cli_init.set_defaults(func=cmd_clinic)

    cli_chk = cl_sub.add_parser("check", help="门禁自检（不分析）；返回码 2 表示有阻断项")
    cli_chk.add_argument("--cases", required=True, help="病例表（xlsx/xls/csv/json）")
    cli_chk.add_argument("--syndrome-lib", default=None, help="证候标准术语库 CSV（默认内置教学库）")
    cli_chk.add_argument("--json", action="store_true")
    cli_chk.set_defaults(func=cmd_clinic)

    cli_run = cl_sub.add_parser("run", help="运行四条确定性链路并出报告（HTML/MD/DOCX/XLSX/JSON）")
    cli_run.add_argument("--cases", required=True, help="病例表（xlsx/xls/csv/json）")
    cli_run.add_argument("--syndrome-lib", default=None)
    cli_run.add_argument("--herb-lib", default=None, help="药物功用标签库 CSV（默认内置教学库）")
    cli_run.add_argument("--out", default=None, help="输出目录（默认 clinic_out/）")
    cli_run.add_argument("--mcid", type=float, default=None, help="最小临床重要差异（缺失则临床意义=not_assessable）")
    cli_run.add_argument("--correction", default="bh", help="多重校正方法：bh（默认）；传 none 会触发 MULTIPLE_TESTING_CORRECTION_REQUIRED")
    cli_run.add_argument("--json", action="store_true")
    cli_run.set_defaults(func=cmd_clinic)

    cli_g = cl_sub.add_parser("guard", help="扫描 AI 输出是否越过 5 条硬边界（AI_SYNDROME_DIAGNOSIS_FORBIDDEN 等）")
    cli_g.add_argument("--text", required=True, help="待检文本文件路径（或直接给文本）")
    cli_g.add_argument("--mcid-missing", action="store_true", help="标记 mcid 缺失，启用 AI_MCID_REQUIRED 检查")
    cli_g.add_argument("--log", default=None, help="审计日志（JSONL，追加写）")
    cli_g.set_defaults(func=cmd_clinic)

    cli_lib = cl_sub.add_parser("lib", help="查看证候术语库与药物功用库")
    cli_lib.add_argument("--syndrome-lib", default=None)
    cli_lib.add_argument("--herb-lib", default=None)
    cli_lib.add_argument("--limit", type=int, default=8)
    cli_lib.set_defaults(func=cmd_clinic)

    # --- ethnic：民族医药（藏医/蒙医/维医/傣医） ---
    et = sub.add_parser("ethnic", help="民族医药：数据契约门禁 / 体系内子图谱 / 三名锚定 / 跨体系映射 / 体系内方剂分析 / 投稿级方法学与伦理合规章节")
    et_sub = et.add_subparsers(dest="ethnic_cmd", required=True)

    etc_init = et_sub.add_parser("init", help="生成民族医记录模板（xlsx）与填写说明")
    etc_init.add_argument("--project", required=True, help="项目目录")
    etc_init.set_defaults(func=cmd_ethnic)

    etc_chk = et_sub.add_parser("check", help="门禁自检（不分析）；返回码 2 表示有阻断项")
    etc_chk.add_argument("--data", required=True, help="民族医数据（xlsx/xls/csv/json）")
    etc_chk.add_argument("--json", action="store_true")
    etc_chk.set_defaults(func=cmd_ethnic)

    etc_run = et_sub.add_parser("run", help="运行体系内子图谱/三名锚定/跨体系映射/方剂分析并出报告")
    etc_run.add_argument("--data", required=True)
    etc_run.add_argument("--system", required=True, help="tibetan / mongolian / uyghur / dai / other")
    etc_run.add_argument("--query", default=None, help="子图谱关键词筛选")
    etc_run.add_argument("--cross-system", action="store_true", help="显式允许返回其他体系的节点（默认只返回 --system）")
    etc_run.add_argument("--tcm-comparison", action="store_true", help="显式请求与 tcm_clinic 做跨体系对比（非体系内分析）")
    etc_run.add_argument("--tcm-syndrome", default=None, help="跨体系对比时指定的中医证候标准名（默认取可用映射的 target_term）")
    etc_run.add_argument("--out", default=None, help="输出目录（默认 ethnic_out/）")
    etc_run.add_argument("--json", action="store_true")
    etc_run.set_defaults(func=cmd_ethnic)

    etc_g = et_sub.add_parser("guard", help="扫描 AI 输出是否越过民族医药 5 条硬边界")
    etc_g.add_argument("--text", required=True, help="待检文本文件路径（或直接给文本）")
    etc_g.add_argument("--log", default=None, help="审计日志（JSONL，追加写）")
    etc_g.add_argument("--json", action="store_true")
    etc_g.set_defaults(func=cmd_ethnic)

    etc_m = et_sub.add_parser("methods", help="生成投稿级方法学 + 伦理 + 传统知识/惠益分享 + 数据可用性 + AI 使用声明五段式章节")
    etc_m.add_argument("--system", required=True, help="体系：tibetan/mongolian/uyghur/dai/…")
    etc_m.add_argument("--study-type", default="network", choices=["network", "clinical", "ethnobotany", "review", "mechanism"])
    etc_m.add_argument("--study-type-cn", default=None)
    etc_m.add_argument("--lang", default="both", choices=["zh", "en", "both"])
    etc_m.add_argument("--title", default=None)
    etc_m.add_argument("--data-sources", default=None)
    etc_m.add_argument("--software", default=None)
    etc_m.add_argument("--framework", default=None)
    etc_m.add_argument("--translit", default=None)
    etc_m.add_argument("--vocab-version", default=None)
    etc_m.add_argument("--stats", default=None)
    etc_m.add_argument("--ethics-no", default=None, help="伦理批件号（涉人研究必填，缺失即阻断）")
    etc_m.add_argument("--consent", default=None)
    etc_m.add_argument("--involves-human", action="store_true")
    etc_m.add_argument("--tk-holders", default=None, help="传统知识持有人/提供者（必填）")
    etc_m.add_argument("--tk-consent", default=None)
    etc_m.add_argument("--benefit-sharing", default=None)
    etc_m.add_argument("--data-availability", default=None)
    etc_m.add_argument("--ai-tools", default=None)
    etc_m.add_argument("--out", default=None, help="输出目录（默认 ethnic_out/）")
    etc_m.add_argument("--json", action="store_true")
    etc_m.set_defaults(func=cmd_ethnic)

    etc_lib = et_sub.add_parser("lib", help="查看支持的体系与受控框架字段")
    etc_lib.add_argument("--json", action="store_true")
    etc_lib.set_defaults(func=cmd_ethnic)

    # --- methods：投稿级方法学与报告规范章节（中医药主流研究类型） ---
    md_p = sub.add_parser("methods", help="投稿级方法学与报告规范章节：网络药理学/处方挖掘/中医临床/药用植物/分子对接/湿实验，中英双语，未填即占位、不一致即阻断")
    md_p.add_argument("--domain", default="np", choices=["np", "rx", "clinic", "flora", "dock", "wet"])
    md_p.add_argument("--lang", default="both", choices=["zh", "en", "both"])
    md_p.add_argument("--title", default=None)
    md_p.add_argument("--set", action="append", default=None, metavar="KEY=VALUE",
                      help="填写字段，可重复；先运行 lingshu methods --schema 查看字段名")
    md_p.add_argument("--claim-dock", action="store_true", help="声明做了分子对接验证（缺 PDB/重对接 RMSD 即阻断）")
    md_p.add_argument("--claim-wet", action="store_true", help="声明做了湿实验验证（缺方法学验证即阻断）")
    md_p.add_argument("--involves-human", action="store_true", help="涉及人类受试者/人源样本（缺伦理批号即阻断）")
    md_p.add_argument("--is-animal", action="store_true", help="涉及动物实验（缺动物伦理批号即阻断）")
    md_p.add_argument("--data-availability", default=None)
    md_p.add_argument("--ai-tools", default=None)
    md_p.add_argument("--schema", action="store_true", help="打印该研究类型的字段定义（--json）")
    md_p.add_argument("--out", default=None, help="输出目录（默认 methods_out/）")
    md_p.add_argument("--json", action="store_true")
    md_p.set_defaults(func=cmd_methods)

    # --- refs：参考文献核验 ---
    rf = sub.add_parser("refs", help="参考文献核验：解析 bib/ris/md/docx/csv/xlsx → Crossref 核验（DOI/标题/年份）→ 报告")
    rf_sub = rf.add_subparsers(dest="refs_cmd", required=True)

    rf_chk = rf_sub.add_parser("check", help="逐条核验参考文献并出报告（refs报告.html/.md/.docx + refs结果.xlsx）")
    rf_chk.add_argument("--refs", required=True, help="参考文献文件（.bib/.ris/.md/.txt/.docx/.csv/.xlsx）")
    rf_chk.add_argument("--text", default=None, help="正文文件（.md/.txt/.docx），核对 [n] 引用编号")
    rf_chk.add_argument("--mailto", default="", help="联系邮箱（Crossref polite pool，可选）")
    rf_chk.add_argument("--rows", type=int, default=5, help="每次检索返回候选数（默认 5）")
    rf_chk.add_argument("--offline", action="store_true", help="离线：只做结构检查，不联网")
    rf_chk.add_argument("--pause", type=float, default=0.4, help="请求间隔秒数（默认 0.4）")
    rf_chk.add_argument("--limit", type=int, default=None, help="最多联网核验前 N 条")
    rf_chk.add_argument("--out", default=None, help="输出目录（默认 refs_out/）")
    rf_chk.add_argument("--json", action="store_true")
    rf_chk.set_defaults(func=cmd_refs)

    rf_bib = rf_sub.add_parser("export-bib", help="把解析到的参考文献导出为 BibTeX（只转录已有字段，不补全）")
    rf_bib.add_argument("--refs", required=True)
    rf_bib.add_argument("--out", default=None)
    rf_bib.set_defaults(func=cmd_refs)

    # --- checkup：投稿前总检 ---
    ck = sub.add_parser("checkup", help="投稿前总检：汇总论文素材包完整性 + 参考文献核验 + 可选数字溯源为一张终检清单")
    ck.add_argument("--manuscript", required=True, help="论文素材包输出目录（lingshu manuscript/study 的目录，含 manifest.json）")
    ck.add_argument("--np", default=None, help="网络药理学结果目录（提供则对 --paper 做数字/基因/通路/成分逐条溯源）")
    ck.add_argument("--paper", default=None, help="待投稿草稿文件（.docx/.md/.txt），配合 --np 使用")
    ck.add_argument("--refs", dest="refs_dir", default=None, help="参考文献核验结果目录（默认取素材包内的 refs/）")
    ck.add_argument("--papercheck", dest="papercheck", action="store_true", default=None,
                    help="做论文反向核查：把中文 17 类 + 英文 9 类内部一致性规则纳入总检清单（提供 --paper 时默认自动开启）")
    ck.add_argument("--no-papercheck", dest="papercheck", action="store_false",
                    help="即使提供了 --paper 草稿，也不做论文反向核查")
    ck.add_argument("--out", default=None, help="终检输出目录（默认 <素材包>/终检）")
    ck.add_argument("--json", action="store_true")
    ck.set_defaults(func=cmd_checkup)

    # --- papercheck：论文反向核查（内部一致性审计） ---
    pc = sub.add_parser("papercheck", help="论文反向核查：对 .docx/.pdf/.md/.txt 做样本量/统计/关联规则/拓扑/术语等 17 类中文 + 9 类英文确定性自洽审计")
    pc.add_argument("paper", help="待核查论文（.docx/.pdf/.md/.txt）")
    pc.add_argument("--out", default=None, help="输出目录（默认 论文同目录/反向核查_<文件名>）")
    pc.add_argument("--no-docx", action="store_true", help="不生成 Word 版报告")
    pc.add_argument("--json", action="store_true")
    pc.set_defaults(func=cmd_papercheck)

    # --- oa：开放获取全文定位（OpenAlex + Europe PMC） ---
    oa_p = sub.add_parser("oa", help="开放获取（OA）全文定位：对参考文献/DOI 查询 OpenAlex 与 Europe PMC 的合法免费全文链接")
    oa_p.add_argument("refs", nargs="?", default=None, help="参考文献文件（.bib/.ris/.md/.txt/.csv，格式同 lingshu refs）")
    oa_p.add_argument("--doi", action="append", default=[], help="直接指定 DOI（可多次）；与 refs 可同时用")
    oa_p.add_argument("--mailto", default="", help="联系邮箱（可选；填入后使用 OpenAlex polite pool 更稳定）")
    oa_p.add_argument("--out", default=None, help="输出目录（默认 ./开放获取_<时间>）")
    oa_p.add_argument("--pause", type=float, default=0.25, help="相邻请求间隔秒数（仅 --workers 1 串行时生效）")
    oa_p.add_argument("--workers", type=int, default=4, help="并发查询线程数（默认 4；1 为串行）")
    oa_p.add_argument("--json", action="store_true")
    oa_p.set_defaults(func=cmd_oa)

    he = sub.add_parser("heritage", help="文化资源保护：中医药/民族医药文化资源登记模板、来源/授权/保护缺口审计、保护档案报告")
    he_sub = he.add_subparsers(dest="heritage_cmd", required=True)
    h_init = he_sub.add_parser("init", help="生成文化资源登记模板（xlsx/csv）与填写说明")
    h_init.add_argument("--project", required=True, help="输出目录")
    h_init.set_defaults(func=cmd_heritage)
    h_run = he_sub.add_parser("run", help="运行文化资源登记审计并生成保护档案报告（md/html/docx/csv/xlsx）")
    h_run.add_argument("--data", default=None, help="文化资源登记表（.xlsx/.xls/.csv/.json）")
    h_run.add_argument("--from-ethnic", dest="from_ethnic", default=None, help="直接从民族医数据（xlsx）生成登记草稿并审计（联动 lingshu ethnic）")
    h_run.add_argument("--out", default=None, help="输出目录（默认 登记表同目录/文化资源保护报告）")
    h_run.add_argument("--json", action="store_true")
    h_run.set_defaults(func=cmd_heritage)
    h_lib = he_sub.add_parser("lib", help="查看文化资源登记参考词表：民族医药体系、保护级别、授权状态、传承状态、法规参考")
    h_lib.add_argument("--json", action="store_true")
    h_lib.set_defaults(func=cmd_heritage)

    sub.add_parser("doctor", help="检查网络与依赖").set_defaults(func=cmd_doctor)
    return ap


def cmd_flora(args) -> int:
    from .flora import cli as flora_cli
    table = {"types": flora_cli.cmd_types, "init": flora_cli.cmd_init, "check": flora_cli.cmd_check,
             "run": flora_cli.cmd_run, "species": flora_cli.cmd_species}
    return table[args.flora_cmd](args)


def cmd_orig(args) -> int:
    from .orig import cli as orig_cli
    if getattr(args, "orig_cmd", "") == "rewrite":
        return orig_cli.cmd_rewrite(args)
    return orig_cli.cmd_check(args)


def cmd_clinic(args) -> int:
    from .tcm_clinic import cli as cc
    return {"init": cc.cmd_init, "check": cc.cmd_check, "run": cc.cmd_run,
            "guard": cc.cmd_guard, "lib": cc.cmd_lib}[args.clinic_cmd](args)


def cmd_heritage(args) -> int:
    from .heritage import run_heritage, write_template

    if getattr(args, "heritage_cmd", "") == "init":
        files = write_template(args.project)
        print(f"\n{APP_NAME} · 文化资源登记模板")
        for k, v in files.items():
            print(f"  {k}: {v}")
        return 0
    if getattr(args, "heritage_cmd", "") == "lib":
        from .heritage.core import LEVELS, AUTH_STATES, INHERIT_STATES, FIELDS
        from .heritage.report import LEGAL_REFS
        from .ethnic_medicine.vocab import SYSTEMS
        systems = [{"system": k, "cn": v["cn"], "en": v.get("en", "")} for k, v in SYSTEMS.items() if k != "other"]
        cat_hint = FIELDS["category"].get("hint", "")
        payload = {"systems": systems, "levels": list(LEVELS), "authorization": list(AUTH_STATES),
                   "inheritance": list(INHERIT_STATES), "category_hint": cat_hint,
                   "legal_refs": [g["name"] for g in LEGAL_REFS]}
        if getattr(args, "json", False):
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        print(f"\n{APP_NAME} · 文化资源登记参考词表（heritage lib）")
        print("民族医药体系（{} 个）：".format(len(systems)))
        for x in systems:
            print(f"  {x['system']:<10} {x['cn']:<6} {x['en']}")
        print(f"类别建议：{cat_hint}")
        print(f"保护级别：{' / '.join(LEVELS)}")
        print(f"授权状态：{' / '.join(AUTH_STATES)}")
        print(f"传承状态：{' / '.join(INHERIT_STATES)}")
        print("法规与公约参考：")
        for g in LEGAL_REFS:
            print(f"  - {g['name']}")
        print("（以上为公开资料整理的信息提示，不构成法律意见；以现行法律法规与官方文本为准）")
        return 0
    if getattr(args, "from_ethnic", None):
        from .heritage import from_ethnic as _from_ethnic
        reg = _from_ethnic(args.from_ethnic)
        res = run_heritage(None, out_dir=getattr(args, "out", None), records=reg["records"], source=reg["source"])
    elif getattr(args, "data", None):
        res = run_heritage(args.data, out_dir=getattr(args, "out", None))
    else:
        print("请提供 --data 登记表 或 --from-ethnic 民族医数据.xlsx")
        return 2
    files = res["files"]
    if getattr(args, "json", False):
        print(json.dumps({"ok": res["ok"], "grade": res["grade"], "counts": res["counts"],
                          "stats": {k: res["stats"][k] for k in ("n_total", "n_real", "n_placeholder",
                                                                  "pct_source", "pct_auth", "pct_measures")},
                          "files": files}, ensure_ascii=False))
        return 0 if res["ok"] else 2
    c, st = res["counts"], res["stats"]
    print(f"\n{APP_NAME} · 文化资源保护档案（heritage）")
    print(f"结论: {res['verdict']}（等级 {res['grade']}）")
    print(f"登记 {st['n_total']} 条（真实 {st['n_real']} / 示例占位 {st['n_placeholder']}）｜阻断 {c['阻断']} / 警告 {c['警告']} / 提示 {c['提示']}")
    print(f"来源出处覆盖 {st['pct_source']}%｜授权状态覆盖 {st['pct_auth']}%｜保护措施覆盖 {st['pct_measures']}%")
    for f in res["findings"][:12]:
        print(f"  [{f['level']}] {f['rule']} · {f['title']}（{f['location']}）")
    if len(res["findings"]) > 12:
        print(f"  …… 另有 {len(res['findings']) - 12} 条，见报告")
    print(f"报告: {files['html']}")
    print(f"清单: {files['csv']}")
    return 0 if res["ok"] else 2



def cmd_methods(args) -> int:
    from . import methods as M
    if getattr(args, "schema", False):
        import json as _json
        print(_json.dumps(M.schema(args.domain), ensure_ascii=False, indent=2))
        return 0
    vals = {}
    for item in args.set or []:
        if "=" not in item:
            print(f"[methods] --set 需要 key=value 形式，收到：{item}")
            return 2
        k, v = item.split("=", 1)
        vals[k.strip()] = v.strip()
    req = M.MethodsRequest(domain=args.domain, lang=args.lang, title=args.title or "", values=vals,
                           claim_dock=bool(args.claim_dock), claim_wet=bool(args.claim_wet),
                           involves_human=bool(args.involves_human), is_animal=bool(args.is_animal),
                           data_availability=args.data_availability or "", ai_tools=args.ai_tools or "")
    try:
        out = M.build(req)
    except KeyError as e:
        print(f"[methods] {e}")
        return 2
    paths = M.save(out, args.out or "methods_out")
    if args.json:
        import json as _json
        print(_json.dumps({"ok": out.ok, "domain": out.domain, "gaps": out.gaps,
                           "gaps_optional": out.gaps_optional, "blocks": out.blocks,
                           "files": paths}, ensure_ascii=False, indent=2))
    else:
        d = M.DOMAINS[out.domain]
        print(f"[methods] {d.cn}（{d.en}）｜语言 {args.lang}｜必填未填 {len(out.gaps)} 项，可选未填 {len(out.gaps_optional)} 项，阻断 {len(out.blocks)} 项")
        for g in out.gaps:
            print(f"  [待填] {g}")
        for g in out.gaps_optional:
            print(f"  [待填·可选] {g}")
        for b in out.blocks:
            print(f"  [阻断] {b}")
        print(f"[methods] 输出：{paths['md']}")
    return 0 if out.ok else 2


def cmd_ethnic(args) -> int:
    from .ethnic_medicine import cli as ec
    return {"init": ec.cmd_init, "check": ec.cmd_check, "run": ec.cmd_run,
            "guard": ec.cmd_guard, "lib": ec.cmd_lib, "methods": ec.cmd_methods}[args.ethnic_cmd](args)


def cmd_checkup(args) -> int:
    from .checkup import run_checkup

    res = run_checkup(args.manuscript, np_dir=getattr(args, "np", None), paper=getattr(args, "paper", None),
                      out_dir=getattr(args, "out", None), refs_dir=getattr(args, "refs_dir", None),
                      papercheck=getattr(args, "papercheck", None))
    files = res.get("files") or {}
    if getattr(args, "json", False):
        print(json.dumps({"ok": res["ok"], "verdict": res["verdict"], "grade": res["grade"],
                          "counts": res["counts"], "files": {k: str(v) for k, v in files.items() if v},
                          "numbers_audit": res.get("numbers_audit"),
                          "papercheck": res.get("papercheck")}, ensure_ascii=False))
        return 0 if res["ok"] else 2
    c = res["counts"]
    print(f"\n{APP_NAME} · 投稿前总检")
    print(f"结论: {res['verdict']}（等级 {res['grade']}）")
    print(f"通过 {c['PASS']} / 警告 {c['WARN']} / 不通过 {c['FAIL']} / 提示 {c['INFO']} / 未做 {c['SKIP']}")
    for it in res["items"]:
        if it["status"] in ("FAIL", "WARN"):
            print(f"  [{it['status_cn']}] {it['group_cn']} · {it['title']}：{it['detail']}")
    print(f"报告: {files.get('html') or files.get('md')}")
    print(f"清单: {files.get('xlsx')}")
    return 0 if res["ok"] else 2


def cmd_papercheck(args) -> int:
    from .papercheck import run_papercheck

    res = run_papercheck(args.paper, out_dir=getattr(args, "out", None), docx=not getattr(args, "no_docx", False))
    if getattr(args, "json", False):
        print(json.dumps({k: res[k] for k in ("score", "grade", "verdict", "counts", "files")}, ensure_ascii=False))
        return 0
    c = res["counts"]
    print(f"\n{APP_NAME} · 论文反向核查（papercheck）")
    print(f"论文: {res['paper_name']}（{res['chars']} 字 / {res['n_tables']} 张表）")
    print(f"综合评分: {res['score']} / 100（等级 {res['grade']}）")
    print(f"问题: 高 {c['高']} / 中 {c['中']} / 低 {c['低']}｜{res['verdict']}")
    for i, f in enumerate(res["findings"][:12], 1):
        print(f"  {i}. [{f['level']}] {f['rule']} · {f['title']}")
    if len(res["findings"]) > 12:
        print(f"  … 其余 {len(res['findings']) - 12} 条见报告")
    print(f"报告: {res['files'].get('html')}")
    print(f"明细: {res['files'].get('csv')}")
    return 0


def cmd_oa(args) -> int:
    from .oa import run_oa

    res = run_oa(getattr(args, "refs", None), dois=getattr(args, "doi", None), mailto=getattr(args, "mailto", ""),
                 out_dir=getattr(args, "out", None), pause=getattr(args, "pause", 0.25),
                 workers=getattr(args, "workers", 4))
    if getattr(args, "json", False):
        print(json.dumps({"summary": res["summary"], "files": res["files"]}, ensure_ascii=False))
        return 0
    s = res["summary"]
    print(f"\n{APP_NAME} · 开放获取（OA）全文定位")
    print(f"文献 {s['n_refs']} 条｜免费全文 {s['n_oa']}｜闭源 {s['n_closed']}｜未匹配 {s['n_not_matched']}｜失败 {s['n_error']}")
    for r in res["results"]:
        tag = "OA" if r["is_oa"] else "闭源/未找到"
        print(f"  [{r['index']}] {tag} · {(r['title'] or r['matched_title'])[:44]}")
        if r["paper_url"]:
            print(f"      免费全文: {r['paper_url']}")
    print(f"报告: {res['files']['html']}")
    print(f"清单: {res['files']['csv']}")
    return 0


def cmd_refs(args) -> int:
    from .refs import cli as rc
    if args.refs_cmd == "export-bib":
        return rc.cmd_export_bib(args)
    return rc.cmd_check(args)


def cmd_activate(args) -> int:
    from .licensing import activate
    res = activate(args.code)
    if res.get("valid"):
        print(f"✅ 激活成功！欢迎使用灵素 Lingshu（{res.get('author')} / {res.get('license')}）")
        print(f"   兑换码：{res.get('serial')} ｜ 有效期：{res.get('expiry')} ｜ 激活文件：{res.get('activation_file')}")
        print("   仅限免费非商业使用：可个人学习/教学/科研/免费帮他人；禁止收费、转售、付费代写。")
        return 0
    print(f"❌ 激活失败：{res.get('reason')}")
    from .licensing import GATE_MESSAGE
    print(GATE_MESSAGE)
    return 2


def cmd_status(args) -> int:
    from .licensing import activation_report, activation_status
    if getattr(args, "json", False):
        print(json.dumps(activation_status(), ensure_ascii=False, indent=2))
    else:
        print(activation_report())
    return 0


def cmd_provenance(args) -> int:
    from .provenance import detect_provenance, provenance_report
    p = Path(args.file)
    if getattr(args, "json", False):
        print(json.dumps(detect_provenance(p), ensure_ascii=False, indent=2))
    else:
        print(provenance_report(p))
    return 0 if detect_provenance(p).get("found") else 2


def main(argv=None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if not hasattr(args, "func"):
        ap.print_help()
        return 1
    # 兑换码门禁：除 activate/status/license/provenance/doctor 外，未激活一律拦截
    try:
        from .licensing import ALLOWED_WITHOUT_CODE, gate, is_activated
        _cmd = getattr(args, "cmd", None)
        if _cmd not in ALLOWED_WITHOUT_CODE and not is_activated():
            return gate(bool(getattr(args, "json", False)))
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001
        pass
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\n已中断", file=sys.stderr)
        return 130
    except (SystemExit, FileNotFoundError, ValueError) as exc:
        print(f"\n[错误] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
