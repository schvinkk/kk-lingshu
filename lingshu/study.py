"""一键全流程工作台（lingshu study）。

把一次完整研究需要的步骤串起来：
  处方分析（可选）→ 网络药理学 → 参数敏感性（可选）→ 分子对接准备（可选）→ 论文素材包 → 汇总报告

面向“把项目库交给 AI，说一句话就要结果”的场景：给一个药材组合（或一个处方文件）+ 疾病名，
就能在同一个输出目录得到全部图表、表格、报告、合规自检与论文草稿。
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from .config import APP_CN, APP_NAME, DEFAULTS, VERSION
from .datasets import load_pack
from .pipeline import NPOptions, run_np, run_rx


def _log(msg: str) -> None:
    print(f"[灵素] {msg}", file=sys.stderr, flush=True)


def run_study(
    pack: str,
    herbs: Sequence[str],
    disease: str,
    out: str | Path,
    rx_input: Optional[str | Path] = None,
    disease_genes: Optional[Sequence[str]] = None,
    disease_merge: str = "union",
    disease_max_targets: int = 1200,
    ob: float = DEFAULTS.ob_cutoff,
    dl: float = DEFAULTS.dl_cutoff,
    ppi_score: int = DEFAULTS.ppi_score,
    fdr: float = DEFAULTS.fdr_alpha,
    hub_method: str = "mcc",
    hub_n: int = DEFAULTS.hub_top_n,
    sensitivity: bool = True,
    proximity: bool = False,
    proximity_permutations: int = 1000,
    dock: bool = False,
    run_vina: bool = False,
    top_genes: int = 5,
    top_compounds: int = 5,
    manuscript: bool = True,
    title: Optional[str] = None,
    outline: Optional[str] = None,
    examples: Optional[Sequence[str]] = None,
    target_journal: Optional[str] = None,
    refs: Optional[str] = None,
    refs_text: Optional[str] = None,
    refs_offline: bool = False,
    normalize_processing: bool = False,
    herb_properties: Optional[str] = None,
    normalize_terms: bool = False,
    liang_grams: Optional[float] = None,
    herb_aliases: Optional[str] = None,
    term_overrides: Optional[str] = None,
    auto_pack: bool = True,
    herbs_from_rx: Optional[str] = None,
) -> Dict:
    """运行完整研究工作流。返回步骤状态、各输出路径与关键数字。"""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    steps: List[Dict] = []
    outputs: Dict[str, str] = {}

    def _record(name: str, status: str, detail: str, path: Optional[Path] = None) -> None:
        row = {"step": name, "status": status, "detail": detail}
        if path is not None:
            row["output"] = str(path)
            if status in ("完成",):
                outputs[name] = str(path)
        steps.append(row)
        _log(f"{name}：{status} — {detail}")

    # ---------------- 1) 处方分析（可选） ----------------
    rx_out: Optional[Path] = None
    rx_counts: Dict = {}
    if rx_input:
        rx_out = out / "rx"
        try:
            rres = run_rx(
                input_path=rx_input, out=rx_out,
                title=(title + " · 处方用药规律") if title else "中药处方用药规律分析报告",
                normalize_processing=normalize_processing, herb_properties=herb_properties,
                normalize_terms=normalize_terms, liang_grams=liang_grams,
                herb_aliases=herb_aliases, term_overrides=term_overrides,
            )
            rx_counts = rres["counts"]
            _record(
                "处方分析", "完成",
                f"方剂 {rx_counts['n_formulas']} 首 / 药物 {rx_counts['n_herbs']} 味 / 规则 {rx_counts['n_rules']} 条"
                + (f"（术语规范化排除阻断方剂 {rx_counts.get('n_blocked_formulas', 0)} 首）"
                   if normalize_terms else ""),
                rx_out,
            )
        except Exception as exc:  # 处方分析失败不阻断网络药理学主线
            _record("处方分析", "失败", str(exc)[:160], rx_out)
            rx_out = None

    # ---------------- 1b) 处方核心药组 → 网络药理学药材（可选） ----------------
    herbs = list(herbs)
    rx_selected_info: Optional[Dict] = None
    if herbs_from_rx not in (None, "", False):
        if rx_out is None:
            raise RuntimeError("--herbs-from-rx 需要同时提供 --rx-input 且处方分析成功（未得到 rx 结果目录）")
        from .rx.bridge import select_rx_core_herbs

        raw = str(herbs_from_rx).strip().lower()
        if raw in ("auto", ""):
            rank = 1
        else:
            try:
                rank = int(raw)
            except ValueError:
                raise RuntimeError("--herbs-from-rx 只接受不带值 / auto / 正整数（第几组核心药组）")
            if rank < 1:
                raise RuntimeError("--herbs-from-rx 的序号必须 ≥ 1")
        try:
            sel = select_rx_core_herbs(rx_out, rank=rank)
        except SystemExit as exc:
            raise RuntimeError(str(exc))
        herbs = list(sel["herbs"])
        rx_selected_info = sel
        _record(
            "处方核心药组 → 网络药理学药材", "完成",
            f"{sel['name']}（{sel['source']}；{sel['evidence']}）：{'、'.join(herbs)}",
            Path(sel["path"]),
        )

    # ---------------- 2) 网络药理学（主步骤，必需） ----------------
    np_out = out / "np"
    np_counts: Dict = {}
    auto_info: Dict = {}
    pack_spec = pack
    try:
        if auto_pack and herbs:
            from .sources.symmap import ensure_pack_for_herbs

            data, auto_info = ensure_pack_for_herbs(
                pack, list(herbs), auto=True, out_dir=out / "data_pack_symmap", ob=ob, dl=dl,
            )
            if auto_info:
                pack_spec = str(auto_info["out"])
                am = auto_info["meta"]
                _record(
                    "数据包自动构建（SymMap v2.0）", "完成",
                    f"{am['n_herbs']} 味药 / {am['n_compounds']} 个成分 / {am['n_pairs']} 条成分-靶点"
                    "（免注册公开接口；未执行 DL 筛选，见 pack.json）",
                    Path(pack_spec),
                )
        else:
            data = load_pack(pack)
        opt = NPOptions(
            pack=data,
            herbs=list(herbs) if herbs else [],
            disease=disease,
            out=np_out,
            disease_genes=list(disease_genes) if disease_genes else None,
            disease_merge=disease_merge,
            disease_max_targets=disease_max_targets,
            ob=ob,
            dl=dl,
            ppi_score=ppi_score,
            hub_n=hub_n,
            hub_method=hub_method,
            fdr=fdr,
            title=title or "中药网络药理学分析报告",
        )
        nres = run_np(opt)
        np_counts = dict(nres["ctx"]["counts"])
        _record(
            "网络药理学", "完成",
            f"活性成分 {np_counts['n_compounds']} / 共同靶点 {np_counts['n_shared']} / "
            f"PPI {np_counts['n_ppi_nodes']} 节点 / 显著 KEGG {np_counts['n_kegg_sig']}",
            np_out,
        )
    except BaseException as exc:  # noqa: BLE001 - 需要把失败写进汇总再上抛
        _record("网络药理学", "失败", str(exc)[:200], np_out)
        _write_summary(out, steps, outputs, rx_counts, np_counts, {}, {}, {}, {}, title)
        raise RuntimeError(f"网络药理学步骤失败：{exc}") from exc

    # ---------------- 3) 参数敏感性分析 ----------------
    if sensitivity:
        sen_out = out / "sensitivity"
        try:
            from .np.sensitivity import run_sensitivity

            sres = run_sensitivity(
                pack_name=pack_spec, herbs=list(herbs) if herbs else None, disease=disease,
                out=sen_out, disease_genes=disease_genes, disease_merge=disease_merge,
                ob=ob, dl=dl, ppi_score=ppi_score, hub_method=hub_method, hub_n=hub_n, fdr=fdr,
            )
            n_scen = int(len(sres["table"]))
            _record("参数敏感性", "完成", f"{n_scen} 档阈值扰动，结论稳定性表已生成", sen_out)
        except BaseException as exc:  # noqa: BLE001
            _record("参数敏感性", "失败", str(exc)[:160], sen_out)

    # ---------------- 3b) 网络邻近度（可选） ----------------
    prox_info: Dict = {}
    if proximity:
        prox_out = out / "proximity"
        try:
            from .np.proximity import run_proximity

            pres = run_proximity(
                out=prox_out, run_dir=np_out, ppi_score=ppi_score,
                permutations=proximity_permutations,
            )
            prox_info = dict(pres["summary"])
            _record(
                "网络邻近度", "完成",
                f"d(A,B) = {prox_info.get('d_ab')}，z = {prox_info.get('z_d_ab')}，"
                f"p = {prox_info.get('p_d_ab')}；{prox_info.get('interpretation')}",
                prox_out,
            )
        except BaseException as exc:  # noqa: BLE001
            _record("网络邻近度", "失败", str(exc)[:160], prox_out)

    # ---------------- 4) 分子对接准备（可选） ----------------
    dock_out: Optional[Path] = None
    dock_info: Dict = {}
    if dock:
        dock_out = out / "dock"
        try:
            from .np.dock import prep_docking

            dres = prep_docking(
                out=dock_out,
                hub_csv=np_out / "tables" / "hub_genes.csv",
                compounds_csv=np_out / "tables" / "compounds.csv",
                top_genes=top_genes, top_compounds=top_compounds, run=run_vina,
            )
            dock_info = {
                "pairs": int(len(dres["summary"])),
                "executed": bool(dres.get("executed")),
                "vina_found": bool(dres.get("vina_found")),
                "docking_dir": str(dres["docking_dir"]),
            }
            # 若实际跑了 Vina，顺手解析对接结果（亲和力表 + 2D 相互作用图）
            if dres.get("executed"):
                try:
                    from .np.dock_results import analyze_docking

                    ares = analyze_docking(dres["docking_dir"])
                    dock_info["analysis"] = str(ares["out_dir"])
                    dock_info["n_ok"] = int(ares["n_ok"])
                except BaseException as exc:  # noqa: BLE001
                    dock_info["analysis_error"] = str(exc)[:160]
            _record(
                "分子对接", "完成",
                f"准备 {dock_info['pairs']} 对；" + ("已执行 Vina 并解析结果" if dock_info.get("executed")
                                                    else "已生成输入与运行脚本（未执行 Vina）"),
                dock_out,
            )
        except BaseException as exc:  # noqa: BLE001
            _record("分子对接", "失败", str(exc)[:160], dock_out)

    # ---------------- 5) 论文素材包 ----------------
    ms_out: Optional[Path] = None
    ms_info: Dict = {}
    if manuscript:
        ms_out = out / "manuscript"
        try:
            from .manuscript import build_manuscript

            mres = build_manuscript(
                np_dir=np_out,
                rx_dir=rx_out,
                dock_dir=dock_out if (dock_out is not None and dock_out.exists()) else None,
                out_dir=ms_out,
                title=title,
                outline=outline,
                examples=examples,
                target_journal=target_journal,
                refs=refs,
                refs_text=refs_text,
                refs_offline=refs_offline,
            )
            ms_info = {
                "markdown": str(mres["markdown"]),
                "docx": str(mres["docx"]) if mres.get("docx") else None,
                "bibtex": str(mres["bibtex"]),
                "n_figures": int(mres["n_figures"]),
                "n_tables": int(mres["n_tables"]),
                "writing_pack_md": str(mres["writing_pack_md"]),
                "writing_pack_docx": str(mres["writing_pack_docx"]) if mres.get("writing_pack_docx") else None,
                "facts_csv": str(mres["facts_csv"]),
                "materials_csv": str(mres["materials_csv"]),
                "references_check_csv": str(mres["references_check_csv"]),
                "claim_map_template_csv": str(mres["claim_map_template_csv"]),
                "n_facts": int(mres["n_facts"]),
                "n_materials": int(mres["n_materials"]),
                "refs_summary": mres.get("refs_summary"),
                "refs_dir": str(mres["refs_dir"]) if mres.get("refs_dir") else None,
            }
            _record(
                "论文素材包", "完成",
                f"中文草稿 + BibTeX + 写作工作包；收录 {ms_info['n_figures']} 张图、{ms_info['n_tables']} 个表、{ms_info['n_facts']} 条事实",
                ms_out,
            )
        except BaseException as exc:  # noqa: BLE001
            _record("论文素材包", "失败", str(exc)[:160], ms_out)

    # ---------------- 6) 科研流程与报告规范自检 ----------------
    try:
        from .checklist import discover, run_checklist, summarize, write_checklist

        ck_dirs = discover(out)
        ck_rows = run_checklist(ck_dirs)
        ck_cnt = summarize(ck_rows)
        ck_path = write_checklist(ck_dirs, out / "科研流程与报告自检.md")
        _record(
            "科研流程自检", "完成",
            f"有证据 {ck_cnt['ok']} 项 / 需人工确认 {ck_cnt['manual']} 项 / 缺证据 {ck_cnt['missing']} 项",
            ck_path,
        )
    except BaseException as exc:  # noqa: BLE001
        _record("科研流程自检", "失败", str(exc)[:160])

    summary_path = _write_summary(out, steps, outputs, rx_counts, np_counts, dock_info, ms_info,
                                  prox_info, {"sensitivity": sensitivity}, title)
    manifest = {
        "tool": f"{APP_NAME} v{VERSION}",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "params": {
            "pack": pack_spec, "herbs": list(herbs), "disease": disease,
            "herbs_from_rx": herbs_from_rx,
            "rx_selected_core": rx_selected_info,
            "auto_pack": {"built": bool(auto_info), "out": str(auto_info["out"]) if auto_info else None},
            "disease_genes": [str(x) for x in (disease_genes or [])], "disease_merge": disease_merge,
            "disease_max_targets": disease_max_targets,
            "ob": ob, "dl": dl, "ppi_score": ppi_score, "fdr": fdr,
            "hub_method": hub_method, "hub_n": hub_n,
            "sensitivity": sensitivity, "proximity": proximity,
            "proximity_permutations": proximity_permutations, "dock": dock, "run_vina": run_vina,
            "top_genes": top_genes, "top_compounds": top_compounds,
            "manuscript": manuscript, "rx_input": str(rx_input) if rx_input else None,
            "outline": str(outline) if outline else None,
            "examples": [str(x) for x in (examples or [])],
            "refs": str(refs) if refs else None,
            "target_journal": target_journal,
        },
        "steps": steps,
        "outputs": outputs,
        "summary_md": str(summary_path),
    }
    (out / "study_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), "utf-8"
    )
    return {
        "out": out,
        "steps": steps,
        "outputs": outputs,
        "summary_md": summary_path,
        "manifest": out / "study_manifest.json",
        "rx": rx_counts,
        "np": np_counts,
        "dock": dock_info,
        "manuscript": ms_info,
        "proximity": prox_info,
    }


def _write_summary(
    out: Path,
    steps: List[Dict],
    outputs: Dict[str, str],
    rx_counts: Dict,
    np_counts: Dict,
    dock_info: Dict,
    ms_info: Dict,
    prox_info: Dict,
    flags: Dict,
    title: Optional[str],
) -> Path:
    lines = [
        f"# {title or '中药网络药理学 + 处方分析'} · 一键工作流汇总",
        "",
        f"生成：{APP_NAME}（{APP_CN}）v{VERSION} · {date.today().isoformat()}",
        "",
        "## 一、步骤与状态",
        "",
        "| 步骤 | 状态 | 说明 | 输出目录 |",
        "| --- | --- | --- | --- |",
    ]
    for s in steps:
        lines.append(f"| {s['step']} | {s['status']} | {s['detail']} | {s.get('output', '—')} |")
    lines += ["", "## 二、核心结果", ""]
    if rx_counts:
        lines += [
            f"- 处方分析：方剂 {rx_counts.get('n_formulas')} 首，药物 {rx_counts.get('n_herbs')} 味，"
            f"关联规则 {rx_counts.get('n_rules')} 条，共现边 {rx_counts.get('n_edges')} 条",
        ]
    if np_counts:
        lines += [
            f"- 网络药理学：活性成分 {np_counts.get('n_compounds')} 个，成分靶点 {np_counts.get('n_target_genes')} 个，"
            f"疾病靶点 {np_counts.get('n_disease_targets')} 个，共同靶点 {np_counts.get('n_shared')} 个",
            f"- PPI：{np_counts.get('n_ppi_nodes')} 节点 / {np_counts.get('n_ppi_edges')} 边；"
            f"MCODE 模块 {np_counts.get('n_modules')} 个；显著 GO 条目 {np_counts.get('n_go_sig')} 个、"
            f"显著 KEGG 通路 {np_counts.get('n_kegg_sig')} 条",
        ]
    if prox_info:
        lines.append(
            f"- 网络邻近度：d(A,B) = {prox_info.get('d_ab')}，z = {prox_info.get('z_d_ab')}，"
            f"p = {prox_info.get('p_d_ab')}；{prox_info.get('interpretation')}"
        )
    if dock_info:
        lines.append(
            f"- 分子对接：准备 {dock_info.get('pairs')} 对；"
            + (f"已执行并解析，成功 {dock_info.get('n_ok', 0)} 对" if dock_info.get("executed")
               else "仅生成输入与运行脚本（未执行 Vina）")
        )
    if ms_info:
        lines.append(
            f"- 论文素材包：{ms_info.get('n_figures')} 张图、{ms_info.get('n_tables')} 个表，"
            f"草稿 {ms_info.get('markdown')}"
        )
    lines += [
        "",
        "## 三、交付文件导航",
        "",
        "- `科研流程与报告自检.md` —— 按论文/指南步骤核对：有证据 / 缺证据 / 需人工确认",
        "- `np/report.html` —— 网络药理学单文件报告（图内嵌，浏览器直接打开）",
        "- `np/网络药理学报告.docx` —— 可编辑 Word 报告（标题/KPI/图/核心表/方法学/数据来源，可批注、转 PDF）",
        "- `np/网络药理学结果.xlsx` —— 多 sheet 结果表",
        "- `np/figures/` —— 每张图均含 PNG(300dpi) + PDF + SVG",
        "- `np/tables/` —— 全部明细 CSV",
        "- `np/合规自检.md` —— 对照 SCM 0061—2021 的逐项证据",
        "- `np/run_manifest.json` —— 数据源、参数、版本、检索时间",
    ]
    if rx_counts:
        lines += [
            "- `rx/report.html` —— 处方分析报告；`rx/处方分析报告.docx` —— 可编辑 Word 报告；`rx/处方分析结果.xlsx`；`rx/figures/` 与 `rx/tables/`",
            "- `rx/tables/herb_attr_combos.csv` —— 性-味 / 性-味-归经组合（PCCMM）统计",
        ]
    if prox_info:
        lines += ["- `proximity/proximity.csv`、`proximity/network_proximity.md`、`proximity/figures/` —— 网络邻近度结果与零分布图"]
    if dock_info:
        lines += ["- `dock/docking/` —— 对接输入、配置、运行脚本；实际执行后有 `analysis/` 亲和力表与 2D 相互作用图"]
    if ms_info:
        lines += [
            "- `manuscript/论文素材包.md`（及 `.docx`）、`references.bib`、`figures/`、`tables/`",
            "- `manuscript/写作工作包.md`（及 `.docx`）、`事实台账.csv`、`用户材料登记.csv`、`文献核验清单.csv` —— 论文写作时逐条核对数字与文献，不得编造",
        ]
    lines += [
        "",
        "## 四、建议的下一步",
        "",
        "1. 打开 `np/report.html` 或 `np/网络药理学报告.docx` 先整体过一遍图表、方法与数字；",
        ("2. 网络邻近度结果见 `proximity/network_proximity.md`（Guney 2016 方法，置换检验）；" if prox_info else
         "2. 用 `lingshu np proximity --run " + str(out / "np") + " --out " + str(out / "proximity")
         + "` 计算药材靶点与疾病靶点的网络邻近度（Guney 2016 方法，置换检验）；"),
        "3. 若 `sensitivity/` 显示结论对阈值不稳，在论文中如实报告并说明局限性；",
        "4. 若需要真实分子对接：安装 AutoDock Vina + OpenBabel 后，在 `dock/` 下运行 `bash run_dock.sh`，"
        "再执行 `lingshu np dock-analyze --dir " + str(out / "dock") + "`；",
        "5. 所有结果均为计算预测，写作时须在讨论中说明需实验验证。",
        "",
    ]
    p = out / "study_summary.md"
    p.write_text("\n".join(lines), "utf-8")
    return p
