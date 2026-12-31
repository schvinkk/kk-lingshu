"""参考文献核验流水线：解析 → 结构检查 → Crossref 核验 → 文内引用核对 → 汇总。"""

from __future__ import annotations

import datetime as _dt
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import parse as P
from . import verify as V


def structural_checks(refs: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    issues: List[Dict[str, str]] = []
    seen_doi: Dict[str, Any] = {}
    seen_title: Dict[str, Any] = {}
    for r in refs:
        idx = r.get("index") or r.get("seq")
        if not r.get("title"):
            issues.append({"index": str(idx), "code": "MISSING_TITLE", "message": "缺标题，无法核验"})
        if not r.get("year"):
            issues.append({"index": str(idx), "code": "MISSING_YEAR", "message": "缺年份"})
        if not r.get("doi"):
            issues.append({"index": str(idx), "code": "MISSING_DOI", "message": "未写 DOI（核验只能靠标题检索，建议补 DOI）"})
        if not r.get("authors") or not r.get("journal"):
            issues.append({"index": str(idx), "code": "MISSING_FIELD", "message": "缺作者或期刊（GB/T 7714 必备项）"})
        d = (r.get("doi") or "").strip().lower()
        if d:
            if d in seen_doi:
                issues.append({"index": str(idx), "code": "DUPLICATE_DOI", "message": f"与第 {seen_doi[d]} 条 DOI 重复：{d}"})
            else:
                seen_doi[d] = idx
        t = P.title_similarity(r.get("title", ""), r.get("title", "")) if r.get("title") else 0
        tn = "".join(ch for ch in (r.get("title") or "").lower() if ch.isalnum())
        if len(tn) >= 8:
            if tn in seen_title:
                issues.append({"index": str(idx), "code": "DUPLICATE_TITLE", "message": f"与第 {seen_title[tn]} 条标题归一后完全相同（疑似重复）"})
            else:
                seen_title[tn] = idx
        if r.get("title") and P.has_cjk(r.get("title", "")) and len(tn) >= 10:
            issues.append({"index": str(idx), "code": "CJK_REF", "message": "中文文献：Crossref 收录有限，未命中不代表不存在，请到 CNKI/万方/维普人工核对"})
    return issues


def check_citations(cited: List[int], refs: List[Dict[str, Any]]) -> Dict[str, Any]:
    numbers = {int(r.get("index") or r.get("seq") or 0) for r in refs}
    n_cited = set(cited)
    cited_not_listed = sorted(n for n in n_cited if n not in numbers)
    listed_not_cited = sorted(n for n in numbers if n not in n_cited)
    return {"n_citation_marks": len(cited), "cited_numbers": sorted(n_cited),
            "reference_numbers": sorted(numbers), "cited_not_listed": cited_not_listed,
            "listed_not_cited": listed_not_cited,
            "ok": len(cited_not_listed) == 0,
            "note": "文内引用编号与参考文献表逐号核对；listed_not_cited 仅为提示（综述/补充材料可能未在正文引用）"}


def run_refs(refs_path: str | Path, *, text_path: Optional[str | Path] = None, mailto: str = "",
             rows: int = 5, offline: bool = False, pause: float = 0.4, limit: Optional[int] = None) -> Dict[str, Any]:
    parsed = P.parse_references(refs_path)
    refs = parsed["refs"]
    issues = structural_checks(refs)
    results = V.verify_all(refs, mailto=mailto, rows=rows, offline=offline, pause=pause, limit=limit)
    counts = {s: sum(1 for r in results if r["status"] == s) for s in V.STATUS_ORDER}
    text_cit = None
    if text_path:
        tp = Path(text_path)
        if not tp.exists():
            raise FileNotFoundError(f"找不到正文文件：{tp}")
        if tp.suffix.lower() == ".docx":
            from docx import Document
            body = "\n".join(p.text for p in Document(str(tp)).paragraphs)
        else:
            body = tp.read_text(encoding="utf-8", errors="ignore")
        text_cit = check_citations(P.extract_intext_citations(body), refs)
    needs_attention = counts["mismatch"] + counts["doi_not_found"] + counts["not_found"] + counts["missing_title"]
    from ..config import VERSION
    return {
        "meta": {"version": VERSION, "module": "refs", "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
                 "refs_path": str(refs_path), "ref_format": parsed["format"], "n_refs": len(refs),
                 "text_path": str(text_path) if text_path else "", "offline": bool(offline),
                 "mailto": mailto, "rows": rows, "parse_notes": parsed["notes"]},
        "declaration": "本模块只做参考文献的事实核验（Crossref 公开元数据），不补写、不生成文献；判定阈值见 verify.VERIFY_RULES，需作者人工复核后定稿。",
        "summary": {"n_refs": len(refs), "counts": counts, "counts_cn": {V.STATUS_CN[k]: v for k, v in counts.items()},
                    "needs_attention": needs_attention, "n_structural_issues": len(issues)},
        "verify_rules": V.VERIFY_RULES,
        "structural_issues": issues,
        "results": results,
        "citation_check": text_cit,
        "limitations": ["Crossref 主要收录带 DOI 的英文/国际文献；中文期刊、书籍、学位论文、政策文件多未收录，not_found 不等于不存在",
                        "核验只基于标题/年份/期刊的字符相似度与 DOI 记录，不判断文献内容是否支持正文论点",
                        "不补写缺失字段、不生成新文献；疑似 DOI 写错时只提示 Crossref 命中记录的 DOI，由作者核对原文",
                        "网络错误/离线时条目为「未核验」，不得当作通过"],
    }
