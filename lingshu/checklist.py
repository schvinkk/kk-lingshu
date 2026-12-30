"""科研流程与报告规范自检（v0.13）。

把文献里常见的"研究步骤 / 报告要求"变成可以对着一份输出目录逐项核对的清单：
处方数据与清洗 → 处方数据挖掘 → 网络药理学 → 参数敏感性 → 对接/邻近度 → 湿实验验证 → 论文素材 → 可复现性。

只做三件事：
- 有证据：输出目录里确实落了文件/字段，并指出在哪；
- 缺证据：该做但没做，给出可执行的补做命令；
- 需人工确认：统计工具不能替你判断的（如"预测未被写成疗效证明""新方仅是假说"），提醒作者核对。

不评价研究本身，也不替代审稿/导师把关。文献依据见 docs/科研写作与文献对照.md。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from .config import VERSION

OK, MISS, MANUAL, NA = "ok", "missing", "manual", "na"
_MARK = {OK: "✅", MISS: "⬜", MANUAL: "⚠️", NA: "—"}


def _read_json(p: Path) -> Dict:
    try:
        return json.loads(p.read_text("utf-8"))
    except Exception:
        return {}


def _read_csv_head(p: Path, nrows: int = 1):
    try:
        import pandas as pd

        return pd.read_csv(p, nrows=nrows)
    except Exception:
        return None


def _has_text(p: Path, words) -> bool:
    try:
        txt = p.read_text("utf-8", errors="ignore")
    except Exception:
        return False
    return any(w in txt for w in words)


def discover(study: Optional[str | Path] = None) -> Dict[str, Optional[Path]]:
    """从 study 目录（或任意输出目录）发现各模块目录。"""
    dirs: Dict[str, Optional[Path]] = {
        "study": None, "rx": None, "np": None, "sensitivity": None, "proximity": None,
        "dock": None, "wet": None, "manuscript": None,
    }
    if study is None:
        return dirs
    root = Path(study)
    dirs["study"] = root

    def has_manifest(d: Path) -> bool:
        return (d / "run_manifest.json").exists()

    for name in ("rx", "np", "sensitivity", "proximity", "dock", "docking", "wet", "manuscript"):
        cand = root / name
        if cand.exists() and cand.is_dir():
            key = "dock" if name == "docking" else name
            dirs[key] = cand
    # 根目录本身就是某个模块输出
    man = _read_json(root / "run_manifest.json")
    counts = man.get("counts") or {}
    if dirs["rx"] is None and dirs["np"] is None and man:
        if "n_formulas" in counts:
            dirs["rx"] = root
        elif "n_shared" in counts or "n_compounds" in counts:
            dirs["np"] = root
    if dirs["wet"] is None and (root / "audit_log.jsonl").exists() and (root / "derived").exists():
        dirs["wet"] = root
    if dirs["manuscript"] is None and (root / "论文素材包.md").exists():
        dirs["manuscript"] = root
    if dirs["sensitivity"] is None and dirs["np"] is not None and (dirs["np"].parent / "sensitivity").exists():
        dirs["sensitivity"] = dirs["np"].parent / "sensitivity"
    return dirs


def run_checklist(dirs: Dict[str, Optional[Path]]) -> List[Dict]:
    """返回检查项列表：{stage, item, status, note, evidence}。"""
    rows: List[Dict] = []

    def add(stage: str, item: str, status: str, note: str = "", evidence: Optional[Path | str] = None) -> None:
        rows.append({"stage": stage, "item": item, "status": status, "note": note,
                     "evidence": str(evidence) if evidence else ""})

    # ---------------- 1. 处方数据与清洗 ----------------
    rx = dirs.get("rx")
    stage = "1. 处方数据与清洗"
    if rx is None:
        add(stage, "处方分析（本研究是否包含）", NA, "输出目录未发现 rx 模块；若研究仅做网络药理学可忽略")
    else:
        summary_p = rx / "normalization" / "normalization_summary.json"
        norm = _read_json(summary_p) if summary_p.exists() else {}
        rman = _read_json(rx / "run_manifest.json")
        rc = rman.get("counts") or {}
        if (rx / "tables" / "herb_frequency.csv").exists() and rc.get("n_formulas") is not None:
            add(stage, "处方分析已运行且记录规模（方剂/药物/规则）", OK,
                f"方剂 {rc.get('n_formulas')} 首 / 药物 {rc.get('n_herbs')} 味 / 规则 {rc.get('n_rules')} 条",
                rx / "tables" / "herb_frequency.csv")
        else:
            add(stage, "处方分析已运行且记录规模（方剂/药物/规则）", MISS, "未找到 rx/tables/herb_frequency.csv 或 run_manifest.json",
                rx)

        if (rx / "normalization" / "normalized_records.csv").exists():
            add(stage, "术语规范化逐条留痕（原词→正名→炮制→剂量状态）", OK,
                f"原始记录 {norm.get('n_records', '?')} 条，匹配率 {float(norm.get('match_rate', 0)):.1%}，"
                f"待复核 {norm.get('n_needs_review', '?')} 条，未收录 {norm.get('n_unmatched', '?')} 条",
                rx / "normalization" / "normalized_records.csv")
            if norm.get("n_needs_review", 0):
                add(stage, "待复核/歧义/未收录药名已人工确认", MANUAL,
                    f"有 {norm.get('n_needs_review')} 条待复核（见 normalized_records.csv 中 needs_review=True 行），"
                    "请逐条确认或用 --overrides 固定，论文中注明人工复核流程",
                    rx / "normalization" / "normalized_records.csv")
            else:
                add(stage, "待复核/歧义/未收录药名已人工确认", OK, "无待复核条目", rx / "normalization" / "normalized_records.csv")
            # 剂量口径
            rec = _read_csv_head(rx / "normalization" / "normalized_records.csv", nrows=0)
            dose_note = "未指定 --liang-grams（如方中含两/钱/分会保留原文未换算，Methods 需写明）"
            try:
                import pandas as pd

                rdf = pd.read_csv(rx / "normalization" / "normalized_records.csv", usecols=lambda c: c in ("dose_status",))
                sts = set(rdf["dose_status"].dropna().astype(str)) if "dose_status" in rdf.columns else set()
                if "unconverted_nonstandard" in sts or "assumed_g" in sts or "range_not_converted" in sts:
                    add(stage, "剂量换算口径已声明（不静默换算）", MANUAL, dose_note + "；存在非计量/区间/无单位剂量，Methods 需逐类说明处理方式",
                        rx / "normalization" / "normalization_summary.json")
                else:
                    add(stage, "剂量换算口径已声明（不静默换算）", OK,
                        f"两/钱/分折算系数 liang_grams={rman.get('params', {}).get('liang_grams')}；换算记录见 dose_note 列",
                        rx / "normalization" / "normalized_records.csv")
            except Exception:
                add(stage, "剂量换算口径已声明（不静默换算）", MANUAL, dose_note, rx / "normalization")
            # 禁忌审计
            contra_p = rx / "normalization" / "contraindication_audit.csv"
            if contra_p.exists():
                n_hit = norm.get("n_contraindication_hits", 0)
                n_blk = norm.get("n_blocked_formulas", 0)
                add(stage, "十八反/十九畏/马兜铃酸整方拦截审计", OK,
                    f"命中 {n_hit} 条、整方拦截 {n_blk} 首（不进入后续统计）", contra_p)
            else:
                add(stage, "十八反/十九畏/马兜铃酸整方拦截审计", MISS, "未找到 contraindication_audit.csv", rx / "normalization")
            if (rx / "normalization" / "normalization_report.md").exists():
                add(stage, "处方规范化报告（摘要/阻断/待复核/方法与局限）", OK, "normalization_report.md 已生成",
                    rx / "normalization" / "normalization_report.md")
        else:
            add(stage, "术语规范化逐条留痕（原词→正名→炮制→剂量状态）", MISS,
                "未启用 --normalize-terms：药名/炮制/剂量清洗过程不可追溯；建议 rx run --input ... --normalize-terms --liang-grams <N>"),
            add(stage, "十八反/十九畏/马兜铃酸整方拦截审计", MISS, "未做规范化与配伍禁忌筛查；真实处方研究建议补做",
                rx / "normalization")
            add(stage, "待复核/歧义/未收录药名已人工确认", MANUAL,
                "若已按自定规则清洗，请在 Methods 中写清规则与人工复核过程（并保留清洗前后对照表）")

        # 处方挖掘参数
        params = rman.get("params") or {}
        if (rx / "tables" / "rules.csv").exists() and all(k in params for k in ("min_support", "min_confidence", "min_lift")):
            add(stage, "关联规则阈值与算法已记录（支持度/置信度/提升度）", OK,
                f"support≥{params.get('min_support')}、confidence≥{params.get('min_confidence')}、lift>{params.get('min_lift')}；"
                "论文需写明阈值依据（文献/预实验/敏感性对比）", rx / "tables" / "rules.csv")
        elif rx is not None:
            add(stage, "关联规则阈值与算法已记录（支持度/置信度/提升度）", MISS, "未找到 rules.csv 或阈值参数", rx)
        if (rx / "tables" / "formula_clusters.csv").exists():
            add(stage, "类方/方剂相似度聚类", OK, "formula_clusters.csv 已生成", rx / "tables" / "formula_clusters.csv")
        if (rx / "tables" / "herb_attributes.csv").exists():
            add(stage, "性味归经统计（属性标准来源需在 Methods 声明）", MANUAL,
                "已生成 herb_attributes.csv；Methods 需写明所依据的药典/教材版本（《中国药典》2020 版、《中药学》版次）",
                rx / "tables" / "herb_attributes.csv")
        else:
            add(stage, "性味归经统计（属性标准来源需在 Methods 声明）", MANUAL,
                "未见 herb_attributes.csv：检查药名是否匹配内置属性表（--herb-properties 可自定义）")
        mie_p = rx / "tables" / "herb_mie.csv"
        if mie_p.exists():
            add(stage, "改进互信息（MIE）药对关联度 + 核心药组 + 候选新方", OK,
                f"MIE 参数 相关度={params.get('corr_degree')}、惩罚度={params.get('penalty_degree')}；"
                f"核心药组 {rc.get('n_core_groups', '?')} 个、候选新方 {rc.get('n_new_formulas', '?')} 首",
                mie_p)
            if _has_text(rx / "methods_zh.md", ["假说", "不能直接作为临床处方", "需经临床"]):
                add(stage, "候选新方/核心药组已标注为数据挖掘假说（非临床推荐）", OK, "methods_zh.md 已写明需验证",
                    rx / "methods_zh.md")
            else:
                add(stage, "候选新方/核心药组已标注为数据挖掘假说（非临床推荐）", MANUAL,
                    "请在 Methods/Discussion 写明：仅为数据挖掘假说，需临床、药理或实验验证，不能直接作为临床处方")
        else:
            add(stage, "改进互信息（MIE）药对关联度 + 核心药组 + 候选新方", MISS,
                "未找到 herb_mie.csv（可能用了 --no-mie 或旧版）；若论文需 MIE/核心药组，请重跑并去掉 --no-mie")

    # ---------------- 2. 网络药理学 ----------------
    np = dirs.get("np")
    stage = "2. 网络药理学"
    np_man: Dict = {}
    if np is None:
        add(stage, "网络药理学（本研究是否包含）", NA, "输出目录未发现 np 模块；若研究仅做处方挖掘可忽略")
    else:
        np_man = _read_json(np / "run_manifest.json")
        nparams = np_man.get("params") or {}
        ncounts = np_man.get("counts") or {}
        if np_man and all(k in nparams for k in ("ob", "dl", "ppi_score", "fdr")):
            add(stage, "运行参数快照完整（OB/DL/PPI 置信度/FDR）", OK,
                f"OB≥{nparams.get('ob')}、DL≥{nparams.get('dl')}、PPI≥{nparams.get('ppi_score')}、FDR<{nparams.get('fdr')}",
                np / "run_manifest.json")
        else:
            add(stage, "运行参数快照完整（OB/DL/PPI 置信度/FDR）", MISS, "run_manifest.json 缺失或参数不完整", np)
        srcs = np_man.get("data_sources") or []
        ok = bool(srcs) and all(s.get("url") and s.get("retrieved_at") for s in srcs)
        add(stage, "数据来源可追溯（库名 + URL + 检索日期）", OK if ok else MISS,
            f"{len(srcs)} 条数据源记录（含 URL 与抓取时间）" if srcs else "未记录数据源",
            np / "run_manifest.json")
        ev_sum = np_man.get("evidence_summary") or []
        ev_csv = np / "tables" / "evidence_summary.csv"
        ev_doc = np / "证据分级与分层溯源.md"
        if (ev_sum or ev_csv.exists()) and ev_doc.exists():
            br = "；".join(f"{x.get('evidence_level')} {x.get('n_pairs')} 条" for x in ev_sum) if ev_sum else "见 evidence_summary.csv"
            add(stage, "证据分级与分层溯源（来源性质分级 + 数据包/参数/命令）", OK, br + "；论文中请按等级如实表述", ev_doc)
        else:
            add(stage, "证据分级与分层溯源（来源性质分级 + 数据包/参数/命令）", MISS,
                "未找到 evidence_summary.csv 或 证据分级与分层溯源.md（v0.16+ np run 自动生成）", np)
        # 富集背景集 + 多重校正
        kegg = _read_csv_head(np / "tables" / "kegg.csv", nrows=1)
        if kegg is not None and "background_size" in kegg.columns:
            adj_cols = [c for c in kegg.columns if c.lower() in ("qvalue", "p_adj", "p_adjust", "fdr", "adj_p", "q_value")]
            add(stage, "富集背景集显式 + 多重校正列", OK if adj_cols else MANUAL,
                f"background_size 列已导出；校正列：{('、'.join(adj_cols) if adj_cols else '未识别（请确认表内含 FDR/q 值）')}",
                np / "tables" / "kegg.csv")
        else:
            add(stage, "富集背景集显式 + 多重校正列", MISS, "未找到 tables/kegg.csv 或缺少 background_size 列",
                np / "tables" / "kegg.csv")
        hubs = _read_csv_head(np / "tables" / "hub_genes.csv", nrows=1)
        if hubs is not None and "method" in hubs.columns:
            n_ind = len([c for c in hubs.columns if c in (
                "degree", "betweenness", "bottleneck", "closeness", "clustering", "eccentricity",
                "radiality", "stress", "mcc", "mnc", "dmnc", "epc")])
            add(stage, "核心靶点拓扑指标与选择依据（cytoHubba 12 项 + 方法）", OK if n_ind >= 12 else MANUAL,
                f"{n_ind} 项拓扑指标，method 列存在", np / "tables" / "hub_genes.csv")
        else:
            add(stage, "核心靶点拓扑指标与选择依据（cytoHubba 12 项 + 方法）", MISS,
                "未找到 hub_genes.csv 或缺少 method/拓扑指标列", np / "tables" / "hub_genes.csv")
        ctp_n, ctp_e = np / "tables" / "ctp_nodes.csv", np / "tables" / "ctp_edges.csv"
        add(stage, "成分-靶点-通路网络可回溯（节点表 + 边表）", OK if ctp_n.exists() and ctp_e.exists() else MISS,
            f"ctp_nodes.csv / ctp_edges.csv（{ncounts.get('n_ctp_nodes', '?')} 节点 / {ncounts.get('n_ctp_edges', '?')} 边）",
            ctp_e)
        cyto = np / "cytoscape"
        add(stage, "Cytoscape 交换文件（便于复核/出图）", OK if cyto.exists() and any(cyto.iterdir()) else MISS,
            "cytoscape/ 已导出" if cyto.exists() and any(cyto.iterdir()) else "未导出；可在 np run 后由 cytoscape 目录生成",
            cyto)
        _zh_p = np / "methods_zh.md"
        if _zh_p.exists() and "未施加 DL 筛选" in _zh_p.read_text("utf-8", errors="ignore"):
            add(stage, "DL 筛选表述与数据源一致", OK,
                "数据源不提供类药性 DL 字段，Methods 已如实写明「未施加 DL 筛选」；请在讨论/局限性中说明该数据源无 DL 的局限",
                _zh_p)
        comp_p = np / "合规自检.md"
        add(stage, "SCM 0061—2021 合规自检表", OK if comp_p.exists() else MISS,
            "合规自检.md 已生成" if comp_p.exists() else "未生成；np run 会自动生成", comp_p)

    # ---------------- 3. 敏感性 / 邻近度 / 对接 ----------------
    stage = "3. 敏感性、邻近度与对接（预测层）"
    sen = dirs.get("sensitivity")
    if sen is not None and ((sen / "sensitivity.md").exists() or (sen / "tables" / "sensitivity.csv").exists()):
        add(stage, "参数敏感性分析（SCM 0061—2021 B3.4.2）", OK, "不同 OB/DL/PPI 阈值下的核心结论稳定性表已生成",
            sen / "sensitivity.md")
    elif np is not None:
        add(stage, "参数敏感性分析（SCM 0061—2021 B3.4.2）", MISS,
            "未做敏感性分析；建议 lingshu np sensitivity 或 study 默认开启敏感性步骤")
    prox = dirs.get("proximity")
    if prox is not None and (prox / "proximity.csv").exists():
        add(stage, "网络邻近度（含置换检验）", OK, "proximity.csv / network_proximity.md 已生成", prox / "network_proximity.md")
    else:
        add(stage, "网络邻近度（含置换检验）", NA, "可选模块未运行")
    dock = dirs.get("dock")
    if dock is not None and (dock / "docking_setup.csv").exists():
        add(stage, "分子对接输入/结果（明确为计算预测，不等同实验验证）", MANUAL,
            "docking_setup.csv 已生成；论文中须写明「对接为结合可能性预测，需实验验证」",
            dock / "docking_setup.csv")
    else:
        add(stage, "分子对接输入/结果（明确为计算预测，不等同实验验证）", NA, "可选模块未运行")

    # ---------------- 4. 湿实验验证 ----------------
    wet = dirs.get("wet")
    stage = "4. 湿实验方法学验证"
    if wet is None:
        add(stage, "湿实验验证（是否在论文中声称实验验证）", MANUAL,
            "输出目录未发现 wet 项目；若论文包含实验验证，需导入原始数据并做方法学统计；若纯计算研究，请在局限中写明未经湿实验验证")
    else:
        log_p = wet / "audit_log.jsonl"
        raw_dir = wet / "raw"
        n_raw = len(list(raw_dir.glob("*"))) if raw_dir.exists() else 0
        add(stage, "原始数据只读留痕（SHA-256 副本 + 追加式审计日志）",
            OK if log_p.exists() and n_raw else MISS,
            f"{n_raw} 个原始文件副本；audit_log.jsonl {'存在' if log_p.exists() else '缺失'}", raw_dir)
        rep = wet / "derived" / "validation_report.md"
        add(stage, "方法学验证报告（线性/LOD/LOQ、精密度、回收率）", OK if rep.exists() else MISS,
            "derived/validation_report.md 已生成" if rep.exists() else "未找到 validation_report.md", rep)
        out_csv = wet / "derived" / "outliers.csv"
        if out_csv.exists():
            try:
                import pandas as pd

                odf = pd.read_csv(out_csv)
            except Exception:
                odf = None
            rev = {}
            rp = wet / "derived" / "outlier_reviews.jsonl"
            if rp.exists():
                for ln in rp.read_text("utf-8").splitlines():
                    try:
                        e = json.loads(ln)
                        rev[e.get("outlier_id")] = e
                    except Exception:
                        pass
            if odf is not None and len(odf):
                un = [str(x) for x in odf["outlier_id"].astype(str) if x not in rev]
                if un:
                    add(stage, "异常值候选已逐条人工审核（keep/exclude + 理由）", MANUAL,
                        f"共 {len(odf)} 个候选异常值，未审核 {len(un)} 个：{', '.join(un[:8])}；"
                        "请 lingshu wet review 逐条确认", out_csv)
                else:
                    n_ex = sum(1 for e in rev.values() if e.get("decision") == "exclude")
                    add(stage, "异常值候选已逐条人工审核（keep/exclude + 理由）", OK,
                        f"{len(odf)} 个候选均已审核（exclude {n_ex} 个），审核记录在 outlier_reviews.jsonl", out_csv)
            else:
                add(stage, "异常值候选已逐条人工审核（keep/exclude + 理由）", OK, "Grubbs 未发现候选异常值", out_csv)
        else:
            add(stage, "异常值候选已逐条人工审核（keep/exclude + 理由）", NA, "尚未做含 Grubbs 的验证（validate 后生成 outliers.csv）")

    # ---------------- 5. 论文素材与可复现 ----------------
    stage = "5. 论文素材与可复现"
    ms = dirs.get("manuscript")
    if ms is not None and (ms / "论文素材包.md").exists():
        add(stage, "论文素材包（草稿 md/docx + BibTeX + 图表副本 + manifest）", OK,
            f"图表 {len(list((ms / 'figures').glob('*')))} 个图文件、{len(list((ms / 'tables').glob('*')))} 个表文件",
            ms / "论文素材包.md")
    elif dirs.get("study") is not None and (
            (dirs["study"] / "study_manifest.json").exists() or (dirs.get("rx") and dirs.get("np"))):
        add(stage, "论文素材包（草稿 md/docx + BibTeX + 图表副本 + manifest）", MISS,
            "未生成；可运行 lingshu manuscript 或 study（默认生成）")
    else:
        add(stage, "论文素材包（草稿 md/docx + BibTeX + 图表副本 + manifest）", NA,
            "独立模块输出（非 study 全流程）；如需论文素材包可运行 lingshu manuscript")

    study = dirs.get("study")
    if study is not None and (study / "study_manifest.json").exists():
        sm = _read_json(study / "study_manifest.json")
        add(stage, "全流程清单（参数、步骤、输出、工具版本）", OK,
            f"{sm.get('tool', '')}；步骤 {len(sm.get('steps') or [])} 个", study / "study_manifest.json")
    elif dirs.get("rx") is not None or dirs.get("np") is not None:
        m = _read_json((dirs.get("np") or dirs.get("rx")) / "run_manifest.json")
        add(stage, "运行清单（参数、输出哈希、命令、工具版本）",
            OK if m and m.get("params") and m.get("command") else MISS,
            f"tool={m.get('tool', '?')}；output_sha256 {len(m.get('output_sha256') or {})} 个文件",
            (dirs.get("np") or dirs.get("rx")) / "run_manifest.json")
    add(stage, "局限段（数据库覆盖偏倚、阈值主观、预测未验证、回顾性偏倚）", MANUAL,
        "工具不能替你写 Discussion 局限：请对照 docs/科研写作与文献对照.md §5 逐条撰写")
    add(stage, "结论措辞核对：预测/关联未写成疗效证明，无临床处方建议", MANUAL,
        "投稿前请通读摘要与结论，确保「预测/关联/假说」没有被偷换成「证明/疗效/可用」")
    return rows


def summarize(rows: List[Dict]) -> Dict[str, int]:
    return {k: sum(1 for r in rows if r["status"] == k) for k in (OK, MISS, MANUAL, NA)}


def write_checklist(dirs: Dict[str, Optional[Path]], out: Optional[str | Path] = None) -> Path:
    rows = run_checklist(dirs)
    cnt = summarize(rows)
    if out is None:
        root = dirs.get("study") or dirs.get("rx") or dirs.get("np") or dirs.get("wet") or Path(".")
        out = Path(root) / "科研流程与报告自检.md"
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    L = [
        "# 科研流程与报告规范自检",
        "",
        f"生成时间：{datetime.now().astimezone().isoformat(timespec='seconds')}　·　灵素 v{VERSION}",
        "",
        f"**结果：有证据 {cnt[OK]} 项 · 需人工确认 {cnt[MANUAL]} 项 · 缺证据 {cnt[MISS]} 项 · 不适用 {cnt[NA]} 项**",
        "",
        "> 本表只核对「输出目录里有没有留下证据 / 哪些必须作者判断」，不评价研究本身，也不替代导师与审稿人。"
        "文献依据：SCM 0061—2021《网络药理学评价方法指南》、ICH Q2(R2)、处方数据挖掘与 PCCMM 文献综述，"
        "详见 docs/科研写作与文献对照.md。",
        "",
    ]
    stages: List[str] = []
    for r in rows:
        if r["stage"] not in stages:
            stages.append(r["stage"])
    for st in stages:
        sub = [r for r in rows if r["stage"] == st]
        L += [f"## {st}", "", "| 状态 | 检查项 | 说明 / 证据位置 |", "|---|---|---|"]
        for r in sub:
            note = (r["note"] or "").replace("|", "/")
            L.append(f"| {_MARK[r['status']]} {r['status']} | {r['item']} | {note} |")
        L.append("")
    todo = [r for r in rows if r["status"] in (MISS, MANUAL)]
    if todo:
        L += ["## 接下来要补或要确认的", ""]
        for r in todo:
            L.append(f"- {_MARK[r['status']]} **{r['stage']} · {r['item']}**：{r['note']}")
        L.append("")
    L += [
        "## 参考来源",
        "",
        "- 世界中医药学会联合会.《网络药理学评价方法指南》SCM 0061—2021. https://www.wfcms.org/userfiles/file/20200928-1.pdf",
        "- ICH Q2(R2) Guideline validation of analytical procedures. EMA, 2023.",
        "- 本仓库 `docs/科研写作与文献对照.md`（论文骨架、审稿质疑、报告规范自检清单与文献来源）",
    ]
    out.write_text("\n".join(L) + "\n", "utf-8")
    return out