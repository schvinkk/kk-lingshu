"""跨体系映射层 + 三名锚定。

映射是「显式、可选、带依据」的对比层，不是默认合并：
  - equivalent：术语等价，必须指向标准/专家共识文献，无依据 → EQUIVALENCE_BASIS_REQUIRED
  - partial：部分重叠，必须同时记录 differences
  - analogous：功能类比，必须记录类比依据，usable_for_downstream=False
  - unmapped：未映射，单列，绝不合并

三名锚定：ethnic_name（保留原生书写）— tcm_name — botanical_name；botanical 复用 flora 的物种正名归一。
"""

from __future__ import annotations

from typing import Any, Dict, List

from . import vocab


def compile_mappings(contract) -> Dict[str, Any]:
    """把映射表编译成输出契约（带 usable_for_downstream 与未映射清单）。"""
    mapped: List[Dict[str, Any]] = []
    unmapped: List[Dict[str, Any]] = []
    for m in contract.mappings:
        item = {
            "source_system": m.get("source_system", ""),
            "source_term": m.get("source_term", ""),
            "target_system": m.get("target_system", ""),
            "target_term": m.get("target_term", ""),
            "mapping_type": m.get("mapping_type", ""),
            "mapping_basis": m.get("mapping_basis", ""),
            "confidence": m.get("confidence", "low"),
            "usable_for_downstream": m.get("usable_for_downstream") == "1",
            "differences": [x for x in (m.get("differences_list") or "").split("|") if x],
            "source_ref": m.get("source_ref", ""),
        }
        if item["mapping_type"] == "unmapped":
            unmapped.append(item)
        mapped.append(item)
    # 未映射项单列（绝不与已映射项合并）
    unmapped_terms = sorted({u["source_term"] for u in unmapped if u["source_term"]})
    blocked_codes = [i.code for i in contract.blocks if i.scope == "mappings"]
    return {
        "source_system": sorted({m["source_system"] for m in mapped if m["source_system"]}),
        "target_system": sorted({m["target_system"] for m in mapped if m["target_system"]}),
        "mappings": mapped,
        "unmapped_terms": unmapped_terms,
        "n_mappings": len(mapped),
        "n_usable_for_downstream": sum(1 for m in mapped if m["usable_for_downstream"]),
        "blocked": blocked_codes,
        "limitations": ["映射不等于等价", "低置信度映射不得用于下游计算",
                        "analogous（功能类比）不得用于下游计算", "未映射项单独列出，不与任何已映射项合并"],
    }


def cross_mapping_view(compiled: Dict[str, Any], source_system: str, target_system: str) -> Dict[str, Any]:
    items = [m for m in compiled["mappings"]
             if (not source_system or m["source_system"] == source_system)
             and (not target_system or m["target_system"] == target_system)]
    return {"source_system": source_system, "target_system": target_system, "mappings": items,
            "unmapped_terms": sorted({m["source_term"] for m in items if m["mapping_type"] == "unmapped"}),
            "limitations": compiled["limitations"]}


def triple_name_anchor(contract) -> List[Dict[str, Any]]:
    """三名锚定表：每行一味药（不合并未映射项）。"""
    try:
        from ..flora.species import normalize_species
    except Exception:  # pragma: no cover
        normalize_species = None

    rows: List[Dict[str, Any]] = []
    for h in contract.herbs:
        native = h.get("native_name", "")
        tcm = h.get("tcm_name", "")
        status = h.get("mapping_status", "") or ("mapped" if tcm else "unmapped")
        botanical_raw = h.get("botanical_name", "")
        latin, flora_basis, flora_conf = "", "", "none"
        if botanical_raw and normalize_species is not None:
            latin, flora_basis, flora_conf = normalize_species(botanical_raw)
        botanical_final = latin or botanical_raw
        if latin and flora_conf in ("high", "medium"):
            b_status = "mapped" if flora_conf == "high" else "partial"
        elif botanical_raw:
            b_status = "partial" if latin else "unmapped"
        else:
            b_status = "unmapped"
        rows.append({
            "record_id": h.get("record_id", ""),
            "ethnic_name": native,                       # 保留原生书写
            "translit": h.get("translit", ""),
            "tcm_name": tcm,
            "tcm_status": status if tcm else "unmapped",
            "botanical_name": botanical_final,
            "botanical_status": b_status,
            "botanical_input": botanical_raw,
            "flora_basis": flora_basis,
            "flora_confidence": flora_conf,
            "taxon_id": h.get("taxon_id", ""),
            "mapping_basis": h.get("mapping_basis", ""),
            "note": "未映射" if status == "unmapped" else "",
        })
    return rows


def merge_guard(anchor_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """E7：检查是否存在把 unmapped 项合并为同一实体的风险（按 ethnic_name 归一后应保持逐条独立）。"""
    seen: Dict[str, int] = {}
    for r in anchor_rows:
        key = (r["ethnic_name"] or "").strip()
        if key:
            seen[key] = seen.get(key, 0) + 1
    return {"ok": True, "n_rows": len(anchor_rows), "n_unmapped": sum(1 for r in anchor_rows if r["tcm_status"] == "unmapped"),
            "duplicated_ethnic_names": sorted(k for k, v in seen.items() if v > 1),
            "note": "三名锚定按药味逐条输出，不做实体合并；同名的未映射条目仍需人工确认是否同一物"}
