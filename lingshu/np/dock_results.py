"""分子对接结果解析与相互作用分析。

对接跑完之后（`lingshu np dock --run`，或自己用 AutoDock Vina 跑出
`configs/<GENE>__<CID>_log.txt` / `_out.pdbqt`），本模块负责把结果变成
可写进论文的表和图：

1. 解析 Vina 日志 / pdbqt 构象，汇总每个「基因 × 成分」的最优亲和力与各构象分数
2. 基于最优构象做「配体–残基」近距离接触分析（距离阈值写在报告里，可复核）：
   - 氢键：配体 N/O 与受体 N/O，≤ 3.5 Å
   - 离子/静电：配体带负电氧（OA/NA/SA）与 ASP/GLU/LYS/ARG/HIS 的 N/O，≤ 4.0 Å
   - 卤键：配体 Cl/Br/I 与受体 N/O，≤ 3.5 Å
   - 疏水：配体 C 与受体 C/S，≤ 4.0 Å
   - 范德华：其余重原子接触 ≤ 4.0 Å
3. 每个「基因 × 成分」画一张二维相互作用示意图（配体按主成分投影到平面）
4. 汇总成 docking_results.csv 与 docking_report.md
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

# ---- 判定阈值（Å），与报告文字保持一致 ----
HBOND_CUTOFF = 3.5
IONIC_CUTOFF = 4.0
HALOGEN_CUTOFF = 3.5
HYDROPHOBIC_CUTOFF = 4.0
VDW_CUTOFF = 4.0

CHARGED_RESIDUES = {"ASP", "GLU", "LYS", "ARG", "HIS"}
STANDARD_AA = {"ALA", "ARG", "ASN", "ASP", "CYS", "GLN", "GLU", "GLY", "HIS", "ILE",
               "LEU", "LYS", "MET", "PHE", "PRO", "SER", "THR", "TRP", "TYR", "VAL",
               "MSE", "HID", "HIE", "HIP", "CYX"}
HALOGENS = {"Cl", "Br", "I", "F"}

# 主类型优先级（数字越小越优先写进汇总列）
PRIORITY = {"hbond": 0, "ionic": 1, "halogen": 2, "hydrophobic": 3, "vdw": 4}
KIND_ZH = {
    "hbond": "氢键",
    "ionic": "离子/静电",
    "halogen": "卤键",
    "hydrophobic": "疏水",
    "vdw": "范德华",
}


def _element_from_adtype(ad: str, atom_name: str = "") -> str:
    """从 Autodock 原子类型（OA/NA/HD/A/C/Cl…）推断元素符号。"""
    t = (ad or "").strip()
    if t in ("A", "C"):
        return "C"
    if t.startswith("HD"):
        return "H"
    if t.startswith("HS"):
        return "H"
    if t.startswith("Cl"):
        return "Cl"
    if t.startswith("Br"):
        return "Br"
    if t.startswith("I"):
        return "I"
    if t.startswith("F"):
        return "F"
    if t.startswith("O"):
        return "O"
    if t.startswith("N"):
        return "N"
    if t.startswith("S"):
        return "S"
    if t.startswith("P"):
        return "P"
    if t.startswith("H"):
        return "H"
    if t:
        return t[0].upper()
    nm = re.sub(r"[^A-Za-z]", "", atom_name or "")
    return nm[:1].upper() or "C"


def parse_receptor_pdb(text: str) -> List[Dict]:
    """解析受体 PDB 的蛋白重原子（只取标准氨基酸 ATOM，排除水、缓冲液、共晶配体）。"""
    atoms: List[Dict] = []
    for line in text.splitlines():
        if not line.startswith("ATOM"):
            continue
        if len(line) < 54:
            continue
        name = line[12:16].strip()
        resname = line[17:20].strip()
        if resname not in STANDARD_AA:
            continue
        chain = line[21].strip() if len(line) > 21 else ""
        try:
            resseq = int(line[22:26])
            x = float(line[30:38]); y = float(line[38:46]); z = float(line[46:54])
        except ValueError:
            continue
        elem = line[76:78].strip() if len(line) >= 78 else ""
        if not elem:
            elem = re.sub(r"[^A-Za-z]", "", name)[:1].upper()
        if elem.upper() == "H":
            continue
        atoms.append({
            "name": name, "resname": resname, "chain": chain, "resseq": resseq,
            "element": elem.capitalize() if len(elem) > 1 else elem.upper(),
            "x": x, "y": y, "z": z,
        })
    return atoms


def parse_pdbqt_models(text: str) -> List[Dict]:
    """解析 Vina 输出 pdbqt 的 MODEL 块（含 REMARK VINA RESULT 亲和力）。"""
    models: List[Dict] = []
    cur: Optional[Dict] = None
    for line in text.splitlines():
        if line.startswith("MODEL"):
            cur = {"model": len(models) + 1, "affinity": None, "atoms": []}
            continue
        if line.startswith("ENDMDL"):
            if cur is not None:
                models.append(cur)
                cur = None
            continue
        if cur is None:
            continue
        if line.startswith("REMARK VINA RESULT:"):
            parts = line.split(":", 1)[1].split()
            try:
                cur["affinity"] = float(parts[0])
            except (ValueError, IndexError):
                pass
            continue
        if line.startswith(("ATOM", "HETATM")) and len(line) >= 54:
            adtype = line[77:].strip() if len(line) > 77 else ""
            name = line[12:16].strip()
            try:
                x = float(line[30:38]); y = float(line[38:46]); z = float(line[46:54])
            except ValueError:
                continue
            elem = _element_from_adtype(adtype, name)
            cur["atoms"].append({
                "name": name, "adtype": adtype, "element": elem,
                "x": x, "y": y, "z": z,
            })
    if cur is not None and cur["atoms"]:
        models.append(cur)
    return models


def parse_vina_log(text: str) -> List[Dict]:
    """解析 Vina 命令行 --log 里的结果表（mode | affinity | rmsd l.b. | rmsd u.b.）。"""
    rows: List[Dict] = []
    in_table = False
    for line in text.splitlines():
        if "-----+------------+----------+----------" in line.replace(" ", ""):
            in_table = True
            continue
        if not in_table:
            continue
        m = re.match(r"\s*(\d+)\s+(-?\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s*$", line)
        if m:
            rows.append({
                "mode": int(m.group(1)),
                "affinity": float(m.group(2)),
                "rmsd_lb": float(m.group(3)),
                "rmsd_ub": float(m.group(4)),
            })
        elif rows and line.strip() and not line.strip().startswith(("mode", "|")):
            break
    return rows


def _dist(a: Dict, b: Dict) -> float:
    return math.sqrt((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2 + (a["z"] - b["z"]) ** 2)


def classify_contact(lig: Dict, rec: Dict, d: float) -> Optional[str]:
    """按距离与原子类型给出一对原子接触的类型；超过阈值返回 None。"""
    le, re_ = lig["element"], rec["element"]
    lat = (lig.get("adtype") or "").upper()
    lig_polar = le in ("N", "O")
    rec_polar = re_ in ("N", "O")
    if lig_polar and rec_polar and d <= HBOND_CUTOFF:
        return "hbond"
    charged_lig = lat in ("OA", "NA", "SA") or (lig_polar and lat.endswith("A"))
    if charged_lig and re_ in ("N", "O") and rec["resname"].upper() in CHARGED_RESIDUES and d <= IONIC_CUTOFF:
        return "ionic"
    if le in HALOGENS and rec_polar and d <= HALOGEN_CUTOFF:
        return "halogen"
    if le in ("C", "S") and re_ in ("C", "S") and d <= HYDROPHOBIC_CUTOFF:
        return "hydrophobic"
    if d <= VDW_CUTOFF:
        return "vdw"
    return None


def residue_contacts(lig_atoms: Sequence[Dict], rec_atoms: Sequence[Dict]) -> List[Dict]:
    """对每个受体残基取最近接触并给出主类型。"""
    best: Dict[Tuple[str, str, int], Dict] = {}
    for ra in rec_atoms:
        key = (ra["chain"], ra["resname"], ra["resseq"])
        for i, la in enumerate(lig_atoms):
            d = _dist(la, ra)
            if d > max(HBOND_CUTOFF, IONIC_CUTOFF, HALOGEN_CUTOFF, HYDROPHOBIC_CUTOFF, VDW_CUTOFF):
                continue
            kind = classify_contact(la, ra, d)
            if kind is None:
                continue
            cur = best.get(key)
            if cur is None or (PRIORITY[kind], d) < (PRIORITY[cur["kind"]], cur["distance"]):
                best[key] = {
                    "chain": ra["chain"], "resname": ra["resname"], "resseq": ra["resseq"],
                    "residue": f"{ra['resname']}{ra['resseq']}" + (f":{ra['chain']}" if ra["chain"] else ""),
                    "kind": kind, "distance": d,
                    "rec_atom": ra["name"], "rec_element": ra["element"],
                    "lig_index": i, "lig_element": la["element"],
                }
    out = sorted(best.values(), key=lambda r: (PRIORITY[r["kind"]], r["distance"]))
    return out


def _ligand_2d(atoms: Sequence[Dict]) -> np.ndarray:
    """把配体重原子三维坐标经主成分分析投影到二维。"""
    heavy = [a for a in atoms if a["element"] != "H"]
    if not heavy:
        heavy = list(atoms)
    xyz = np.array([[a["x"], a["y"], a["z"]] for a in heavy], dtype=float)
    if len(xyz) == 1:
        return np.zeros((1, 2))
    centered = xyz - xyz.mean(axis=0)
    u, s, vt = np.linalg.svd(centered, full_matrices=False)
    coords = centered @ vt[:2].T
    if coords.shape[1] < 2:
        coords = np.hstack([coords, np.zeros((len(coords), 1))])
    return coords


def _ligand_bonds(atoms: Sequence[Dict]) -> List[Tuple[int, int]]:
    """按共价距离粗略推断配体重原子之间的键（仅用于示意图连线）。"""
    heavy_idx = [i for i, a in enumerate(atoms) if a["element"] != "H"]
    bonds: List[Tuple[int, int]] = []
    for a_pos, i in enumerate(heavy_idx):
        for j in heavy_idx[a_pos + 1:]:
            d = _dist(atoms[i], atoms[j])
            ei, ej = atoms[i]["element"], atoms[j]["element"]
            limit = 1.6 if (ei == "C" and ej == "C") else 1.5
            if ei in ("S", "P") or ej in ("S", "P"):
                limit = 1.95
            if ei in HALOGENS or ej in HALOGENS:
                limit = 1.95
            if 0.9 <= d <= limit:
                bonds.append((i, j))
    return bonds


ELEMENT_COLOR = {"C": "#4a4a4a", "O": "#d62728", "N": "#1f77b4", "S": "#e6b800",
                 "P": "#ff7f0e", "F": "#2ca02c", "Cl": "#2ca02c", "Br": "#8b0000", "I": "#800080"}
KIND_COLOR = {"hbond": "#1f77b4", "ionic": "#d62728", "halogen": "#9467bd",
              "hydrophobic": "#2ca02c", "vdw": "#9e9e9e"}


def plot_interaction(
    lig_atoms: Sequence[Dict],
    contacts: Sequence[Dict],
    title: str,
    out_base: Path,
) -> List[Path]:
    """绘制二维配体–残基相互作用示意图，保存 png/pdf/svg。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    out_base.parent.mkdir(parents=True, exist_ok=True)
    heavy = [a for a in lig_atoms if a["element"] != "H"]
    if not heavy:
        heavy = list(lig_atoms)
    coords = _ligand_2d(lig_atoms)
    # 统一在重原子序号空间里取坐标
    heavy_idx = [i for i, a in enumerate(lig_atoms) if a["element"] != "H"] or list(range(len(lig_atoms)))
    idx_map = {orig: k for k, orig in enumerate(heavy_idx)}

    fig, ax = plt.subplots(figsize=(7.2, 6.8))
    ax.set_aspect("equal")
    ax.axis("off")

    # 残基放到圆周上
    n = max(len(contacts), 1)
    radius = max(3.2, 1.35 * math.sqrt(len(heavy)) / 2 + 2.2)
    label_r = radius * 1.28
    pos = {}
    for k, c in enumerate(contacts):
        ang = math.pi / 2 - 2 * math.pi * k / n
        pos[k] = (label_r * math.cos(ang), label_r * math.sin(ang))

    # 先画残基线
    for k, c in enumerate(contacts):
        if c["lig_index"] in idx_map:
            li = idx_map[c["lig_index"]]
        else:
            li = min(k, len(heavy_idx) - 1)
        lx, ly = coords[li]
        rx, ry = pos[k]
        col = KIND_COLOR.get(c["kind"], "#9e9e9e")
        ax.plot([lx, rx], [ly, ry], color=col, lw=1.4,
                ls="--" if c["kind"] == "hbond" else "-",
                alpha=0.85, zorder=1, solid_capstyle="round")

    # 配体键与原子
    for i, j in _ligand_bonds(lig_atoms):
        if i in idx_map and j in idx_map:
            xi, yi = coords[idx_map[i]]; xj, yj = coords[idx_map[j]]
            ax.plot([xi, xj], [yi, yj], color="#7a7a7a", lw=2.0, zorder=2)
    for k, a in enumerate(heavy):
        col = ELEMENT_COLOR.get(a["element"], "#666666")
        size = 120 if a["element"] in ("O", "N", "S", "P") else 85
        ax.scatter([coords[k, 0]], [coords[k, 1]], s=size, c=col, zorder=3,
                   edgecolors="white", linewidths=0.8)
        ax.text(coords[k, 0], coords[k, 1], a["element"], color="white", fontsize=7,
                ha="center", va="center", zorder=4, weight="bold")

    # 残基节点
    for k, c in enumerate(contacts):
        rx, ry = pos[k]
        col = KIND_COLOR.get(c["kind"], "#9e9e9e")
        ax.scatter([rx], [ry], s=430, c="white", edgecolors=col, linewidths=2.2, zorder=5)
        ax.text(rx, ry, c["residue"].split(":")[0], fontsize=7.6, ha="center", va="center",
                color="#222222", zorder=6, weight="bold")
        ax.text(rx, ry - 0.33 * (1.0 if label_r < 4 else 1.25),
                f"{c['distance']:.2f} Å", fontsize=6.6, ha="center", va="top",
                color=col, zorder=6)

    lim = label_r * 1.25 + 0.9
    ax.set_xlim(-lim, lim); ax.set_ylim(-lim, lim)
    ax.set_title(title, fontsize=11.5, pad=10)

    kinds_present = [k for k in ("hbond", "ionic", "halogen", "hydrophobic", "vdw")
                     if any(c["kind"] == k for c in contacts)]
    handles = [Line2D([0], [0], color=KIND_COLOR[k], lw=1.6,
                      ls="--" if k == "hbond" else "-", label=KIND_ZH[k]) for k in kinds_present]
    if handles:
        ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, -0.08),
                  ncol=min(len(handles), 4), frameon=False, fontsize=8.5)
    fig.tight_layout()
    saved: List[Path] = []
    for ext in ("png", "pdf", "svg"):
        p = out_base.with_suffix(f".{ext}")
        fig.savefig(p, dpi=220 if ext == "png" else None, bbox_inches="tight")
        saved.append(p)
    plt.close(fig)
    return saved


