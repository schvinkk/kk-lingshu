"""体系内子图谱（subgraph）：默认只返回指定体系；跨体系必须显式 cross_system=True。"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

from . import vocab


def _sid(record_id: str, kind: str, name: str) -> str:
    return f"{record_id}:{kind}:{name}"


def build_subgraph(contract, system: str, query: Optional[str] = None,
                   cross_system: bool = False) -> Dict[str, Any]:
    sysname = (system or "").lower()
    if sysname not in vocab.SYSTEMS:
        raise ValueError(f"不支持的体系：{system}（可选：{'/'.join(vocab.SYSTEMS)}）")
    recs = [r for r in contract.records if (cross_system or r.get("system") == sysname)]
    # 被阻断的记录（有 block 且 ref 指向该记录）不进入子图
    blocked_ids = {i.ref for i in contract.blocks if i.scope == "records" and i.ref}
    recs = [r for r in recs if r.get("record_id") not in blocked_ids]
    herbs_by_rec: Dict[str, List[Dict[str, str]]] = {}
    for h in contract.herbs:
        herbs_by_rec.setdefault(h.get("record_id", ""), []).append(h)

    nodes: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []
    seen_nodes = set()

    def add_node(nid, kind, name, rec_sys, extra=None):
        if nid in seen_nodes:
            return
        seen_nodes.add(nid)
        n = {"id": nid, "type": kind, "name": name, "system": rec_sys}
        if extra:
            n.update(extra)
        nodes.append(n)

    for r in recs:
        rid, rsys = r["record_id"], r.get("system", sysname)
        src_ref = r.get("source_text", "")
        unverified = r.get("source_unverified") == "1" or not src_ref
        dis_name = r.get("disease_name_translit") or r.get("disease_name_native", "")
        dis_id = _sid(rid, "disease", dis_name) if dis_name else ""
        if dis_id:
            add_node(dis_id, "disease", dis_name, rsys,
                     {"native_name": r.get("disease_name_native", ""), "term_source": r.get("disease_term_source", "")})
        syn_name = r.get("syndrome_name_native") or r.get("syndrome_name_translit", "")
        syn_id = _sid(rid, "syndrome", syn_name) if syn_name else ""
        if syn_id:
            add_node(syn_id, "syndrome", syn_name, rsys,
                     {"translit": r.get("syndrome_name_translit", ""), "term_source": r.get("syndrome_term_source", "")})
        f_name = r.get("formula_name_native") or r.get("formula_name_translit", "")
        f_id = _sid(rid, "formula", f_name) if f_name else ""
        if f_id:
            add_node(f_id, "formula", f_name, rsys, {"translit": r.get("formula_name_translit", "")})
        src_id = _sid(rid, "text", src_ref[:40]) if src_ref else ""
        if src_id:
            add_node(src_id, "text", src_ref[:60], rsys)

        def add_edge(src, tgt, rel, ev="literature"):
            if not src or not tgt:
                return
            edges.append({"source": src, "target": tgt, "relation": rel, "evidence_type": ev,
                          "source_ref": src_ref, "source_unverified": bool(unverified),
                          "usable_for_downstream": not unverified})

        if f_id and dis_id:
            add_edge(f_id, dis_id, "治疗")
        if f_id and syn_id:
            add_edge(f_id, syn_id, "主治")
        if f_id and src_id:
            add_edge(f_id, src_id, "记载于")
        for h in herbs_by_rec.get(rid, []):
            hn = h.get("native_name", "")
            if not hn:
                continue
            hid = _sid(rid, "herb", hn)
            add_node(hid, "herb", hn, rsys,
                     {"translit": h.get("translit", ""), "tcm_name": h.get("tcm_name", ""),
                      "botanical_name": h.get("botanical_name", ""),
                      "mapping_status": h.get("mapping_status", "")})
            if f_id:
                add_edge(f_id, hid, "组成")

    if query:
        q = str(query).strip().lower()
        hit_ids = {n["id"] for n in nodes if q in str(n.get("name", "")).lower()
                   or q in str(n.get("native_name", "")).lower() or q in str(n.get("translit", "")).lower()
                   or q in str(n.get("tcm_name", "")).lower()}
        keep_edges = [e for e in edges if e["source"] in hit_ids or e["target"] in hit_ids]
        neighbor = {e["source"] for e in keep_edges} | {e["target"] for e in keep_edges}
        nodes = [n for n in nodes if n["id"] in neighbor]
        edges = keep_edges

    h = hashlib.sha256(repr((sorted(n["id"] for n in nodes), sorted((e["source"], e["target"], e["relation"]) for e in edges))).encode()).hexdigest()[:12]
    versions = sorted({r.get("term_standard_version", "") for r in recs if r.get("term_standard_version")})
    lims = ["体系内关系不代表临床疗效证明"]
    if any(e["source_unverified"] for e in edges):
        lims.append("部分边缺少典籍/章节定位（source_unverified），不得用于下游映射")
    if cross_system:
        lims.append("本次为显式跨体系查询（--cross-system）：节点保留各自 system 标签，不代表体系间等价")
    if not cross_system:
        other = sorted({r.get("system") for r in contract.records if r.get("system") and r.get("system") != sysname})
        if other:
            lims.append(f"默认只返回 {sysname} 体系；数据中含其他体系（{'、'.join(other)}）需显式 --cross-system 才返回")
    return {"system": sysname, "query": query or "", "nodes": nodes, "edges": edges,
            "subgraph_version": h, "term_standard_version": versions,
            "n_nodes": len(nodes), "n_edges": len(edges), "limitations": lims}
