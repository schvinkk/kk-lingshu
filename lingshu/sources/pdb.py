"""PDB / UniProt：为目标基因找可用的实验结构，并定位配体结合口袋。

全部使用公开、免密钥接口：
* UniProt REST  — 基因名 → 人源 reviewed 蛋白 accession
* RCSB Search API — accession → PDB 条目列表
* RCSB Data API — 分辨率、非聚合物配体
* RCSB 文件下载 — PDB 坐标

只做"取数与几何"，对接本身交给 AutoDock Vina（本机命令）。
"""

from __future__ import annotations

import json
from typing import Dict, Iterable, List, Optional, Tuple

from ..cache import fetch, fetch_json

UNIPROT_SEARCH = "https://rest.uniprot.org/uniprotkb/search"
RCSB_SEARCH = "https://search.rcsb.org/rcsbsearch/v2/query"
RCSB_ENTRY = "https://data.rcsb.org/rest/v1/core/entry/"
RCSB_PDB = "https://files.rcsb.org/download/{pdb_id}.pdb"

# 结晶缓冲液/溶剂等常见小分子，不算"配体"
COMMON_ADDITIVES = {
    "HOH", "DOD", "SO4", "PO4", "GOL", "EDO", "PEG", "MPD", "ACT", "FMT", "CL", "NA",
    "K", "MG", "CA", "ZN", "MN", "FE", "CU", "NI", "CD", "BR", "IOD", "NO3", "TRS",
    "DMS", "MES", "EPE", "HEP", "BME", "CIT", "NH4", "UNX", "UNL", "ACE", "SIN",
    "EOH", "PEG", "PGE", "1PE", "2PE", "MPO", "TAR", "SUC", "FLC", "OXY", "CAC",
}

# 修饰残基 / 非标准氨基酸（是 HETATM 但属于蛋白链的一部分）
MODIFIED_RESIDUES = {
    "TPO", "SEP", "PTR", "MSE", "CSO", "CSD", "CME", "KCX", "LLP", "MLY", "M3L",
    "ALY", "HYP", "PCA", "FME", "SEC", "PYL", "TYS", "PHD", "SVY", "OCS", "CAS",
    "SMC", "DAL", "DLE", "DVA", "DTH", "DTR", "DTY", "DPR", "DGL", "DGN", "DSN",
}


def uniprot_lookup(gene: str, organism_id: int = 9606) -> Optional[Dict]:
    """基因名 → 人源 reviewed UniProt 条目（accession、蛋白名）。"""
    gene = str(gene).strip().upper()
    q = f"(gene_exact:{gene}) AND (organism_id:{organism_id}) AND (reviewed:true)"
    try:
        data = fetch_json(
            UNIPROT_SEARCH,
            source="UniProt",
            params={"query": q, "format": "json", "size": 1,
                    "fields": "accession,id,protein_name,gene_names,organism_name"},
            note=f"gene={gene}",
        )
    except Exception:
        return None
    res = data.get("results") or []
    if not res:
        return None
    r = res[0]
    acc = r.get("primaryAccession")
    name = ""
    try:
        name = (
            r["proteinDescription"]["recommendedName"]["fullName"]["value"]
        )
    except Exception:
        pass
    return {"gene": gene, "accession": acc, "protein_name": name}


def search_pdbs(accession: str, rows: int = 40) -> List[str]:
    """按 UniProt accession 搜 RCSB 实验结构条目。"""
    body = {
        "query": {
            "type": "terminal",
            "service": "text",
            "parameters": {
                "attribute": "rcsb_polymer_entity_container_identifiers.reference_sequence_identifiers.database_accession",
                "operator": "exact_match",
                "value": accession,
            },
        },
        "return_type": "entry",
        "request_options": {"paginate": {"start": 0, "rows": rows}},
    }
    try:
        txt = fetch(
            RCSB_SEARCH,
            source="RCSB PDB",
            method="POST",
            json_body=body,
            note=f"search PDB for {accession}",
        )
    except Exception:
        return []
    if not txt or txt.strip().lower() == "no results":
        return []
    try:
        data = json.loads(txt)
    except Exception:
        return []
    return [str(x["identifier"]) for x in data.get("result_set", []) if x.get("identifier")]


def entry_meta(pdb_id: str) -> Dict:
    """条目的分辨率与非聚合物配体（可能为空）。"""
    try:
        d = fetch_json(RCSB_ENTRY + pdb_id.upper(), source="RCSB PDB", note=f"entry {pdb_id}")
    except Exception:
        return {}
    info = d.get("rcsb_entry_info") or {}
    res = info.get("resolution_combined") or info.get("resolution") or []
    resolution = float(res[0]) if isinstance(res, (list, tuple)) and res else (
        float(res) if isinstance(res, (int, float)) else None
    )
    ligands = info.get("nonpolymer_bound_components") or []
    return {"pdb_id": pdb_id.upper(), "resolution": resolution, "ligands": [str(x) for x in ligands]}


def download_pdb(pdb_id: str) -> str:
    return fetch(RCSB_PDB.format(pdb_id=pdb_id.upper()), source="RCSB PDB", note=f"PDB file {pdb_id}")


