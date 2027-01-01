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


# 学位层次档位（v0.49.0）：本科 / 硕士 / 博士对应不同的默认步骤组合
LEVEL_ALIASES = {
    "bachelor": "bachelor", "本科": "bachelor", "学士": "bachelor",
    "master": "master", "硕士": "master", "研究生": "master",
    "phd": "phd", "博士": "phd", "doctoral": "phd", "doctor": "phd",
}
LEVEL_CN = {"bachelor": "本科", "master": "硕士", "phd": "博士"}
LEVEL_PRESETS = {
    "bachelor": {"sensitivity": False, "proximity": False, "dock": False, "run_vina": False,
                 "top_genes": 5, "top_compounds": 5, "proximity_permutations": 1000},
    "master": {"sensitivity": True, "proximity": True, "dock": True, "run_vina": True,
               "top_genes": 5, "top_compounds": 5, "proximity_permutations": 1000},
    "phd": {"sensitivity": True, "proximity": True, "dock": True, "run_vina": True,
            "top_genes": 8, "top_compounds": 8, "proximity_permutations": 2000},
}


def normalize_level(level: Optional[str]) -> Optional[str]:
    if not level:
        return None
    key = LEVEL_ALIASES.get(str(level).strip().lower())
    if not key:
        raise ValueError(f"未知学位层次：{level}（可选 bachelor/master/phd 或 本科/硕士/博士）")
    return key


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
    sensitivity: Optional[bool] = None,
    proximity: Optional[bool] = None,
    proximity_permutations: Optional[int] = None,
    dock: Optional[bool] = None,
    run_vina: Optional[bool] = None,
    top_genes: Optional[int] = None,
    top_compounds: Optional[int] = None,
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
    level: Optional[str] = None,
) -> Dict:
    """运行完整研究工作流。返回步骤状态、各输出路径与关键数字。

    level：学位层次档位（bachelor/master/phd 或 本科/硕士/博士）。
      未显式传入的步骤开关按档位默认值补齐：
        本科：仅主流程（不做敏感性/邻近度/对接）
        硕士：+参数敏感性 +网络邻近度 +分子对接（尝试实际运行 Vina）
        博士：同硕士，核心基因/成分默认取 8、置换次数 2000
      注意：Vina 未安装时对接只能生成输入与脚本，汇总中会标为“未实际执行”，不得声称有结合能。
    """
    out = Path(out)
    _level = normalize_level(level)
    _preset = LEVEL_PRESETS.get(_level, {}) if _level else {}
    if sensitivity is None:
        sensitivity = bool(_preset.get("sensitivity", True))
    if proximity is None:
        proximity = bool(_preset.get("proximity", False))
    if dock is None:
        dock = bool(_preset.get("dock", False))
    if run_vina is None:
        run_vina = bool(_preset.get("run_vina", False))
    if top_genes is None:
        top_genes = int(_preset.get("top_genes", 5))
    if top_compounds is None:
        top_compounds = int(_preset.get("top_compounds", 5))
    if proximity_permutations is None:
        proximity_permutations = int(_preset.get("proximity_permutations", 1000))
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
                "redock_pairs": int(dres.get("redock_pairs", 0)),
            }
            # 若实际跑了 Vina，顺手解析对接结果（亲和力表 + 2D 相互作用图）
            if dres.get("executed"):
                try:
                    from .np.dock_results import analyze_docking

                    ares = analyze_docking(dres["docking_dir"])
                    dock_info["analysis"] = str(ares["out_dir"])
                    dock_info["n_ok"] = int(ares["n_ok"])
                    _rd = ares.get("redock") or {}
                    dock_info["redock_run"] = int(_rd.get("n_run", 0))
                    dock_info["redock_pass"] = int(_rd.get("n_pass", 0))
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
                                  prox_info, {"sensitivity": sensitivity, "proximity": proximity,
                                              "dock": dock, "manuscript": manuscript, "level": _level}, title)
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
            "level": _level,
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


_LEVEL_REQUIREMENTS = {
    "bachelor": ["np", "manuscript"],
    "master": ["np", "sensitivity", "proximity", "dock_run", "manuscript"],
    "phd": ["np", "sensitivity", "proximity", "dock_run", "manuscript"],
}


