"""ethnic_medicine 流水线：门禁 → 体系内子图谱 → 三名锚定 → 跨体系映射 → 体系内方剂分析。"""

from __future__ import annotations

import datetime as _dt
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import contract as C
from . import formula as F
from . import mapping as M
from . import subgraph as S
from . import vocab


def run_ethnic(data_path: str | Path, system: str, query: Optional[str] = None,
               cross_system: bool = False, tcm_comparison: bool = False,
               tcm_syndrome: Optional[str] = None) -> Dict[str, Any]:
    raw = C.read_ethnic(data_path)
    c = C.validate(raw)
    sysname = (system or "").lower()
    if sysname not in vocab.SYSTEMS:
        raise ValueError(f"不支持的体系：{system}（可选：{'/'.join(vocab.SYSTEMS)}）")

    compiled = M.compile_mappings(c)
    anchor = M.triple_name_anchor(c)
    anchor_check = M.merge_guard(anchor)
    sg = S.build_subgraph(c, sysname, query=query, cross_system=cross_system)

    herbs_by_rec: Dict[str, List[Dict[str, str]]] = {}
    for h in c.herbs:
        herbs_by_rec.setdefault(h.get("record_id", ""), []).append(h)

    formula_analyses: List[Dict[str, Any]] = []
    for r in c.records:
        if r.get("system") != sysname and not cross_system:
            continue
        if r.get("formula_name_native") or r.get("formula_name_translit"):
            formula_analyses.append(
                F.formula_in_system(r, herbs_by_rec.get(r["record_id"], []), compiled["mappings"],
                                    tcm_comparison=tcm_comparison, tcm_syndrome=tcm_syndrome))

    from ..config import VERSION
    return {
        "meta": {"version": VERSION, "module": "ethnic_medicine",
                 "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
                 "source": str(data_path), "system": sysname, "system_cn": vocab.system_cn(sysname),
                 "query": query or "", "cross_system": bool(cross_system), "tcm_comparison": bool(tcm_comparison)},
        "declaration": "本模块为民族医药数据的事实登记、结构化与受控对比工具；所有输出需领域专家复核，不构成诊疗建议。",
        "contract": {"ok": c.ok, "n_records": len(c.records), "n_herbs": len(c.herbs), "n_mappings": len(c.mappings),
                     "n_blocks": len(c.blocks), "n_warnings": len(c.warnings),
                     "blocks": [i.as_dict() for i in c.blocks], "warnings": [i.as_dict() for i in c.warnings],
                     "term_standard_versions": sorted({r.get("term_standard_version", "") for r in c.records if r.get("term_standard_version")})},
        "subgraph": sg,
        "anchor": {"rows": anchor, "check": anchor_check},
        "cross_mapping": compiled,
        "formula_analyses": formula_analyses,
        "limitations": ["体系内关系不代表临床疗效证明", "映射不等于等价", "低置信度/analogous 映射不得用于下游计算",
                        "所有受控词表均为教学整理【待核实】，正式发表前须替换为经核实的标准版本并回填版本号"],
    }