def parse_het_ligands(pdb_text: str) -> Dict[str, List[Tuple[float, float, float]]]:
    """从 PDB 文本解析 HETATM 坐标： {配体代码: [(x,y,z), ...]}（不含水）。"""
    out: Dict[str, List[Tuple[float, float, float]]] = {}
    for line in pdb_text.splitlines():
        if not line.startswith("HETATM"):
            continue
        try:
            res = line[17:20].strip()
            x = float(line[30:38])
            y = float(line[38:46])
            z = float(line[46:54])
        except Exception:
            continue
        if not res or res in ("HOH", "DOD"):
            continue
        out.setdefault(res, []).append((x, y, z))
    return out


def pick_ligand(ligands: Dict[str, List[Tuple[float, float, float]]]) -> Optional[str]:
    """选一个像"药物样配体"的小分子：非缓冲液、非修饰残基、原子数 ≥ 8、最多者优先。"""
    cands = [
        (len(xyz), code)
        for code, xyz in ligands.items()
        if code not in COMMON_ADDITIVES and code not in MODIFIED_RESIDUES and len(xyz) >= 8
    ]
    if not cands:
        return None
    cands.sort(reverse=True)
    return cands[0][1]


def largest_molecule(coords: List[Tuple[float, float, float]], cutoff: float = 3.2) -> List[Tuple[float, float, float]]:
    """同一个配体代码可能在晶体里出现多份拷贝（甚至跨对称单元）→ 取原子最多的那一份。"""
    pts = list(coords)
    n = len(pts)
    if n <= 1:
        return pts
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[ri] = rj

    c2 = cutoff * cutoff
    for i in range(n):
        xi, yi, zi = pts[i]
        for j in range(i + 1, n):
            xj, yj, zj = pts[j]
            if (xi - xj) ** 2 + (yi - yj) ** 2 + (zi - zj) ** 2 <= c2:
                union(i, j)
    groups: Dict[int, List[Tuple[float, float, float]]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(pts[i])
    return max(groups.values(), key=len)


def binding_box(
    coords: Iterable[Tuple[float, float, float]], pad: float = 6.0, min_size: float = 18.0
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
    """配体坐标 → Vina 搜索盒（中心 + 三边尺寸）。"""
    pts = list(coords)
    if not pts:
        raise ValueError("no coordinates")
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    zs = [p[2] for p in pts]
    center = (round((min(xs) + max(xs)) / 2, 3), round((min(ys) + max(ys)) / 2, 3),
              round((min(zs) + max(zs)) / 2, 3))
    size = tuple(round(max(max(p) - min(p) + 2 * pad, min_size), 1) for p in (xs, ys, zs))
    return center, size  # type: ignore[return-value]


def uniprot_pdbs(accession: str) -> List[Dict]:
    """从 UniProt 条目的 PDB 交叉引用拿到结构列表（不用 RCSB search API，稳定得多）。

    返回 [{pdb_id, resolution, method}]，按分辨率升序（未知放最后）。
    """
    url = f"https://rest.uniprot.org/uniprotkb/{accession}.json"
    try:
        txt = fetch(url, source="UniProt", note=f"entry {accession} (PDB cross-refs)")
    except Exception:
        return []
    try:
        d = json.loads(txt)
    except Exception:
        return []
    out: List[Dict] = []
    for x in d.get("uniProtKBCrossReferences", []) or []:
        if x.get("database") != "PDB":
            continue
        props = {pp.get("key"): pp.get("value") for pp in x.get("properties", []) or []}
        res_raw = str(props.get("Resolution", "")).replace("A", "").strip()
        try:
            res = float(res_raw)
        except Exception:
            res = None
        out.append({"pdb_id": str(x.get("id", "")).upper(), "resolution": res,
                    "method": props.get("Method", "")})
    out.sort(key=lambda m: (m["resolution"] is None, m["resolution"] or 99.0))
    return out


def best_structure(accession: str, max_resolution: float = 3.0, check: int = 12) -> Optional[Dict]:
    """在 accession 的结构里挑一个"分辨率好、带小分子配体"的条目。

    优先 X 射线晶体、分辨率 ≤ max_resolution、PDB 文件里确实能解析出非溶剂小分子。
    返回 {pdb_id, resolution, ligand, center, size, pdb_text}；找不到返回 None。
    """
    cands = [c for c in uniprot_pdbs(accession)
             if c["pdb_id"] and (c["resolution"] is None or c["resolution"] <= max_resolution)]
    if not cands:
        return None
    # X-ray 优先（同分辨率下），再按分辨率
    cands.sort(key=lambda m: (m["method"].upper() != "X-RAY", m["resolution"] is None, m["resolution"] or 99.0))
    for m in cands[:check]:
        try:
            txt = download_pdb(m["pdb_id"])
        except Exception:
            continue
        ligs = parse_het_ligands(txt)
        code = pick_ligand(ligs)
        if not code:
            continue
        single = largest_molecule(ligs[code])
        center, size = binding_box(single)
        return {
            "pdb_id": m["pdb_id"], "resolution": m["resolution"], "ligand": code,
            "center": center, "size": size, "pdb_text": txt,
        }
    return None
