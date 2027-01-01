"""分子对接输入准备（AutoDock Vina 规范）。

网络药理学跑完后，最常见的"下一步"是拿枢纽基因 × 核心成分做分子对接。
本模块把最费时的准备工作自动化：

1. 枢纽基因（或用户给定基因列表）→ UniProt（人源 reviewed）→ RCSB PDB 结构
   （优先分辨率好、带小分子配体的条目）
2. 从原配体坐标自动算 Vina 搜索盒（center_x/y/z + size_x/y/z，留 6 Å 边距、最小 18 Å）
3. 成分（PubChem CID）→ 3D SDF 配体
4. 生成：receptor.pdb / ligand sdf / vina 配置 / 批量运行脚本 run_dock.sh
5. 本机若装有 openbabel + vina，可加 `--run` 直接跑（否则只生成输入，不假装有分数）

输出目录：
    docking/
      receptor_<GENE>.pdb
      ligands/<CID>.sdf
      configs/<GENE>__<CID>.txt
      docking_setup.csv        # 每一对：基因/结构/盒子/成分/文件路径
      run_dock.sh              # 一键准备 pdbqt + 对接
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import pandas as pd

from ..sources import pdb as pdb_src
from ..sources.pubchem import BASE as PUBCHEM_BASE
from ..cache import fetch

VINA_CONFIG = """# AutoDock Vina 配置 —— 由 灵素 Lingshu 自动生成
receptor = {receptor_q}
ligand = {ligand_q}

center_x = {cx}
center_y = {cy}
center_z = {cz}
size_x = {sx}
size_y = {sy}
size_z = {sz}

