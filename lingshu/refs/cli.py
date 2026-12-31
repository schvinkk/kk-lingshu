"""CLI：lingshu refs check --refs 文献列表 [--text 正文] [--out 目录] [--offline] [--mailto 邮箱] [--limit N] [--json]"""

from __future__ import annotations

import json
from pathlib import Path

from .pipeline import run_refs
from .report import save_all


def cmd_check(args) -> int:
    run = run_refs(args.refs, text_path=getattr(args, "text", None), mailto=getattr(args, "mailto", "") or "",
                   rows=max(1, int(getattr(args, "rows", 5) or 5)), offline=bool(getattr(args, "offline", False)),
                   pause=float(getattr(args, "pause", 0.4) or 0.0), limit=getattr(args, "limit", None))
    out = getattr(args, "out", None) or "refs_out"
    paths = save_all(run, out)
    s = run["summary"]
    if getattr(args, "json", False):
        print(json.dumps({"meta": run["meta"], "summary": s, "citation_check": run.get("citation_check"),
                          "results": [{"index": r["index"], "status": r["status"], "status_cn": r["status_cn"],
                                       "title": r["title"], "suggested_doi": r.get("suggested_doi", ""),
                                       "title_similarity": r.get("title_similarity"), "issues": r.get("issues", []),
                                       "note": r.get("note", "")} for r in run["results"]], "files": paths},
                         ensure_ascii=False, indent=2))
    else:
        print(f"[refs] 条目 {s['n_refs']} 条（格式 {run['meta']['ref_format']}，{'离线' if run['meta']['offline'] else 'Crossref 联网核验'}）")
        for k, v in s["counts_cn"].items():
            if v:
                print(f"  {k}: {v}")
        print(f"[refs] 需要处理（mismatch + DOI 查无此号 + 未检索到 + 缺标题）：{s['needs_attention']}")
        for r in run["results"]:
            if r["status"] in ("mismatch", "doi_not_found", "not_found", "missing_title", "network_error"):
                print(f"  [{r['index']}] {r['status_cn']}  {r['title'][:50] or r['raw'][:50]}")
                if r.get("note"):
                    print(f"      {r['note']}")
                for x in r.get("issues") or []:
                    print(f"      - {x}")
        if run.get("citation_check"):
            c = run["citation_check"]
            print(f"[refs] 文内引用：引用了但表中没有 {c['cited_not_listed'] or '无'}；表中有但正文未引 {c['listed_not_cited'] or '无'}")
        print("[refs] 输出：")
        for k, v in paths.items():
            print(f"  {k}: {v}")
    return 0


def cmd_export_bib(args) -> int:
    """把解析到的参考文献导出为 BibTeX（只转录作者给的字段，不补全）。"""
    from .parse import parse_references
    parsed = parse_references(args.refs)
    lines = []
    for i, r in enumerate(parsed["refs"], 1):
        key = f"ref{i}"
        lines.append(f"@article{{{key},")
        lines.append(f"  title = {{{r.get('title', '')}}},")
        lines.append(f"  author = {{{r.get('authors', '')}}},")
        lines.append(f"  journal = {{{r.get('journal', '')}}},")
        lines.append(f"  year = {{{r.get('year', '')}}},")
        lines.append(f"  doi = {{{r.get('doi', '')}}},")
        lines.append("}")
    out = Path(args.out or "refs_export.bib")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"已导出 {len(parsed['refs'])} 条 → {out}")
    return 0
