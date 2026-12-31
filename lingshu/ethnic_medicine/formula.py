"""体系内方剂分析（formula_in_system）。

原则：
  - 默认只做体系内组成结构分析，**绝不输出中医的君臣佐使**（E8）；
  - 只有调用方显式传入 tcm_comparison=True 才调用 tcm_clinic 的方证术语匹配做对比，
    并在结果里明确标注「跨体系对比，非体系内分析」；
  - 体系内治则术语来源缺失 → 阻断 TREATMENT_PRINCIPLE_SOURCE_REQUIRED；
  - 本工具**没有**民族医药物功用受控词库，不做体系内自动打分（宁可不做，不做假匹配）。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .contract import downstream_gate

FORBIDDEN_FIELDS_HINT = ("君臣佐使", "君药", "臣药", "佐药", "使药")


def _base(rec: Dict[str, Any], herbs: List[Dict[str, str]]) -> Dict[str, Any]:
    return {
        "record_id": rec.get("record_id", ""),
        "system": rec.get("system", ""),
        "formula_name_native": rec.get("formula_name_native", ""),
        "formula_name_translit": rec.get("formula_name_translit", ""),
        "analysis_scope": "in_system",
        "source_unverified": rec.get("source_unverified") == "1",
        "n_herbs": len(herbs),
        "herbs": [{"ethnic_name": h.get("native_name", ""), "translit": h.get("translit", ""),
                   "tcm_name": h.get("tcm_name", ""), "botanical_name": h.get("botanical_name", ""),
                   "mapping_status": h.get("mapping_status", ""), "mapping_basis": h.get("mapping_basis", "")}
                  for h in herbs],
        "limitations": ["体系内关系不代表临床疗效证明",
                        "体系内组成分析不做中医式方剂配伍角色判定（如需跨体系对比须显式 --tcm-comparison）",
                        "无民族医药物功用受控词库，不做体系内自动打分，避免假匹配"],
        "requires_human_review": True,
    }


def formula_in_system(rec: Dict[str, Any], herbs: List[Dict[str, str]], compiled_mappings: List[Dict[str, Any]],
                      tcm_comparison: bool = False, tcm_syndrome: Optional[str] = None,
                      syn_lib: Optional[Dict[str, Any]] = None, herb_lib: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    out = _base(rec, herbs)
    tp = rec.get("treatment_principle_native", "")
    tp_src = rec.get("treatment_principle_source", "")
    out["treatment_principle_native"] = tp
    out["treatment_principle_source"] = tp_src
    if tp and not tp_src:
        out.update({"blocked": True, "error_code": "TREATMENT_PRINCIPLE_SOURCE_REQUIRED",
                    "message": "提供了体系内治则术语但缺少 treatment_principle_source，阻断（TREATMENT_PRINCIPLE_SOURCE_REQUIRED）"})
        return out
    if tp and tp_src:
        out["in_system_syndrome_check"] = {"status": "principle_anchored",
                                           "note": "治则术语及来源已锚定；因无该体系治则-药味功用受控词库，不做自动匹配打分"}
    else:
        out["in_system_syndrome_check"] = {"status": "not_provided",
                                           "note": "未提供体系内治则术语及来源，仅输出组成结构；不做方证匹配"}

    if not tcm_comparison:
        out["tcm_comparison"] = None
        return out

    # ---- 显式跨体系对比（非体系内分析） ----
    out["analysis_scope"] = "cross_system_comparison"
    out["scope_label"] = "跨体系对比，非体系内分析"
    sysname = rec.get("system", "")
    syn_native = rec.get("syndrome_name_native", "")
    syn_candidates = [m for m in compiled_mappings
                      if m.get("source_system") == sysname and m.get("target_system") == "tcm"
                      and (not syn_native or m.get("source_term") == syn_native or not syn_native)]
    usable_syn = [m for m in syn_candidates if m.get("usable_for_downstream")]
    if not usable_syn:
        gate = downstream_gate(syn_candidates) if syn_candidates else {"ok": True}
        if syn_candidates and not gate["ok"]:
            out["tcm_comparison"] = {"blocked": True, "error_code": "LOW_CONFIDENCE_MAPPING_FORBIDDEN",
                                     "message": "证候仅有低置信度/analogous/unmapped 映射，不得进入下游对比（LOW_CONFIDENCE_MAPPING_FORBIDDEN）",
                                     "scope_label": "跨体系对比，非体系内分析"}
        else:
            out["tcm_comparison"] = {"blocked": True, "error_code": "TCM_COMPARISON_MAPPING_REQUIRED",
                                     "message": "没有可用的（高/中置信度、带依据）民族医→中医证候映射，无法做跨体系对比",
                                     "scope_label": "跨体系对比，非体系内分析"}
        return out

    tgt_syn = tcm_syndrome or usable_syn[0]["target_term"]
    if syn_lib is None or herb_lib is None:
        from ..tcm_clinic.libraries import load_herb_library, load_syndrome_library
        syn_lib = syn_lib or load_syndrome_library()
        herb_lib = herb_lib or load_herb_library()

    tcm_names = [h.get("tcm_name", "") for h in herbs
                 if h.get("tcm_name") and h.get("mapping_status") == "mapped" and h.get("mapping_basis")]
    partial = [h.get("native_name", "") for h in herbs if h.get("mapping_status") == "partial"]
    unmapped = [h.get("native_name", "") for h in herbs if h.get("mapping_status") == "unmapped" or not h.get("tcm_name")]
    if not tcm_names:
        out["tcm_comparison"] = {"blocked": True, "error_code": "TCM_COMPARISON_HERBS_REQUIRED",
                                 "message": "没有 mapping_status=mapped 且带依据的药味 tcm_name，无法做跨体系对比",
                                 "scope_label": "跨体系对比，非体系内分析"}
        return out

    from ..tcm_clinic.analyses import formula_syndrome_match
    from ..tcm_clinic.contract import CaseRecord
    crec = CaseRecord(case_id=rec.get("record_id", "ethnic"), raw={
        "formula_name": "|".join(tcm_names), "formula_herbs": "|".join(tcm_names),
        "syndrome_standard": tgt_syn, "pathogenesis_completeness": "complete"})
    res = formula_syndrome_match(crec, syn_lib, herb_lib)
    out["tcm_comparison"] = {
        "scope_label": "跨体系对比，非体系内分析",
        "mapping_used": {"source_term": usable_syn[0]["source_term"], "target_term": tgt_syn,
                         "mapping_type": usable_syn[0]["mapping_type"], "confidence": usable_syn[0]["confidence"],
                         "mapping_basis": usable_syn[0]["mapping_basis"]},
        "tcm_herbs_used": tcm_names, "herbs_partial_excluded": partial, "herbs_unmapped_excluded": unmapped,
        "clinic_formula_syndrome_match": res,
        "limitations": ["跨体系对比，非体系内分析", "术语匹配不等于疗效判定",
                        "partial/unmapped 药味不参与对比，未映射项不合并"],
    }
    return out
