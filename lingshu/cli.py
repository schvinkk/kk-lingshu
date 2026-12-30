"""命令行入口：lingshu np / rx / data / doctor。"""

from __future__ import annotations

import argparse
import json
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
    pack = load_pack(args.pack)
    out = Path(args.out)
    opt = NPOptions(
        pack=pack,
        herbs=_herbs(args.herbs) if args.herbs else [],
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
            },
            ensure_ascii=False,
        ))
        return 0

    c = ctx["counts"]
    print(f"\n{APP_NAME} · 网络药理学分析完成\n" + "-" * 52)
    print(f"数据包      : {ctx['pack_name']}")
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
    print("-" * 52)
    print("高频药物（前 10）:")
    _print_df(res["tables"].get("herb_frequency"), 10)
    if res["tables"].get("rules") is not None and not res["tables"]["rules"].empty:
        print("\n关联规则（按提升度前 8）:")
        _print_df(res["tables"]["rules"][["rule", "support", "confidence", "lift"]], 8)
    print(f"\n结果目录: {args.out}\nHTML 报告: {res['report']}")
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
        }
        print(json.dumps(payload, ensure_ascii=False))
        return 0
    print(f"\n{APP_NAME} · 论文素材包")
    print(f"Markdown : {res['markdown']}")
    print(f"Word     : {res['docx'] if res['docx'] else '未生成（安装 python-docx 后可输出 .docx）'}")
    print(f"BibTeX   : {res['bibtex']}")
    print(f"收录图片 : {res['n_figures']} 张；关键表格 : {res['n_tables']} 个")
    print(f"说明     : 方法/结果数字均取自运行 manifest 与 tables，请在此基础上结合文献改写。")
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
            sensitivity=not args.skip_sensitivity,
            proximity=args.proximity,
            proximity_permutations=args.proximity_permutations,
            dock=args.dock,
            run_vina=args.run_vina,
            top_genes=args.top_genes,
            top_compounds=args.top_compounds,
            manuscript=not args.no_manuscript,
            title=args.title,
            normalize_processing=args.normalize_processing,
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
    from .rx.bridge import build_rx_np_jobs

    pack = load_pack(args.pack)
    res = build_rx_np_jobs(
        args.rx_run, pack.herb_names(), args.disease,
        top_pairs=args.top_pairs, top_herbs=args.top_herbs, top_communities=args.top_communities,
    )
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    jobs = res["jobs"]
    jobs_path = out / "jobs.csv"
    jobs.to_csv(jobs_path, index=False, encoding="utf-8-sig")
    if args.json and args.spec_only:
        print(json.dumps({"jobs": str(jobs_path), "n_jobs": len(jobs), "notes": res["notes"]}, ensure_ascii=False))
        return 0 if len(jobs) else 2
    print(f"\n{APP_NAME} · 处方 → 网络药理学 任务生成（数据包：{args.pack}）")
    print(f"处方药 {res['n_rx_herbs']} 味，数据包覆盖 {len(res['matched_herbs'])} 味；生成任务 {len(jobs)} 条")
    if not jobs.empty:
        _print_df(jobs, 30)
    for n in res["notes"]:
        print("提示：" + n)
    print(f"任务表: {jobs_path}")
    if jobs.empty or args.spec_only:
        if not jobs.empty:
            print(f"下一步： lingshu np batch --spec {jobs_path} --pack {args.pack} --out {out / 'batch'}")
        return 0 if not jobs.empty else 2
    br = run_np_batch(
        jobs_path, out / "batch", pack_name=args.pack,
        hub_method=args.hub_method, hub_n=args.hub_n,
    )
    print(f"\n批量汇总: {br['summary_path']}\n子目录  : {out / 'batch'}")
    return 0


