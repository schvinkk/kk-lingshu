"""结果指纹：把一次运行压成一页纸，交给导师、审稿人或合作者复核。

只读 ``run_manifest.json`` 与目录中的文件哈希，不重新计算、不修改任何结果。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List


def build_fingerprint(results_dir: str | Path, out: str | Path | None = None) -> dict:
    d = Path(results_dir)
    mp = d / "run_manifest.json"
    if not mp.exists():
        raise SystemExit(f"没有找到 run_manifest.json：{mp}（需为 lingshu np run 的输出目录）")
    man = json.loads(mp.read_text("utf-8"))
    out_path = Path(out) if out else d / "结果指纹.md"

    counts = man.get("counts") or {}
    params = man.get("params") or {}
    sources = man.get("data_sources") or []
    hashes = man.get("output_sha256") or {}
    if isinstance(hashes, list):
        hashes = {str(i): h for i, h in enumerate(hashes)}

    L: List[str] = []
    L.append("# 结果指纹（可交付复核的一页纸）\n")
    L.append(f"- 工具：{man.get('tool', 'lingshu')} {man.get('version', '')}")
    L.append(f"- 生成时间：{man.get('generated_at', '')}")
    L.append(f"- 结果目录：`{d}`")
    if man.get("command"):
        L.append(f"- 复现命令：`{man.get('command')}`")
    L.append("")

    L.append("## 一、关键数字（论文中引用的每一个数都应在这张表里）\n")
    L.append("| 指标 | 数值 |")
    L.append("| --- | --- |")
    for k in sorted(counts):
        v = counts[k]
        if isinstance(v, (int, float)):
            L.append(f"| {k} | {v:g} |")
    L.append("")

    if params:
        L.append("## 二、参数\n")
        L.append("| 参数 | 取值 |")
        L.append("| --- | --- |")
        for k in sorted(params):
            L.append(f"| {k} | {params[k]} |")
        L.append("")

    if sources:
        L.append("## 三、数据来源（可逐条复核）\n")
        L.append("| 来源 | 地址 | 抓取时间 | 备注 |")
        L.append("| --- | --- | --- | --- |")
        for s in sources:
            L.append(f"| {s.get('source', '')} | {s.get('url', '')} | {s.get('retrieved_at', '')} | "
                     f"{'缓存' if s.get('from_cache') else '实时抓取'} |")
        L.append("")

    if hashes:
        L.append(f"## 四、文件哈希（共 {len(hashes)} 个文件）\n")
        L.append("任取一个文件重算 sha256 与此表比对，即可确认结果未被改动。\n")
        L.append("| 文件 | sha256（前 16 位） |")
        L.append("| --- | --- |")
        for name, h in list(sorted(hashes.items()))[:200]:
            L.append(f"| {name} | {str(h)[:16]} |")
        L.append("")

    L.append("## 五、如何验证这份结果\n")
    L.append("1. 数字核对：`lingshu np audit --results <本目录> --paper <你的论文>`，"
             "工具会把论文里的每个数字/基因/通路逐条对回上面这张表；")
    L.append("2. 结论稳健性：`lingshu np sensitivity` 换阈值重跑，看核心通路是否仍居前列；")
    L.append("3. 全流程复现：用上面的命令在干净环境重跑一遍，比对哈希清单。")
    L.append("")
    L.append("> 本页由灵素自动生成，只陈述「这次运行留下了什么」，不评价研究价值。")

    out_path.write_text("\n".join(L), encoding="utf-8")
    return {"out": str(out_path), "n_counts": len(counts), "n_sources": len(sources), "n_files": len(hashes)}