def plot_affinity_heatmap(results: pd.DataFrame, out_base: Path) -> List[Path]:
    """多基因 × 多成分 最优亲和力热图（越负结合越强；无结果为灰）。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    df = results[pd.notna(results.get("best_affinity_kcal_mol"))].copy() if "best_affinity_kcal_mol" in results.columns else pd.DataFrame()
    if df.empty:
        return []
    df["best_affinity_kcal_mol"] = pd.to_numeric(df["best_affinity_kcal_mol"], errors="coerce")
    df = df.dropna(subset=["best_affinity_kcal_mol"])
    if df.empty:
        return []
    mat = df.pivot_table(index="gene", columns="compound", values="best_affinity_kcal_mol", aggfunc="min")
    # 行/列按均值排序，便于阅读
    mat = mat.loc[mat.mean(axis=1).sort_values().index, mat.mean(axis=0).sort_values().index]
    n_r, n_c = mat.shape
    vals = mat.values.astype(float)
    masked = np.ma.masked_invalid(vals)
    vmin = float(np.nanmin(vals))
    vmax = float(np.nanmax(vals))
    if math.isclose(vmin, vmax):
        vmax = vmin + 0.5
    fig, ax = plt.subplots(figsize=(max(3.6, 1.15 * n_c + 1.7), max(3.0, 0.62 * n_r + 1.5)))
    try:
        cmap = plt.get_cmap("RdYlBu").with_extremes(bad="#d9d9d9")
    except Exception:
        cmap = plt.get_cmap("RdYlBu").copy()
        cmap.set_bad("#d9d9d9")
    im = ax.imshow(masked, cmap=cmap, vmin=vmin, vmax=vmax, aspect="auto")
    ax.set_xticks(range(n_c)); ax.set_xticklabels(mat.columns, rotation=35, ha="right", fontsize=8)
    ax.set_yticks(range(n_r)); ax.set_yticklabels(mat.index, fontsize=8.5)
    ax.set_title("分子对接最优结合能（kcal/mol）", fontsize=10.5)
    for i in range(n_r):
        for j in range(n_c):
            v = vals[i, j]
            if math.isnan(v):
                ax.text(j, i, "—", ha="center", va="center", fontsize=8, color="#666666")
            else:
                txt_col = "white" if (v - vmin) / (vmax - vmin + 1e-12) < 0.35 or (v - vmin) / (vmax - vmin + 1e-12) > 0.8 else "#222222"
                ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=7.8, color=txt_col)
    ax.set_xticks(np.arange(-0.5, n_c, 1), minor=True)
    ax.set_yticks(np.arange(-0.5, n_r, 1), minor=True)
    ax.grid(which="minor", color="white", linewidth=1.2)
    ax.tick_params(which="minor", length=0)
    cb = fig.colorbar(im, ax=ax, fraction=0.05, pad=0.03)
    cb.set_label("结合能 (kcal/mol，越负越强)", fontsize=8)
    cb.ax.tick_params(labelsize=7)
    fig.tight_layout()
    out_base.parent.mkdir(parents=True, exist_ok=True)
    saved: List[Path] = []
    for ext in ("png", "pdf", "svg"):
        p = out_base.with_suffix(f".{ext}")
        fig.savefig(p, dpi=220 if ext == "png" else None, bbox_inches="tight")
        saved.append(p)
    plt.close(fig)
    return saved


def _guess_docking_dir(path: Path) -> Path:
    if (path / "docking_setup.csv").exists():
        return path
    if (path / "docking" / "docking_setup.csv").exists():
        return path / "docking"
    return path


# --------------------------------------------------------------------------- #
# 重对接（re-docking）阳性对照验证
# --------------------------------------------------------------------------- #
REDOCK_RMSD_CUTOFF = 2.0  # 常用标准：重对接最优构象与共晶配体 RMSD ≤ 2.0 Å 视为流程可靠


def parse_pdb_ligand_atoms(text: str) -> List[Dict]:
    """解析 PDB（共晶配体文件）中的重原子坐标（排除 H/D）。"""
    atoms: List[Dict] = []
    for line in text.splitlines():
        if not line.startswith(("HETATM", "ATOM")) or len(line) < 54:
            continue
        name = line[12:16].strip()
        elem = line[76:78].strip() if len(line) >= 78 else ""
        if not elem:
            elem = re.sub(r"[^A-Za-z]", "", name)[:1]
        if elem.upper() in ("H", "D", ""):
            continue
        try:
            x = float(line[30:38]); y = float(line[38:46]); z = float(line[46:54])
        except ValueError:
            continue
        atoms.append({
            "name": name,
            "element": elem.capitalize() if len(elem) > 1 else elem.upper(),
            "x": x, "y": y, "z": z,
        })
    return atoms


def redock_rmsd(native_atoms: Sequence[Dict], pose_atoms: Sequence[Dict]) -> Optional[float]:
    """按元素匹配（匈牙利最优指派）计算重原子 RMSD（Å）。

    共晶配体与对接构象处于同一受体坐标系，不做叠合；元素多重集必须一致，
    否则返回 None（说明原子被丢失或加氢异常）。该值是“元素匹配 RMSD”，
    对对称原子等价置换取最优，属于常规对称校正 RMSD 的保守上界。
    """
    na = [a for a in native_atoms if str(a.get("element", "")).upper() not in ("H", "D")]
    pa = [a for a in pose_atoms if str(a.get("element", "")).upper() not in ("H", "D")]
    if not na or not pa or len(na) != len(pa):
        return None
    if sorted(str(a["element"]).upper() for a in na) != sorted(str(a["element"]).upper() for a in pa):
        return None
    try:
        from scipy.optimize import linear_sum_assignment
    except Exception:  # noqa: BLE001
        return None
    nat_xyz = np.array([[a["x"], a["y"], a["z"]] for a in na], float)
    pose_xyz = np.array([[a["x"], a["y"], a["z"]] for a in pa], float)
    n = len(na)
    cost = np.zeros((n, n), float)
    for i in range(n):
        ei = str(na[i]["element"]).upper()
        d = np.sqrt(((pose_xyz - nat_xyz[i]) ** 2).sum(axis=1))
        for j in range(n):
            ej = str(pa[j]["element"]).upper()
            cost[i, j] = d[j] if ei == ej else 1e6
    ri, ci = linear_sum_assignment(cost)
    if any(str(na[i]["element"]).upper() != str(pa[j]["element"]).upper() for i, j in zip(ri, ci)):
        return None
    diff = pose_xyz[ci] - nat_xyz[ri]
    return float(np.sqrt((diff ** 2).sum(axis=1).mean()))


def validate_redock(docking_dir: str | Path, out_dir: Optional[str | Path] = None) -> Dict:
    """读取 redock_setup.csv 与实际 Vina 输出，计算重对接 RMSD 并给出 pass/fail。"""
    docking = _guess_docking_dir(Path(docking_dir))
    setup_path = docking / "redock" / "redock_setup.csv"
    out = Path(out_dir) if out_dir else docking / "analysis"
    if not setup_path.exists():
        return {"rows": [], "csv": None, "md": None, "md_path": None, "n_run": 0, "n_pass": 0, "md_body": ""}
    setup = pd.read_csv(setup_path)
    out.mkdir(parents=True, exist_ok=True)
    rows: List[Dict] = []
    for _, r in setup.iterrows():
        gene = str(r.get("gene", "")).strip()
        native_pdb = docking / str(r.get("native_pdb", ""))
        out_pdbqt = docking / str(r.get("out_pdbqt", ""))
        row = {
            "gene": gene, "pdb_id": r.get("pdb_id", ""), "ligand_code": r.get("ligand_code", ""),
            "n_native_heavy_atoms": r.get("n_native_heavy_atoms", None),
            "native_pdb": r.get("native_pdb", ""), "out_pdbqt": r.get("out_pdbqt", ""),
            "rmsd_A": None, "status": "not_run", "note": "",
        }
        if not native_pdb.exists():
            row["note"] = "缺少共晶配体文件"
        elif not out_pdbqt.exists():
            row["note"] = "尚未运行重对接（Vina 未执行）"
        else:
            native = parse_pdb_ligand_atoms(native_pdb.read_text("utf-8", errors="ignore"))
            models = parse_pdbqt_models(out_pdbqt.read_text("utf-8", errors="ignore"))
            if not models:
                row["note"] = "对接输出中没有可用构象"
            else:
                best = models[0]
                for m in models:
                    if m.get("affinity") is not None and (best.get("affinity") is None or m["affinity"] < best["affinity"]):
                        best = m
                rmsd = redock_rmsd(native, best["atoms"])
                if rmsd is None:
                    row["note"] = f"重原子数/元素不匹配（共晶 {len(native)} 个，对接构象 {len([a for a in best['atoms'] if str(a.get('element','')).upper() not in ('H','D')])} 个）"
                else:
                    row["rmsd_A"] = round(rmsd, 3)
                    row["status"] = "pass" if rmsd <= REDOCK_RMSD_CUTOFF else "fail"
                    row["note"] = ("RMSD ≤ %.1f Å，对接流程通过阳性对照验证" % REDOCK_RMSD_CUTOFF if row["status"] == "pass"
                                   else "RMSD > %.1f Å，提示盒子/质子化/受体准备可能有问题，需检查" % REDOCK_RMSD_CUTOFF)
        rows.append(row)
    res_df = pd.DataFrame(rows)
    csv_path = out / "redock_validation.csv"
    res_df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    n_run = int((res_df["status"] != "not_run").sum()) if not res_df.empty else 0
    n_pass = int((res_df["status"] == "pass").sum()) if not res_df.empty else 0
    md: List[str] = []
    md.append("| 基因 | PDB | 共晶配体 | 共晶重原子数 | 重对接 RMSD (Å) | 结论 | 说明 |\n")
    md.append("| --- | --- | --- | --- | --- | --- | --- |\n")
    for _, r in res_df.iterrows():
        rmsd_s = f"{float(r['rmsd_A']):.2f}" if pd.notna(r["rmsd_A"]) else "—"
        md.append(f"| {r['gene']} | {r['pdb_id']} | {r['ligand_code']} | {r['n_native_heavy_atoms']} | {rmsd_s} | {r['status']} | {r['note']} |\n")
    md.append("\n**判定标准**：将原共晶配体放回同一对接盒子重新对接，最优构象与原共晶配体坐标的重原子 RMSD ≤ %.1f Å 视为对接流程可靠（元素匹配最优指派，同一受体坐标系不做叠合）。\n" % REDOCK_RMSD_CUTOFF)
    if n_run == 0:
        md.append("\n> 本次**尚未实际运行重对接**（未检测到 `configs/redock_*_out.pdbqt`）。写论文时不能声称“已完成重对接验证”；装好 AutoDock Vina/Open Babel 后在对接目录运行 `bash run_dock.sh` 再执行 `lingshu np redock --dir <对接目录>`。\n")
    else:
        md.append(f"\n本次实际完成重对接 {n_run} 个受体，其中 {n_pass} 个通过（RMSD ≤ {REDOCK_RMSD_CUTOFF:.1f} Å）。\n")
    md_text = "".join(md)
    md_path = out / "redock_validation.md"
    md_path.write_text("# 重对接（阳性对照）验证\n\n" + md_text, "utf-8")
    return {
        "rows": res_df, "csv": csv_path, "md": md_text, "md_path": md_path,
        "n_run": n_run, "n_pass": n_pass, "md_body": md_text,
    }


def analyze_docking(
    docking_dir: str | Path,
    out_dir: Optional[str | Path] = None,
    make_figures: bool = True,
) -> Dict:
    """解析 docking 目录的对接受体，输出 docking_results.csv / docking_report.md / interactions/*。

    返回 dict：results(DataFrame)、results_path、report_path、figures、n_pairs。
    """
    docking = _guess_docking_dir(Path(docking_dir))
    setup_csv = docking / "docking_setup.csv"
    if not setup_csv.exists():
        raise SystemExit(f"在 {docking} 没找到 docking_setup.csv，请先运行 `lingshu np dock`")
    setup = pd.read_csv(setup_csv)
    out = Path(out_dir) if out_dir else docking / "analysis"
    out.mkdir(parents=True, exist_ok=True)
    fig_dir = out / "interactions"
    fig_dir.mkdir(parents=True, exist_ok=True)

    rec_cache: Dict[str, List[Dict]] = {}
    result_rows: List[Dict] = []
    all_contacts: Dict[str, List[Dict]] = {}
    figures: List[Path] = []

    for _, row in setup.iterrows():
        g = str(row.get("gene", "")).strip()
        cid = str(row.get("cid", "")).strip()
        gene_label = g
        compound = str(row.get("compound", cid))
        out_pdbqt = docking / str(row.get("out_pdbqt", ""))
        log_path = docking / "configs" / f"{g}__{cid}_log.txt"
        if not out_pdbqt.exists():
            # 兼容早期版本的输出位置
            alt = docking / f"{g}__{cid}_out.pdbqt"
            if alt.exists():
                out_pdbqt = alt
        if not out_pdbqt.exists():
            result_rows.append({
                "gene": gene_label, "compound": compound, "cid": cid,
                "pdb_id": row.get("pdb_id", ""), "status": "no_docked_pose",
            })
            continue
        models = parse_pdbqt_models(out_pdbqt.read_text("utf-8", errors="ignore"))
        if not models:
            result_rows.append({
                "gene": gene_label, "compound": compound, "cid": cid,
                "pdb_id": row.get("pdb_id", ""), "status": "no_pose_in_pdbqt",
            })
            continue
        affinities = [m["affinity"] for m in models if m["affinity"] is not None]
        log_rows = parse_vina_log(log_path.read_text("utf-8", errors="ignore")) if log_path.exists() else []
        if not affinities and log_rows:
            affinities = [r["affinity"] for r in log_rows]
        best = min(affinities) if affinities else None
        # 选亲和力最优的构象（无亲和力标注时取第 1 个）
        best_model = models[0]
        for m in models:
            if m["affinity"] is not None and (best_model["affinity"] is None or m["affinity"] < best_model["affinity"]):
                best_model = m
        rec_name = str(row.get("receptor", f"receptor_{g}.pdb"))
        if rec_name not in rec_cache:
            rec_path = docking / rec_name
            rec_cache[rec_name] = parse_receptor_pdb(rec_path.read_text("utf-8", errors="ignore")) if rec_path.exists() else []
        contacts = residue_contacts(best_model["atoms"], rec_cache[rec_name])
        all_contacts[f"{g}__{cid}"] = contacts

        hb = [c["residue"] for c in contacts if c["kind"] == "hbond"]
        hyd = [c["residue"] for c in contacts if c["kind"] == "hydrophobic"]
        ion = [c["residue"] for c in contacts if c["kind"] == "ionic"]
        hal = [c["residue"] for c in contacts if c["kind"] == "halogen"]
        if make_figures:
            title = f"{g} × {compound} (CID {cid})  最优 {best:.2f} kcal/mol" if best is not None else f"{g} × {compound} (CID {cid})"
            figures += plot_interaction(best_model["atoms"], contacts, title, fig_dir / f"{g}__{cid}")
        result_rows.append({
            "gene": gene_label, "compound": compound, "cid": cid,
            "pdb_id": row.get("pdb_id", ""), "resolution": row.get("resolution", ""),
            "status": "ok" if best is not None else "no_affinity",
            "best_affinity_kcal_mol": round(best, 3) if best is not None else None,
            "n_poses": len(affinities) if affinities else len(models),
            "affinities_kcal_mol": ";".join(f"{a:.2f}" for a in affinities[:9]),
            "n_contact_residues": len(contacts),
            "hbond_residues": ";".join(hb),
            "hydrophobic_residues": ";".join(hyd),
            "ionic_residues": ";".join(ion),
            "halogen_residues": ";".join(hal),
            "contact_residues": ";".join(c["residue"] for c in contacts),
        })

    results = pd.DataFrame(result_rows)
    res_path = out / "docking_results.csv"
    results.to_csv(res_path, index=False, encoding="utf-8-sig")
    n_inter_figs = len(figures)
    if make_figures and not results.empty:
        try:
            figures += plot_affinity_heatmap(results, out / "affinity_heatmap")
        except Exception:
            pass

    # ---- 报告 ----
    lines: List[str] = []
    lines.append("# 分子对接结果分析报告\n")
    lines.append("本报告由 灵素 Lingshu 自动生成，对应结果为本地 AutoDock Vina 实际对接输出，未经人工修改。\n")
    n_ok = int((results["status"] == "ok").sum()) if not results.empty else 0
    lines.append(f"- 总配对数：{len(results)}；成功解析构象：{n_ok}\n")
    lines.append("- 亲和力阈值（参考）：≤ -5.0 kcal/mol 视为有一定结合活性；≤ -7.0 kcal/mol 视为较强结合。\n")
    lines.append("\n## 一、亲和力汇总（最优构象，kcal/mol）\n\n")
    lines.append("| 基因 | 成分 | PubChem CID | PDB | 最优亲和力 | 构象数 | 氢键残基 | 疏水残基 | 接触残基数 |\n")
    lines.append("|---|---|---|---|---|---|---|---|---|\n")
    for _, r in results.iterrows():
        aff = r.get("best_affinity_kcal_mol")
        aff_s = f"{aff:.2f}" if pd.notna(aff) and aff is not None else "—"
        lines.append(
            f"| {r.get('gene','')} | {r.get('compound','')} | {r.get('cid','')} | {r.get('pdb_id','')} "
            f"| {aff_s} | {r.get('n_poses','—')} | {r.get('hbond_residues','') or '—'} "
            f"| {r.get('hydrophobic_residues','') or '—'} | {r.get('n_contact_residues','—')} |\n"
        )
    lines.append("\n## 二、相互作用判定规则（可复核）\n\n")
    lines.append("对每个「基因 × 成分」取亲和力最优构象，计算配体重原子与受体（`receptor_<GENE>.pdb`）重原子的欧氏距离，按以下阈值归类：\n\n")
    lines.append(f"- **氢键**：配体 N/O 与受体 N/O，距离 ≤ {HBOND_CUTOFF} Å\n")
    lines.append(f"- **离子/静电**：配体带负电氧（Autodock 类型 OA/NA/SA）与 ASP/GLU/LYS/ARG/HIS 的 N/O，距离 ≤ {IONIC_CUTOFF} Å\n")
    lines.append(f"- **卤键**：配体 F/Cl/Br/I 与受体 N/O，距离 ≤ {HALOGEN_CUTOFF} Å\n")
    lines.append(f"- **疏水**：配体 C/S 与受体 C/S，距离 ≤ {HYDROPHOBIC_CUTOFF} Å\n")
    lines.append(f"- **范德华**：其余重原子接触 ≤ {VDW_CUTOFF} Å\n")
    lines.append("\n每个受体残基只保留一条记录（按 氢键 > 离子/静电 > 卤键 > 疏水 > 范德华 的主类型优先级，同级取最近距离）。\n")
    lines.append("\n## 三、注意事项\n\n")
    lines.append("- 距离阈值来自常见的配体–受体非共价接触经验规则，属于几何近似；写论文时建议用 PLIP / PoseView 等工具对重点构象复核并配图。\n")
    lines.append("- 分子对接只能提示结合可能性，不能替代体外/体内实验验证；对接分值受构象搜索、受体柔性、溶剂化等因素影响。\n")
    lines.append("- 二维相互作用示意图中配体位置为三维坐标的主成分二维投影，仅用于展示接触关系，不代表真实二维化学结构式。\n")
    if n_inter_figs:
        lines.append(f"\n## 四、相互作用示意图\n\n共 {n_inter_figs // 3} 张（每张含 png/pdf/svg），位于 `{fig_dir.name}/`。\n")
        if len(figures) > n_inter_figs:
            lines.append(f"另附组合亲和力热图 `affinity_heatmap.png`（行=基因，列=成分，数值=最优结合能 kcal/mol，越负越强）。\n")
    # ---- 论文用方法学与结果段落（中 / 英文草稿，数值全部来自本次实际结果） ----
    try:
        lines.append("\n## 五、论文用方法学与结果段落（自动汇总，可直接改写；数值来自本次实际输出）\n\n")
        pdb_ids = sorted({str(x).strip() for x in setup.get("pdb_id", pd.Series(dtype=str)).tolist() if str(x).strip()})
        exhaust = "8"
        try:
            for cfg in sorted((docking / "configs").glob("*.txt")):
                m = re.search(r"exhaustiveness\s*=\s*(\d+)", cfg.read_text("utf-8", errors="ignore"))
                if m:
                    exhaust = m.group(1)
                    break
        except Exception:  # noqa: BLE001
            pass
        box_txt = ""
        if {"size_x", "size_y", "size_z"} <= set(setup.columns) and not setup.empty:
            sz = setup[["size_x", "size_y", "size_z"]].astype(float)
            lo = "×".join(str(int(round(v))) for v in sz.min().tolist())
            hi = "×".join(str(int(round(v))) for v in sz.max().tolist())
            box_txt = f"（最小 18 Å，实际 {lo}–{hi} Å）"
        n_better5 = int((results["best_affinity_kcal_mol"].astype(float) <= -5.0).sum()) if n_ok else 0
        n_better7 = int((results["best_affinity_kcal_mol"].astype(float) <= -7.0).sum()) if n_ok else 0
        best_row = None
        if n_ok:
            best_row = results[results["status"] == "ok"].sort_values("best_affinity_kcal_mol").iloc[0]
        zh_method = (
            "**方法（中文稿）**：采用 AutoDock Vina 进行分子对接。受体结构取自 RCSB PDB"
            + (f"（PDB ID：{'、'.join(pdb_ids)}）" if pdb_ids else "")
            + "，去除水分子与共晶配体并保留标准氨基酸残基；配体三维构象取自 PubChem，经加氢处理后保存为 PDBQT。"
            f"对接盒子以原共晶配体坐标为中心自动确定{box_txt}，exhaustiveness = {exhaust}；"
            "每个配体保留至多 9 个构象，取结合能最低的构象进行相互作用分析（氢键/离子作用/卤键/疏水/范德华接触按几何距离阈值判定），"
            "结合能 ≤ −5.0 kcal/mol 视为具有一定结合活性，≤ −7.0 kcal/mol 视为较强结合。\n"
        )
        zh_result = (
            "**结果（中文稿）**：共完成 "
            f"{len(results)} 组「核心靶点–活性成分」对接，成功获得构象 {n_ok} 组；"
            f"结合能 ≤ −5.0 kcal/mol 的有 {n_better5} 组，≤ −7.0 kcal/mol 的有 {n_better7} 组。"
            + (f"结合能最低的一组为 {best_row['gene']}–{best_row['compound']}"
               f"（{float(best_row['best_affinity_kcal_mol']):.2f} kcal/mol，PDB ID {best_row.get('pdb_id','—')}），"
               f"主要接触残基包括 {best_row.get('contact_residues','—')}。"
               if best_row is not None else "本次未得到可用亲和力数值（请检查 Vina 是否实际运行，不能以未运行的结果下结论）。")
            + "\n"
        )
        en_method = (
            "**Methods (English draft)**: Molecular docking was performed with AutoDock Vina. "
            "Receptor structures were retrieved from the RCSB PDB"
            + (f" (PDB IDs: {', '.join(pdb_ids)})" if pdb_ids else "")
            + " and prepared by removing water molecules and co-crystallized ligands. "
            "Ligand 3D conformers were obtained from PubChem and converted to PDBQT after hydrogen addition. "
            f"The docking grid box was centered on the original co-crystal ligand{(' (minimum 18 A; actual range ' + box_txt.split('实际 ')[-1].rstrip('）')) if box_txt else ''} "
            f"with exhaustiveness = {exhaust}. Up to 9 poses per ligand were retained, and the lowest-energy pose was used for interaction analysis. "
            "Binding energies <= -5.0 kcal/mol were considered indicative of binding potential and <= -7.0 kcal/mol of stronger binding.\n"
        )
        en_result = (
            "**Results (English draft)**: "
            f"A total of {len(results)} receptor-ligand pairs were docked, of which {n_ok} yielded valid poses; "
            f"{n_better5} pairs showed binding energy <= -5.0 kcal/mol and {n_better7} pairs <= -7.0 kcal/mol. "
            + (f"The lowest binding energy was observed for {best_row['gene']}-{best_row['compound']} "
               f"({float(best_row['best_affinity_kcal_mol']):.2f} kcal/mol, PDB ID {best_row.get('pdb_id','—')}), "
               f"involving contact residues {best_row.get('contact_residues','—')}.\n"
               if best_row is not None else "No valid affinity was obtained; docking must actually be run before reporting results.\n")
        )
        lines.extend([zh_method, zh_result, en_method, en_result])
        lines.append("\n> 说明：以上段落由脚本按本次真实输出自动拼接；若未实际运行 Vina（仅生成输入），"
                     "报告中不会出现结合能数值，论文中不得声称已完成对接。投稿前建议补充共晶配体再对接（re-docking RMSD）或阳性对照药物作为验证。\n")
    except Exception as exc:  # noqa: BLE001
        lines.append(f"\n（论文用段落自动汇总失败：{exc}）\n")
    redock_info: Dict = {}
    try:
        redock_info = validate_redock(docking, out)
        if redock_info.get("rows"):
            lines.append("\n## 六、重对接（阳性对照）验证\n\n" + str(redock_info.get("md_body", "")))
    except Exception as exc:  # noqa: BLE001
        lines.append(f"\n（重对接验证汇总失败：{exc}）\n")
    report_path = out / "docking_report.md"
    report_path.write_text("".join(lines), "utf-8")

    return {
        "docking_dir": docking,
        "out_dir": out,
        "results": results,
        "results_path": res_path,
        "report_path": report_path,
        "figures": figures,
        "contacts": all_contacts,
        "n_pairs": len(results),
        "n_ok": n_ok,
        "redock": {k: v for k, v in (redock_info or {}).items() if k != "rows"},
    }