def cmd_rx_demo(args) -> int:
    from .config import data_file

    args.input = str(data_file("formulas_insomnia.csv"))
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
    df = pd.DataFrame(rows)
    print(f"{APP_NAME} v{VERSION} 环境体检")
    _print_df(df, 10)
    print(f"\n缓存目录：{cache_dir()}")
    return 0 if (df["状态"] == "OK").all() else 2


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="lingshu",
        description=f"{APP_NAME}（{APP_CN}）— 开源中药网络药理学与处方分析引擎",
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

    ms = sub.add_parser("manuscript", help="论文素材包：汇总 np/rx/dock 结果生成中文论文草稿(md/docx)、参考文献与图表副本")
    ms.add_argument("--np", help="网络药理学输出目录")
    ms.add_argument("--rx", help="处方分析输出目录")
    ms.add_argument("--dock", help="对接结果目录（含 analysis/docking_results.csv）")
    ms.add_argument("--out", default="./manuscript", help="输出目录")
    ms.add_argument("--title", help="论文题目（默认自动生成）")
    ms.add_argument("--author")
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
        p.add_argument("--verify-enrichr", action="store_true",
                       help="用 Enrichr 在线服务交叉验证富集结果（写入 tables/enrichr_check.csv）")
        p.add_argument("--libraries", default="GO_BP,GO_CC,GO_MF,KEGG",
                       help="富集基因集库，逗号分隔，可选 GO_BP,GO_CC,GO_MF,KEGG,Reactome")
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
    r.add_argument("--no-mie", action="store_true", help="跳过改进互信息、核心药组与候选新方")
    r.set_defaults(func=cmd_rx)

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
    st.add_argument("--skip-sensitivity", action="store_true", help="跳过参数敏感性分析（更快）")
    st.add_argument("--proximity", action="store_true", help="加做网络邻近度分析（Guney 2016，置换检验）")
    st.add_argument("--proximity-permutations", type=int, default=1000, help="网络邻近度置换次数（默认 1000）")
    st.add_argument("--dock", action="store_true", help="同时准备分子对接输入（配合 --run-vina 可实际执行）")
    st.add_argument("--run-vina", action="store_true", help="--dock 时若本机有 vina/obabel 则实际执行对接")
    st.add_argument("--top-genes", type=int, default=5)
    st.add_argument("--top-compounds", type=int, default=5)
    st.add_argument("--no-manuscript", action="store_true", help="不生成论文素材包")
    st.add_argument("--normalize-processing", action="store_true", help="处方分析时归一炮制名（炙甘草→甘草 等）")
    st.add_argument("--title", default=None, help="研究题目（用于报告与论文草稿）")
    st.add_argument("--out", default="./lingshu_study", help="输出目录")
    st.add_argument("--json", action="store_true")
    st.set_defaults(func=cmd_study)

    # --- 本地 Web 界面 ---
    tn = rx_sub.add_parser("to-np", help="联动：把处方高频药对/核心药组转成网络药理学批量任务")
    tn.add_argument("--rx-run", required=True, help="处方分析结果目录（rx run 的 --out）")
    tn.add_argument("--pack", required=True, help="数据包（内置名或目录；必须含相应药材的成分-靶点数据）")
    tn.add_argument("--disease", required=True, help="疾病名（Open Targets 英文名）或中文描述")
    tn.add_argument("--out", default="./lingshu_rx2np", help="输出目录（jobs.csv 与 batch/）")
    tn.add_argument("--top-pairs", type=int, default=5, help="取前 N 个核心药对（默认 5）")
    tn.add_argument("--top-communities", type=int, default=3, help="取前 N 个核心药组（默认 3）")
    tn.add_argument("--top-herbs", type=int, default=5, help="高频药 TopN 合并作一个任务（默认 5）")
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

    imp = data_sub.add_parser("import", help="从 TCMSP/ETCM 等导出表生成数据包")
    imp.add_argument("--files", nargs="+", required=True, help="成分表 / 靶点表（csv/xlsx，可多个）")
    imp.add_argument("--out", required=True, help="输出数据包目录")
    imp.add_argument("--name", default="imported")
    imp.add_argument("--source", default="TCMSP", help="数据来源标注（TCMSP/ETCM/SymMap/…）")
    imp.add_argument("--herb", default=None, help="若表里没有药名列，可整体标注为某味药")
    imp.add_argument("--preset", default="auto", choices=["auto", "tcmsp", "batman", "herb", "etcm", "symmap"],
                     help="导出表来源预设（自动识别失败时指定：batman=BATMAN-TCM、herb=HERB、etcm=ETCM、symmap=SymMap）")
    imp.set_defaults(func=cmd_data)

    sub.add_parser("doctor", help="检查网络与依赖").set_defaults(func=cmd_doctor)
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if not hasattr(args, "func"):
        ap.print_help()
        return 1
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
