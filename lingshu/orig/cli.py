"""orig 模块 CLI 实现。"""

from __future__ import annotations

import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Dict, List

from .ai_style import analyze_style, score_text
from .report import write_reports
from .rewrite import rewrite_text, suggestions_for
from .similarity import check_similarity, internal_duplicates
from .text import read_doc_text

_TEXT_EXT = {".md", ".markdown", ".txt", ".docx"}


def _collect_corpus(paths: List[str], exclude: Path | None = None) -> List[Dict[str, str]]:
    docs: List[Dict[str, str]] = []
    for p in paths or []:
        pp = Path(p)
        if not pp.exists():
            print(f"⚠️ 语料路径不存在，已跳过：{pp}")
            continue
        files = [pp] if pp.is_file() else sorted(
            f for f in pp.rglob("*") if f.is_file() and f.suffix.lower() in _TEXT_EXT)
        for f in files:
            if exclude and f.resolve() == exclude.resolve():
                continue
            t, note = read_doc_text(f)
            if t.strip():
                docs.append({"name": f.name, "text": t})
    return docs


def _targets(text_arg: str) -> List[Path]:
    p = Path(text_arg)
    if p.is_dir():
        return sorted(f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in _TEXT_EXT)
    return [p]


def _summary(doc: str, style: Dict, sim: Dict, dup: Dict, rewrite: Dict | None) -> Dict:
    out = {
        "document": doc,
        "style_score": style["score"], "band": style["band"], "confidence": style["confidence"],
        "chars": style["stats"]["chars"], "n_sentences": style["stats"]["n_sentences"],
        "n_paragraphs": style["stats"]["n_paragraphs"],
        "risky_paragraphs": len(style.get("risky_paragraphs", [])),
        "template_hits": style["stats"]["template_hits"],
        "match_ratio": round(sim["match_ratio"], 4) if sim.get("has_corpus") else None,
        "longest_match": sim["longest"]["length"] if sim.get("longest") else 0,
        "n_duplicate_sentences": dup.get("n_duplicate_sentences", 0),
    }
    if rewrite:
        out["rewrite_n_changes"] = rewrite["n_changes"]
        out["protected_ok"] = rewrite["protected"]["preserved"]
    return out


def cmd_check(args) -> int:
    targets = _targets(args.text)
    if not targets:
        print(f"未找到可读文本：{args.text}")
        return 1
    out_root = Path(args.out) if args.out else Path("orig_check") / f"check_{_dt.datetime.now():%Y%m%d_%H%M%S}"
    summaries = []
    for t in targets:
        text, note = read_doc_text(t)
        if not text.strip():
            print(f"⚠️ 跳过 {t.name}：{note or '空文件'}")
            continue
        corpus = _collect_corpus(args.corpus, exclude=t)
        style = analyze_style(text)
        sim = check_similarity(text, corpus, shingle=args.shingle)
        dup = internal_duplicates(text)
        sugg = suggestions_for(style, sim, dup)
        rw = None
        after = None
        if args.rewrite:
            rw = rewrite_text(text)
            after = score_text(rw["text"])
        cmd = "lingshu orig " + " ".join(sys.argv[1:]) if sys.argv else "lingshu orig check"
        out = out_root if len(targets) == 1 else out_root / t.stem
        files = write_reports(out, doc_name=t.name, text=text, style=style, sim=sim, dup=dup,
                              suggestions=sugg, rewrite=rw, after_style=after, command=cmd)
        s = _summary(t.name, style, sim, dup, rw)
        s["outputs"] = files
        summaries.append(s)

        print(f"\n{'=' * 60}")
        print(f"原创性自查｜{t.name}")
        print(f"{'=' * 60}")
        print(f"  字数 {s['chars']}｜句 {s['n_sentences']}｜段 {s['n_paragraphs']}")
        print(f"  风格风险分 {s['style_score']}（{s['band']}，置信度 {s['confidence']}）")
        print(f"  模板词命中 {s['template_hits']} 处｜高风险段落 {s['risky_paragraphs']} 段")
        if sim.get("has_corpus"):
            print(f"  查重自查（{sim['shingle']} 字口径）重复率 {sim['match_ratio'] * 100:.2f}%"
                  f"（{sim['matched_chars']}/{sim['total_norm_chars']} 字），最长重合 {s['longest_match']} 字")
        else:
            print("  查重自查：未提供 --corpus 语料，仅做文内重复检测")
        print(f"  文内重复句 {s['n_duplicate_sentences']} 句")
        if rw:
            print(f"  自动改写 {rw['n_changes']} 处｜守恒校验 {'通过' if rw['protected']['preserved'] else '未通过'}"
                  f"｜改写后风险分 {after['score']}")
        print(f"  报告：{files.get('html')}")
        print(f"        {files.get('md')}")
        if rw:
            print(f"  修订稿：{files.get('rewrite_docx') or files.get('rewrite_md')}")
        print(f"  声明：{style['disclaimer']}")

    if args.json:
        print(json.dumps(summaries, ensure_ascii=False, indent=2))
    return 0


def cmd_rewrite(args) -> int:
    ns = type("A", (), vars(args).copy())()
    ns.rewrite = True
    return cmd_check(ns)
