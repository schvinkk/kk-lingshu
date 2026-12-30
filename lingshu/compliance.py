"""合规自检：对照《网络药理学评价方法指南》（SCM 0061—2021）逐项检查本次运行留下了什么证据。

只做"有/没有 + 在哪"，不替审稿人下结论。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Tuple


def _has_sources(man: dict) -> Tuple[bool, str]:
    srcs = man.get("data_sources") or []
    ok = bool(srcs) and all(s.get("url") and s.get("retrieved_at") for s in srcs)
    return ok, f"{len(srcs)} 条数据源记录（含 URL、抓取时间）" if srcs else "未记录数据源"


def run_checks(out_dir: str | Path) -> List[Dict]:
    out = Path(out_dir)
    man_path = out / "run_manifest.json"
    man = json.loads(man_path.read_text("utf-8")) if man_path.exists() else {}

    checks: List[Tuple[str, str, bool, str]] = []  # 类别, 要求, 是否满足, 说明

    # —— 数据收集 ——
    ok, note = _has_sources(man)
    checks.append(("数据收集", "数据来源可追溯（URL + 检索日期）", ok, note))

    params = man.get("params") or {}
    need = ["ob", "dl", "ppi_score", "fdr"]
    ok = all(k in params for k in need)
    checks.append(("数据收集", "筛选阈值/参数完整记录", ok, "params: " + ", ".join(sorted(params.keys()))[:120]))

    counts = man.get("counts") or {}
    ok = bool(counts) and any(k.startswith("n_") for k in counts)
    checks.append(("数据收集", "数据规模描述（成分/靶点/交集等计数）", ok, f"{len(counts)} 个计数项"))

    review_csv = out / "tables" / "compound_review.csv"
    flagged = int(counts.get("n_review_flagged") or 0)
    checks.append(("数据收集", "成分可信度复核（初级代谢物/溶剂/跨药材错配标记）", review_csv.exists(),
                   f"复核清单 {flagged} 条（tables/compound_review.csv）" if review_csv.exists()
                   else "未生成；v0.19.7+ 的 np run 会自动生成"))

    # —— 网络分析 ——
    kegg = out / "tables" / "kegg.csv"
    ok = False
    note = "未找到 tables/kegg.csv"
    if kegg.exists():
        try:
            import pandas as pd

            df = pd.read_csv(kegg, nrows=1)
            ok = "background_size" in df.columns
            note = "background_size 列已导出" if ok else "缺少 background_size 列"
        except Exception as exc:
            note = f"读取失败：{exc}"
    checks.append(("网络分析", "富集分析背景集显式、可重算", ok, note))

    hubs = out / "tables" / "hub_genes.csv"
    ok = hubs.exists()
    note = "tables/hub_genes.csv"
    if ok:
        try:
            import pandas as pd

            cols = list(pd.read_csv(hubs, nrows=1).columns)
            ok = "method" in cols and len([c for c in cols if c in (
                "degree", "betweenness", "bottleneck", "closeness", "clustering",
                "eccentricity", "radiality", "stress", "mcc", "mnc", "dmnc", "epc")]) >= 12
            note = f"{len(cols)} 列（含 12 项拓扑指标与 method 标记）" if ok else "枢纽表列不完整"
        except Exception as exc:
            note = f"读取失败：{exc}"
    checks.append(("网络分析", "拓扑指标与选择依据（方法标记）", ok, note))

    ok = (out / "cytoscape").exists() and any((out / "cytoscape").iterdir())
    checks.append(("网络分析", "可移交/复核的网络文件（Cytoscape 三件套）", ok, "cytoscape/ 已导出" if ok else "未导出"))

    # —— 可复现性 ——
    ok = "output_sha256" in man and bool(man.get("output_sha256"))
    checks.append(("可复现", "输出文件哈希清单", ok, f"{len(man.get('output_sha256') or {})} 个文件"))
    ok = bool(man.get("command"))
    checks.append(("可复现", "运行命令记录", ok, str(man.get("command", ""))[:120]))

    # —— 敏感性分析 ——
    sens = out / "sensitivity.md"
    if not sens.exists():
        sens = out.parent / "sensitivity" / "sensitivity.md"
    checks.append(("稳健性", "参数敏感性分析（SCM 0061—2021 B3.4.2）", sens.exists(),
                   f"见 {sens}" if sens.exists() else "未做；可运行 lingshu np sensitivity 生成"))
    rc = out / "review_compare.md"
    checks.append(("稳健性", "双口径对照（全量 vs 剔除复核成分）", rc.exists(),
                   "见 review_compare.md（review_strict/ 为严格口径全套结果）" if rc.exists()
                   else "未做；运行时加 --compare-review 即可自动生成（np sensitivity 也已含该场景）"))

    # —— 验证 ——
    dock = out / "docking" / "docking_setup.csv"
    checks.append(("结果验证", "计算机辅助验证（分子对接输入）", dock.exists(),
                   "见 docking/docking_setup.csv" if dock.exists() else "未做；可运行 lingshu np dock 生成"))
    checks.append(("结果验证", "实验验证（审稿硬要求，工具不能替代）", False,
                   "需细胞/动物/临床实验；本项永远显示为待人工补充"))

    return [
        {"category": c, "requirement": r, "satisfied": s, "note": n}
        for c, r, s, n in checks
    ]


def write_compliance(out_dir: str | Path) -> Path:
    out = Path(out_dir)
    checks = run_checks(out)
    n_ok = sum(1 for c in checks if c["satisfied"])
    lines = [
        "# 合规自检（对照 SCM 0061—2021《网络药理学评价方法指南》）",
        "",
        f"本次运行：{n_ok}/{len(checks)} 项有工具生成的证据。",
        "",
        "| 环节 | 要求 | 状态 | 说明 |",
        "| --- | --- | --- | --- |",
    ]
    for c in checks:
        mark = "✅" if c["satisfied"] else "—"
        lines.append(f"| {c['category']} | {c['requirement']} | {mark} | {c['note'].replace('|', '/')} |")
    lines += [
        "",
        "> 说明：本表只核对「本次运行落盘了哪些证据」，不评价研究本身。"
        "标 — 的项目不是错误，而是需要你补充（例如做敏感性分析、补实验验证）。",
        "> 指南出处：世界中医药学会联合会.《网络药理学评价方法指南》SCM 0061—2021. 2021.",
    ]
    p = out / "合规自检.md"
    p.write_text("\n".join(lines) + "\n", "utf-8")
    return p