"""tcm_clinic 运行编排：读表 → 门禁 → 四条链路 → 报告。无任何 AI 调用。"""

from __future__ import annotations

import datetime as _dt
import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import analyses as A
from . import contract as C
from . import libraries as L


def _sha16(p: str | Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]


def run_clinic(cases_path: str | Path, *, syndrome_lib: str | Path | None = None,
               herb_lib: str | Path | None = None, thresholds: Optional[Dict[str, float]] = None,
               correction: str = "bh", mcid: Optional[float] = None,
               command: str = "") -> Dict[str, Any]:
    syn = L.load_syndrome_library(syndrome_lib)
    herb = L.load_herb_library(herb_lib)
    data = C.read_cases(cases_path)
    contract = C.validate(data, syn)
    usable = contract.usable

    audits = [A.syndrome_audit(r, syn, thresholds) for r in usable]
    matches = [A.formula_syndrome_match(r, syn, herb) for r in usable]
    assoc = A.constitution_syndrome_assoc(usable, correction=correction)

    # MCID：命令行参数优先；否则取病例表 mcid 列（全表唯一非空值时生效）
    mcid_use: Optional[float] = mcid
    if mcid_use is None:
        vals = {str(r.get("mcid")).strip() for r in usable if str(r.get("mcid")).strip()}
        if len(vals) == 1:
            try:
                mcid_use = float(next(iter(vals)))
            except ValueError:
                mcid_use = None
    outc = A.outcome_audit(data.get("outcomes", []), mcid=mcid_use)

    run: Dict[str, Any] = {
        "ok": contract.ok and not assoc.get("error_code"),
        "contract": {"ok": contract.ok, "n_input": contract.n_input, "n_usable": len(usable),
                     "blocks": [i.as_dict() for i in contract.blocks],
                     "warnings": [i.as_dict() for i in contract.warnings],
                     "issues": [i.as_dict() for i in contract.issues]},
        "syndrome_audit": audits,
        "formula_match": matches,
        "constitution_assoc": assoc,
        "outcome_audit": outc,
        "meta": {
            "tool": "lingshu", "module": "tcm_clinic",
            "generated_at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "cases_sha256_16": _sha16(cases_path),
            "cases_path": str(cases_path),
            "syndrome_lib": {"source": syn["source"], "version": syn["version"],
                             "n_entries": syn["n_entries"], "n_unverified": syn["n_unverified"],
                             "is_builtin": syn["is_builtin"]},
            "herb_lib": {"source": herb["source"], "version": herb["version"],
                         "n_herbs": herb["n_herbs"], "is_builtin": herb["is_builtin"]},
            "thresholds": audits[0]["thresholds"] if audits and "thresholds" in audits[0] else A.DEFAULT_THRESHOLDS,
            "threshold_basis": A.THRESHOLD_BASIS,
            "multiple_testing_correction": correction,
            "mcid_used": mcid_use,
            "symptom_rows": len(data.get("symptoms", [])),
            "outcome_rows": len(data.get("outcomes", [])),
            "command": command,
        },
    }
    return run
