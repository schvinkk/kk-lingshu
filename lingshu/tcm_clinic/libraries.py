"""术语库加载：证候标准术语库（含治法）与药物功用标签库。

库格式为 CSV，必须有列：
  证候库： entry_id, syndrome_standard, aliases, symptoms, tongue, pulse, treatment_principle, source, source_status, library_version
  功用库： herb, functions, source, source_status, library_version

默认使用包内 `lingshu/data/tcm_syndrome_starter.csv` 与 `tcm_herb_functions_starter.csv`——
这两个是**教学整理的内置起步库（source_status=待核实）**，未逐条对齐 GB/T 16751.2 原文；
发表前请用 `--syndrome-lib` / `--herb-lib` 换成你核对过的版本。
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Dict, List, Optional

_DATA = Path(__file__).resolve().parent.parent / "data"
DEFAULT_SYNDROME_LIB = _DATA / "tcm_syndrome_starter.csv"
DEFAULT_HERB_LIB = _DATA / "tcm_herb_functions_starter.csv"

REQUIRED_SYN_COLS = ["entry_id", "syndrome_standard", "symptoms", "tongue", "pulse",
                     "treatment_principle", "source", "library_version"]
REQUIRED_HERB_COLS = ["herb", "functions", "source", "library_version"]


def _split(v: str) -> List[str]:
    return [x.strip() for x in str(v or "").replace("｜", "|").replace("、", "|").split("|") if x.strip()]


def load_syndrome_library(path: Optional[str | Path] = None) -> Dict[str, Any]:
    p = Path(path) if path else DEFAULT_SYNDROME_LIB
    if not p.exists():
        raise FileNotFoundError(f"找不到证候术语库：{p}")
    with p.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError(f"证候术语库为空：{p}")
    missing = [c for c in REQUIRED_SYN_COLS if c not in rows[0]]
    if missing:
        raise ValueError(f"证候术语库缺少列：{'、'.join(missing)}（见 docs/中医术语标准登记.md）")
    entries: Dict[str, Dict[str, Any]] = {}
    index: Dict[str, str] = {}
    versions = set()
    unverified = 0
    for r in rows:
        std = str(r.get("syndrome_standard") or "").strip()
        if not std:
            continue
        v = str(r.get("library_version") or "").strip()
        versions.add(v)
        src = str(r.get("source") or "").strip()
        status = str(r.get("source_status") or "").strip()
        if status == "待核实" or not src:
            unverified += 1
        ent = {
            "entry_id": str(r.get("entry_id") or "").strip(),
            "syndrome_standard": std,
            "aliases": _split(r.get("aliases")),
            "symptoms": _split(r.get("symptoms")),
            "tongue": _split(r.get("tongue")),
            "pulse": _split(r.get("pulse")),
            "treatment_principle": _split(r.get("treatment_principle")),
            "source": src, "source_status": status,
        }
        entries[std] = ent
        index[std] = std
        for a in ent["aliases"]:
            index.setdefault(a, std)
    version = next(iter(versions)) if len(versions) == 1 else ""
    if len(versions) > 1:
        version = ""  # 版本不一致视为无有效版本号
    return {"entries": entries, "index": index, "version": version, "source": str(p),
            "n_entries": len(entries), "n_unverified": unverified,
            "is_builtin": p.resolve() == DEFAULT_SYNDROME_LIB.resolve()}


def load_herb_library(path: Optional[str | Path] = None) -> Dict[str, Any]:
    p = Path(path) if path else DEFAULT_HERB_LIB
    if not p.exists():
        raise FileNotFoundError(f"找不到药物功用库：{p}")
    with p.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError(f"药物功用库为空：{p}")
    missing = [c for c in REQUIRED_HERB_COLS if c not in rows[0]]
    if missing:
        raise ValueError(f"药物功用库缺少列：{'、'.join(missing)}（见 docs/中医术语标准登记.md）")
    herbs: Dict[str, Dict[str, Any]] = {}
    versions = set()
    for r in rows:
        h = str(r.get("herb") or "").strip()
        if not h:
            continue
        versions.add(str(r.get("library_version") or "").strip())
        herbs[h] = {"functions": _split(r.get("functions")),
                    "source": str(r.get("source") or "").strip(),
                    "source_status": str(r.get("source_status") or "").strip()}
    version = next(iter(versions)) if len(versions) == 1 else ""
    return {"herbs": herbs, "version": version, "source": str(p), "n_herbs": len(herbs),
            "is_builtin": p.resolve() == DEFAULT_HERB_LIB.resolve()}