def _level_coverage_md(level: str, steps: List[Dict], dock_info: Dict, ms_info: Dict) -> List[str]:
    """学位层次步骤覆盖表 + 达标结论（缺项必须写明，不允许口头声称完成）。"""
    st = {str(s.get("step", "")): s for s in steps}

    def _done(key: str) -> str:
        for name, s in st.items():
            if key in name:
                return str(s.get("status", ""))
        return "未运行"

    rows = [
        ("网络药理学主流程", "完成" if _done("网络药理学") == "完成" else _done("网络药理学"), "成分/靶点/PPI/富集/网络"),
        ("参数敏感性分析", _done("敏感性") if _done("敏感性") != "未运行" else "未运行", "阈值扰动下结论是否稳定"),
        ("网络邻近度分析", _done("邻近度") if _done("邻近度") != "未运行" else "未运行", "Guney 2016 置换检验"),
        ("分子对接（实际运行 Vina）",
         ("已实际运行并解析" if dock_info.get("executed") else ("仅生成输入（未执行 Vina）" if dock_info else ("未准备" if _done("对接") == "未运行" else _done("对接")))),
         "未实际运行时不得写结合能数值"),
        ("论文素材包（图/表/草稿）", "完成" if ms_info else "未生成", "图（PNG/PDF/SVG）+ 表 + 方法/结果草稿"),
    ]
    lines = ["", f"## 学位层次覆盖：{LEVEL_CN.get(level, level)}（--level {level}）", "",
             "| 要求项 | 状态 | 说明 |", "| --- | --- | --- |"]
    for name, status, note in rows:
        mark = "✓" if status in ("完成", "已实际运行并解析") else ("—" if status in ("未运行", "未生成", "未准备") else "✗")
        lines.append(f"| {name} | {mark} {status} | {note} |")
    reqs = _LEVEL_REQUIREMENTS.get(level, [])
    missing = []
    if "np" in reqs and _done("网络药理学") != "完成":
        missing.append("网络药理学主流程未完成")
    if "sensitivity" in reqs and _done("敏感性") != "完成":
        missing.append("参数敏感性分析未完成")
    if "proximity" in reqs and _done("邻近度") != "完成":
        missing.append("网络邻近度分析未完成")
    if "dock_run" in reqs and not (dock_info and dock_info.get("executed")):
        missing.append("分子对接未实际运行（仅准备输入不算完成；需本机安装 AutoDock Vina + Open Babel，详见 README/使用说明）")
    if "manuscript" in reqs and not ms_info:
        missing.append("论文素材包未生成")
    lv_cn = LEVEL_CN.get(level, level)
    if missing:
        lines.append("")
        lines.append(f"**结论：当前产出未达到{lv_cn}层次的全部要求**，未满足项：" + "；".join(missing) + "。未实际运行的步骤不得在论文中声称已完成。")
    else:
        lines.append("")
        lines.append(f"**结论：当前产出已达到{lv_cn}层次流程要求**（步骤齐全；统计口径与结论仍需按目标期刊要求人工复核）。")
    return lines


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
    if (flags or {}).get("level"):
        lines += _level_coverage_md(flags["level"], steps, dock_info, ms_info)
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
            + (f"已执行并解析，成功 {dock_info.get('n_ok', 0)} 对；重对接验证 {dock_info.get('redock_pass', 0)}/{dock_info.get('redock_run', 0)} 通过"
               if dock_info.get("executed") else "仅生成输入与运行脚本（未执行 Vina）")
            + (f"；已准备重对接阳性对照 {dock_info.get('redock_pairs')} 个受体" if dock_info.get("redock_pairs") else "")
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
            "- `manuscript/投稿稿骨架.md`（及 `.docx`）—— 题名页、Highlights、中英文结构式摘要、关键词、Declarations 模板（占位项需作者补全）",
            "- `manuscript/参考文献_多格式.md` —— 方法学引用的 GB/T 7714 / Vancouver / APA 7 / AMA 11 四种格式导出",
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
