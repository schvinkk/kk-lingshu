"""v0.50.0：共晶配体重对接（re-docking）阳性对照验证。"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from lingshu.cli import build_parser
from lingshu.np.dock import extract_native_ligand
from lingshu.np.dock_results import parse_pdb_ligand_atoms, redock_rmsd, validate_redock

ROOT = Path(__file__).resolve().parents[1]

_NATIVE = """HETATM    1  C1  LIG A 501       0.000   0.000   0.000  1.00 20.00           C
HETATM    2  C2  LIG A 501       1.400   0.000   0.000  1.00 20.00           C
HETATM    3  O1  LIG A 501       2.000   1.200   0.000  1.00 20.00           O
HETATM    4  H1  LIG A 501      -0.500   0.900   0.000  1.00 20.00           H
HETATM    5  C1  LIG B 601      50.000  50.000  50.000  1.00 20.00           C
HETATM    6  C2  LIG B 601      51.400  50.000  50.000  1.00 20.00           C
HETATM    7  O1  LIG B 601      52.000  51.200  50.000  1.00 20.00           O
HETATM    8  O   HOH A 900      10.000  10.000  10.000  1.00 20.00           O
END
"""


def _pdbqt(dx=0.0):
    lines = ["MODEL 1", "REMARK VINA RESULT:      -7.5      0.000      0.000"]
    for i, (name, x, y, z, el) in enumerate([
        ("C1", 0.0 + dx, 0.0, 0.0, "C"), ("C2", 1.4 + dx, 0.0, 0.0, "C"),
        ("O1", 2.0 + dx, 1.2, 0.0, "OA"), ("HD1", -0.5, 0.9, 0.0, "HD"),
    ], 1):
        lines.append(f"ATOM  {i:5d}  {name:<3s} LIG A 501    {x:8.3f}{y:8.3f}{z:8.3f}  1.00 20.00    {0.0:6.2f} {el}")
    lines += ["ENDMDL", "END"]
    return "\n".join(lines)


def test_extract_native_ligand_picks_copy_near_center(tmp_path):
    out = tmp_path / "native.pdb"
    n = extract_native_ligand(_NATIVE, "LIG", out, center=(0.0, 0.0, 0.0))
    assert n == 3  # 去氢后的 3 个重原子
    txt = out.read_text("utf-8")
    assert "501" in txt and "601" not in txt and "HOH" not in txt


def test_redock_rmsd_pass_fail_and_none(tmp_path):
    native = parse_pdb_ligand_atoms(_NATIVE.split("HOH")[0].split("HETATM    5")[0])
    # 只留 A 链配体
    native = [a for a in native if a["name"] in ("C1", "C2", "O1")]
    from lingshu.np.dock_results import parse_pdbqt_models
    pose_ok = parse_pdbqt_models(_pdbqt(0.1))[0]["atoms"]
    r = redock_rmsd(native, pose_ok)
    assert r is not None and r < 0.2
    pose_far = parse_pdbqt_models(_pdbqt(3.0))[0]["atoms"]
    r2 = redock_rmsd(native, pose_far)
    assert r2 is not None and r2 > 2.0
    # 原子数不匹配返回 None
    assert redock_rmsd(native, pose_ok[:2]) is None


def test_validate_redock_end_to_end(tmp_path):
    docking = tmp_path / "docking"
    (docking / "redock").mkdir(parents=True)
    (docking / "redock" / "A_native.pdb").write_text(_NATIVE.split("HETATM    5")[0] + "END\n", "utf-8")
    (docking / "configs").mkdir()
    # 尚未运行
    pd.DataFrame([{"gene": "A", "pdb_id": "1AAA", "ligand_code": "LIG", "n_native_heavy_atoms": 3,
                   "native_pdb": "redock/A_native.pdb", "out_pdbqt": "configs/redock_A_out.pdbqt"}]).to_csv(
        docking / "redock" / "redock_setup.csv", index=False)
    r0 = validate_redock(docking)
    assert r0["n_run"] == 0 and r0["rows"].iloc[0]["status"] == "not_run"
    assert "尚未实际运行重对接" in r0["md_body"]
    # 放入接近构象 → pass
    (docking / "configs" / "redock_A_out.pdbqt").write_text(_pdbqt(0.05), "utf-8")
    r1 = validate_redock(docking)
    assert r1["n_run"] == 1 and r1["n_pass"] == 1 and r1["rows"].iloc[0]["status"] == "pass"
    assert (r1["out_dir"] if "out_dir" in r1 else docking / "analysis" / "redock_validation.csv").exists()
    # 放入远离构象 → fail
    (docking / "configs" / "redock_A_out.pdbqt").write_text(_pdbqt(4.0), "utf-8")
    r2 = validate_redock(docking)
    assert r2["n_pass"] == 0 and r2["rows"].iloc[0]["status"] == "fail"


def test_cli_redock_parser_and_docs():
    a = build_parser().parse_args(["np", "redock", "--dir", "x", "--json"])
    assert a.json is True and a.dir == "x"
    ch = (ROOT / "docs" / "分子对接与重对接验证.md").read_text(encoding="utf-8")
    assert "re-docking" in ch or "重对接" in ch
