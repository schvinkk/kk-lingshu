"""灵素论文反向核查（papercheck）：对任意论文做内部一致性 / 数学自洽 / 统计自洽审计。

接口：
    from lingshu.papercheck import run_papercheck
    res = run_papercheck("论文.docx", out_dir="反向核查_xxx")
"""
from __future__ import annotations

import csv
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

from ..config import VERSION
from .checks import run_checks, score_findings
from .reader import load_paper
from .report import render_docx, render_html, render_md, write_csv

__all__ = ["run_papercheck", "load_paper"]


def _safe_stem(name: str) -> str:
    s = re.sub(r"[\\/:*?\"<>|\s]+", "_", name).strip("_")
    return s[:48] or "paper"


def run_papercheck(paper, out_dir=None, docx: bool = True) -> Dict:
    doc = load_paper(paper)
    findings = run_checks(doc)
    sc = score_findings(findings)
    p = Path(paper)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out = Path(out_dir) if out_dir else p.parent / f"反向核查_{_safe_stem(p.stem)}"
    out.mkdir(parents=True, exist_ok=True)
    res = {
        "ok": True,
        "tool": f"lingshu papercheck v{VERSION}",
        "paper_path": str(p.resolve()),
        "paper_name": p.stem,
        "generated_at": now,
        "source": doc.source,
        "chars": len(doc.text),
        "n_paragraphs": len(doc.paragraphs),
        "n_tables": len(doc.tables),
        "score": sc["score"],
        "grade": sc["grade"],
        "verdict": sc["verdict"],
        "counts": sc["counts"],
        "findings": findings,
        "table_index": [{"index": t.index, "caption": t.caption, "rows": len(t.rows), "cols": len(t.header)} for t in doc.tables],
        "files": {},
    }
    files = {
        "md": out / "反向核查报告.md",
        "html": out / "反向核查报告.html",
        "csv": out / "反向核查明细.csv",
    }
    files["md"].write_text(render_md(res), encoding="utf-8")
    files["html"].write_text(render_html(res), encoding="utf-8")
    write_csv(findings, files["csv"])
    if docx:
        dx = out / "反向核查报告.docx"
        if render_docx(res, dx):
            files["docx"] = dx
    files["json"] = out / "papercheck_manifest.json"
    res["files"] = {k: str(v) for k, v in files.items()}
    files["json"].write_text(json.dumps({k: v for k, v in res.items() if k != "files"} | {"files": res["files"]},
                                         ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return res