exhaustiveness = {exhaustiveness}
num_modes = {n_poses}
energy_range = 4
seed = 42
out = {out_q}
"""


def _log(msg: str) -> None:
    print(f"[灵素] {msg}", file=sys.stderr, flush=True)


def _which(name: str) -> Optional[str]:
    return shutil.which(name)


def extract_native_ligand(pdb_text: str, ligand_code: str, out_path: Path,
                          center: Optional[Sequence[float]] = None) -> int:
    """从受体 PDB 中提取共晶配体（resName == ligand_code）写成独立 PDB，供重对接（re-docking）验证。

    若存在多拷贝，取距离对接盒子中心（首个原子或重心最近）的那一份。
    返回写出的重原子行数；找不到返回 0。
    """
    code = str(ligand_code or "").strip().upper()
    if not code:
        return 0
    groups: Dict[tuple, List[str]] = {}
    for line in pdb_text.splitlines():
        if not line.startswith("HETATM") or len(line) < 54:
            continue
        resname = line[17:20].strip().upper()
        if resname != code:
            continue
        alt = line[16].strip()
        if alt and alt not in ("A", "1", ""):
            continue
        key = (line[21].strip(), line[22:27].strip())
        groups.setdefault(key, []).append(line)
    if not groups:
        return 0
    best_key, best_d = None, None
    for k, lines in groups.items():
        xs = []
        for ln in lines:
            try:
                xs.append((float(ln[30:38]), float(ln[38:46]), float(ln[46:54])))
            except ValueError:
                continue
        if not xs:
            continue
        if center is not None and len(center) == 3:
            cx, cy, cz = float(center[0]), float(center[1]), float(center[2])
            d = min((x - cx) ** 2 + (y - cy) ** 2 + (z - cz) ** 2 for x, y, z in xs)
        else:
            d = 0.0
        if best_d is None or d < best_d:
            best_key, best_d = k, d
    if best_key is None:
        return 0
    lines = [ln for ln in groups[best_key] if not (len(ln) >= 78 and ln[76:78].strip().upper() == "H")]
    if not lines:
        return 0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines + ["END", ""]), "utf-8")
    return len(lines)


def pubchem_sdf(cid: str, out_path: Path) -> bool:
    """下载 PubChem 3D SDF（record_type=3d）。"""
    if out_path.exists() and out_path.stat().st_size > 0:
        return True
    try:
        txt = fetch(
            f"{PUBCHEM_BASE}/compound/cid/{cid}/SDF",
            source="PubChem",
            params={"record_type": "3d"},
            note=f"3D SDF for CID {cid}",
        )
    except Exception:
        return False
    if "$$$$" not in txt:
        return False
    out_path.write_text(txt, "utf-8")
    return True


def _select_compounds(compounds: pd.DataFrame, top: int) -> pd.DataFrame:
    df = compounds.copy()
    if "cid" in df.columns:
        df = df[df["cid"].notna() & (df["cid"].astype(str).str.strip() != "")]
    if "n_targets" in df.columns:
        df["_n"] = pd.to_numeric(df["n_targets"], errors="coerce").fillna(0)
        df = df.sort_values("_n", ascending=False)
    return df.head(top)


def _select_genes(hub_csv: Optional[Path], genes: Optional[Sequence[str]], top: int) -> List[str]:
    if genes:
        return [g.strip() for g in genes if str(g).strip()][:top]
    if hub_csv is None or not Path(hub_csv).exists():
        raise SystemExit("需要提供 --genes 或包含 tables/hub_genes.csv 的 --run 目录")
    h = pd.read_csv(hub_csv)
    col = "node" if "node" in h.columns else h.columns[0]
    return h[col].astype(str).head(top).tolist()


def prep_docking(
    out: str | Path,
    genes: Optional[Sequence[str]] = None,
    compounds_csv: Optional[str | Path] = None,
    hub_csv: Optional[str | Path] = None,
    top_genes: int = 5,
    top_compounds: int = 5,
    max_resolution: float = 3.0,
    run: bool = False,
    exhaustiveness: int = 16,
    n_poses: int = 9,
    resume: bool = False,
    jobs: int = 1,
) -> Dict:
    out = Path(out)
    docking = out / "docking"
    (docking / "ligands").mkdir(parents=True, exist_ok=True)
    (docking / "configs").mkdir(parents=True, exist_ok=True)

    gene_list = _select_genes(Path(hub_csv) if hub_csv else None, genes, top_genes)
    if compounds_csv is None and hub_csv is not None:
        cand = Path(hub_csv).parent / "compounds.csv"
        compounds_csv = cand if cand.exists() else None
    if compounds_csv is None:
        raise SystemExit("需要提供 --compounds 或一个含 tables/compounds.csv 的 --run 目录")
    comps = _select_compounds(pd.read_csv(compounds_csv), top_compounds)
    if comps.empty:
        raise SystemExit("没有带 PubChem CID 的成分可用于对接准备")

    _log(f"对接准备：{len(gene_list)} 个基因 × {len(comps)} 个成分")

    # 1) 配体 SDF
    ligands: List[Dict] = []
    for _, r in comps.iterrows():
        cid = str(r.get("cid", "")).strip()
        if not cid or cid.lower() == "nan":
            continue
        sdf = docking / "ligands" / f"{cid}.sdf"
        ok = pubchem_sdf(cid, sdf)
        if ok:
            ligands.append({
                "compound_id": r.get("compound_id", ""),
                "compound": r.get("name", cid),
                "cid": cid,
                "sdf": sdf,
            })
        else:
            _log(f"  跳过 {r.get('name', cid)}：PubChem 无 3D 构象")
    if not ligands:
        raise SystemExit("没有一个成分拿到 3D SDF，无法准备对接")

    # 2) 受体结构与盒子
    receptors: List[Dict] = []
    for g in gene_list:
        up = pdb_src.uniprot_lookup(g)
        if not up or not up.get("accession"):
            _log(f"  {g}: UniProt 未找到人源 reviewed 条目，跳过")
            continue
        st = pdb_src.best_structure(up["accession"], max_resolution=max_resolution)
        if not st:
            _log(f"  {g}: 没有找到带小分子配体的可用结构（≤{max_resolution} Å），跳过")
            continue
        rec = docking / f"receptor_{g}.pdb"
        rec.write_text(st["pdb_text"], "utf-8")
        receptors.append({
            "gene": g, "uniprot": up["accession"], "protein": up.get("protein_name", ""),
            "pdb_id": st["pdb_id"], "resolution": st["resolution"], "ligand_code": st["ligand"],
            "cx": st["center"][0], "cy": st["center"][1], "cz": st["center"][2],
            "sx": st["size"][0], "sy": st["size"][1], "sz": st["size"][2],
            "receptor": rec,
        })
        _log(f"  {g} → UniProt {up['accession']} · PDB {st['pdb_id']}（{st['resolution']} Å，原配体 {st['ligand']}）")

    if not receptors:
        raise SystemExit("所有基因都没找到可用结构，无法准备对接")

    # 3) 逐对生成配置 + 脚本
    rows: List[Dict] = []
    script: List[str] = ["#!/usr/bin/env bash",
                         "# 由 灵素 Lingshu 生成：先把受体/配体转 pdbqt，再跑 AutoDock Vina",
                         "set -euo pipefail", 'cd "$(dirname "$0")"', ""]
    vina = _which("vina") or _which("vina_1.2.5_linux_x86_64")
    obabel = _which("obabel")
    redock_rows: List[Dict] = []
    (docking / "redock").mkdir(parents=True, exist_ok=True)
    for rec in receptors:
        g = rec["gene"]
        script += [
            f"# ---- {g} ----",
            # 注意：obabel 的选项要写在输入文件之后，否则 3.x 会报错
            f"obabel receptor_{g}.pdb -O receptor_{g}.pdbqt -xr -p 7.4 2>/dev/null || true",
        ]
        # 阳性对照重对接（re-docking）：把原共晶配体放回同一个盒子再对接一次，用于验证对接流程可靠性
        try:
            native_pdb = docking / "redock" / f"{g}_native.pdb"
            n_native = extract_native_ligand(
                rec["receptor"].read_text("utf-8", errors="ignore"),
                str(rec["ligand_code"]), native_pdb,
                center=(rec["cx"], rec["cy"], rec["cz"]),
            )
            if n_native > 0:
                rcfg = docking / "configs" / f"redock_{g}.txt"
                rout = f"configs/redock_{g}_out.pdbqt"
                rcfg.write_text(
                    VINA_CONFIG.format(
                        receptor_q=f"receptor_{g}.pdbqt",
                        ligand_q=f"ligands/native_{g}.pdbqt",
                        cx=rec["cx"], cy=rec["cy"], cz=rec["cz"],
                        sx=rec["sx"], sy=rec["sy"], sz=rec["sz"],
                        out_q=rout,
                        exhaustiveness=int(exhaustiveness),
                        n_poses=int(n_poses),
                    ),
                    "utf-8",
                )
                script += [
                    f"obabel redock/{g}_native.pdb -O ligands/native_{g}.pdbqt -h -p 7.4 2>/dev/null || true",
                    f"vina --config configs/redock_{g}.txt --log configs/redock_{g}_log.txt || true",
                ]
                redock_rows.append({
                    "gene": g, "pdb_id": rec["pdb_id"], "ligand_code": rec["ligand_code"],
                    "native_pdb": f"redock/{g}_native.pdb",
                    "native_pdbqt": f"ligands/native_{g}.pdbqt",
                    "config": f"configs/redock_{g}.txt",
                    "out_pdbqt": rout, "log": f"configs/redock_{g}_log.txt",
                    "n_native_heavy_atoms": n_native,
                })
        except Exception as exc:  # noqa: BLE001
            _log(f"  {g}: 重对接准备跳过（{exc}）")
        for lg in ligands:
            cid = lg["cid"]
            cfg = docking / "configs" / f"{g}__{cid}.txt"
            out_rel = f"configs/{g}__{cid}_out.pdbqt"
            cfg.write_text(
                VINA_CONFIG.format(
                    receptor_q=f"receptor_{g}.pdbqt",
                    ligand_q=f"ligands/{cid}.pdbqt",
                    cx=rec["cx"], cy=rec["cy"], cz=rec["cz"],
                    sx=rec["sx"], sy=rec["sy"], sz=rec["sz"],
                    out_q=out_rel,
                    exhaustiveness=int(exhaustiveness),
                    n_poses=int(n_poses),
                ),
                "utf-8",
            )
            script += [
                f"obabel ligands/{cid}.sdf -O ligands/{cid}.pdbqt -p 7.4 2>/dev/null || true",
                f"vina --config configs/{g}__{cid}.txt --log configs/{g}__{cid}_log.txt || true",
            ]
            rows.append({
                "gene": g, "uniprot": rec["uniprot"], "pdb_id": rec["pdb_id"],
                "resolution": rec["resolution"], "ligand_code": rec["ligand_code"],
                "center_x": rec["cx"], "center_y": rec["cy"], "center_z": rec["cz"],
                "size_x": rec["sx"], "size_y": rec["sy"], "size_z": rec["sz"],
                "compound_id": lg["compound_id"], "compound": lg["compound"], "cid": cid,
                "config": str(cfg.relative_to(docking)),
                "receptor": rec["receptor"].name,
                "ligand_sdf": f"ligands/{cid}.sdf",
                "out_pdbqt": out_rel,
            })
    script += ["", 'echo "对接完成，结果在 configs/*_log.txt 与 configs/*_out.pdbqt"']
    sh = docking / "run_dock.sh"
    sh.write_text("\n".join(script) + "\n", "utf-8")
    sh.chmod(0o755)

    summary = pd.DataFrame(rows)
    summary.to_csv(docking / "docking_setup.csv", index=False, encoding="utf-8-sig")
    if redock_rows:
        pd.DataFrame(redock_rows).to_csv(docking / "redock" / "redock_setup.csv", index=False, encoding="utf-8-sig")
    _log(f"对接输入已生成：{len(summary)} 对 → {docking}")

    executed = 0
    if run:
        if vina and obabel:
            proc = subprocess.run(["bash", "run_dock.sh"], cwd=docking, capture_output=True, text=True)
            _log(f"已经调用本地 vina：退出码 {proc.returncode}")
            executed = 1 if proc.returncode == 0 else 0
        elif obabel:
            # 没有 Vina 命令行时，回退到 vina Python 包（pip install vina）
            executed = _run_vina_python(docking, summary, exhaustiveness=exhaustiveness,
                                        n_poses=n_poses, resume=resume, jobs=jobs)
        else:
            _log("未检测到 obabel / vina，无法实际对接（已生成脚本，装好后在 docking 目录运行 bash run_dock.sh）")

    return {
        "out": out,
        "docking_dir": docking,
        "summary": summary,
        "summary_path": docking / "docking_setup.csv",
        "script": sh,
        "vina_found": bool(vina),
        "obabel_found": bool(obabel),
        "executed": executed,
        "redock_pairs": len(redock_rows),
        "redock_setup": str(docking / "redock" / "redock_setup.csv") if redock_rows else "",
    }

def _dock_pair_python(args: tuple) -> tuple:
    """单个「基因 × 配体」对接的 Python Vina 执行单元（供线程池调用）。"""
    from vina import Vina

    gene, row, docking_str, exhaustiveness, n_poses, seed = args
    docking = Path(docking_str)
    cid = str(row["cid"])
    rec_pdbqt = docking / f"receptor_{gene}.pdbqt"
    lig_pdbqt = docking / "ligands" / f"{cid}.pdbqt"
    out_pdbqt = docking / row["out_pdbqt"]
    if not lig_pdbqt.exists():
        return (gene, cid, False, None, "配体 pdbqt 不存在")
    try:
        v = Vina(sf_name="vina", cpu=0, seed=int(seed), verbosity=0)
        v.set_receptor(str(rec_pdbqt))
        v.set_ligand_from_file(str(lig_pdbqt))
        v.compute_vina_maps(
            center=[float(row["center_x"]), float(row["center_y"]), float(row["center_z"])],
            box_size=[float(row["size_x"]), float(row["size_y"]), float(row["size_z"])],
        )
        v.dock(exhaustiveness=int(exhaustiveness), n_poses=int(n_poses))
        out_pdbqt.parent.mkdir(parents=True, exist_ok=True)
        v.write_poses(str(out_pdbqt), n_poses=int(n_poses), overwrite=True)
        # 另存一份与命令行 --log 命名习惯一致的 pdbqt，便于分析脚本/用户查找
        v.write_poses(str(docking / "configs" / f"{gene}__{cid}_log.pdbqt"),
                      n_poses=int(n_poses), overwrite=True)
        best = float(v.score()[0])
        return (gene, cid, True, best, None)
    except Exception as e:  # noqa: BLE001
        return (gene, cid, False, None, f"{type(e).__name__}: {str(e)[:120]}")


def _run_vina_python(docking: Path, summary: pd.DataFrame, exhaustiveness: int = 16,
                     n_poses: int = 9, resume: bool = False, jobs: int = 1) -> int:
    """用 vina 的 Python 接口逐对执行对接（命令行不可用时的回退；支持续跑与多线程）。"""
    try:
        import vina  # noqa: F401
    except Exception:
        _log("未检测到 vina 命令行，也未安装 vina Python 包（pip install vina），已生成脚本供稍后运行")
        return 0
    from concurrent.futures import ThreadPoolExecutor, as_completed

    obabel = _which("obabel")
    # 1) 先做受体/配体 pdbqt 转换（一次即可，多线程共享）
    for g, grp in summary.groupby("gene", sort=False):
        rec_pdb = docking / f"receptor_{g}.pdb"
        rec_pdbqt = docking / f"receptor_{g}.pdbqt"
        if not rec_pdbqt.exists():
            r = subprocess.run([obabel, str(rec_pdb), "-O", str(rec_pdbqt), "-xr", "-p", "7.4"],
                               capture_output=True, text=True)
            if r.returncode != 0 or not rec_pdbqt.exists():
                _log(f"  {g}: obabel 受体转换失败：{r.stderr.strip()[:120]}")
                continue
        for _, row in grp.iterrows():
            cid = str(row["cid"])
            lig_pdbqt = docking / "ligands" / f"{cid}.pdbqt"
            if not lig_pdbqt.exists():
                r = subprocess.run([obabel, str(docking / "ligands" / f"{cid}.sdf"),
                                    "-O", str(lig_pdbqt), "-p", "7.4"],
                                   capture_output=True, text=True)
                if r.returncode != 0 or not lig_pdbqt.exists():
                    _log(f"  {cid}: obabel 配体转换失败")

    # 2) 组装任务（续跑时跳过已有结果）
    tasks = []
    skipped = 0
    for _, row in summary.iterrows():
        g = str(row["gene"])
        cid = str(row["cid"])
        out_pdbqt = docking / str(row["out_pdbqt"])
        if resume and out_pdbqt.exists() and out_pdbqt.stat().st_size > 0:
            skipped += 1
            continue
        if not (docking / f"receptor_{g}.pdbqt").exists() or not (docking / "ligands" / f"{cid}.pdbqt").exists():
            continue
        tasks.append((g, row.to_dict(), str(docking), int(exhaustiveness), int(n_poses), 42))
    if skipped:
        _log(f"续跑：跳过已完成的 {skipped} 对")
    if not tasks:
        return 1 if skipped else 0

    done = 0
    workers = max(1, min(int(jobs or 1), len(tasks)))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_dock_pair_python, t) for t in tasks]
        for fut in as_completed(futs):
            gene, cid, ok, best, err = fut.result()
            if ok:
                _log(f"  {gene} × {cid}：最优 {best:.3f} kcal/mol")
                done += 1
            else:
                _log(f"  {gene} × {cid}: 对接失败：{err}")
    _log(f"vina Python 接口完成 {done}/{len(tasks)} 对")
    return 1 if done else 0
