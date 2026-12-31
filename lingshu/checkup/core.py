"""投稿前总检（checkup）：把论文素材包、参考文献核验与可选的数字溯源汇成一张终检清单。

总检只做两件事：核对「该有的东西在不在」，以及「已有的核验结果有没有红线」；
不重新计算数据、不代替导师/审稿人、不修改素材包里的任何文件。
"""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..config import VERSION

GROUPS = {
    "pack": "论文素材包完整性",
    "refs": "参考文献核验",
    "numbers": "数字与表述溯源（np audit）",
    "papercheck": "论文内部一致性（papercheck）",
}
STATUS_CN = {"PASS": "通过", "WARN": "警告", "FAIL": "不通过", "INFO": "提示", "SKIP": "未做"}
STATUS_ORDER = ("FAIL", "WARN", "PASS", "INFO", "SKIP")


def _item(group: str, title: str, status: str, detail: str, evidence: Any = "") -> Dict[str, Any]:
    return {"group": group, "group_cn": GROUPS.get(group, group), "title": title, "status": status,
            "status_cn": STATUS_CN.get(status, status), "detail": detail, "evidence": str(evidence or "")}


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            return [dict(r) for r in csv.DictReader(fh)]
    except Exception:
        return []


def _check_pack(ms: Path, manifest: Optional[Dict[str, Any]], items: List[Dict[str, Any]]) -> None:
    if manifest is None:
        items.append(_item("pack", "论文素材包清单 manifest.json", "FAIL",
                           "未找到或无法解析 manifest.json：请先运行 lingshu manuscript（或 study 自动生成素材包）", ms / "manifest.json"))
        return
    items.append(_item("pack", "论文素材包清单 manifest.json", "PASS",
                       f"版本 {manifest.get('version', '?')}，生成于 {manifest.get('generated_at', '?')}", ms / "manifest.json"))
    outs = manifest.get("outputs") or {}
    md = Path(outs.get("markdown") or (ms / "论文素材包.md"))
    if md.exists() and md.stat().st_size > 0:
        items.append(_item("pack", "论文素材包（Markdown）", "PASS",
                           f"存在，{len(md.read_text('utf-8', errors='ignore'))} 字符", md))
    else:
        items.append(_item("pack", "论文素材包（Markdown）", "FAIL", "论文素材包.md 不存在或为空", md))
    docx = Path(outs.get("docx") or (ms / "论文素材包.docx"))
    if docx.exists():
        items.append(_item("pack", "论文素材包（Word）", "PASS", "存在，可直接编辑", docx))
    else:
        items.append(_item("pack", "论文素材包（Word）", "WARN",
                           "论文素材包.docx 未生成（可能缺少 python-docx）；请重新运行 manuscript 生成 Word 版", docx))
    wp = Path(outs.get("writing_pack_md") or (ms / "写作工作包.md"))
    if wp.exists() and wp.stat().st_size > 0:
        items.append(_item("pack", "写作工作包（规则 + 大纲 + 例文结构）", "PASS", "存在", wp))
    else:
        items.append(_item("pack", "写作工作包（规则 + 大纲 + 例文结构）", "WARN", "写作工作包.md 不存在", wp))

    facts = Path(outs.get("facts_csv") or (ms / "事实台账.csv"))
    f_rows = _read_csv_rows(facts)
    if f_rows:
        items.append(_item("pack", "事实台账（数字来源）", "PASS", f"{len(f_rows)} 条事实（n_facts={manifest.get('n_facts', len(f_rows))}）", facts))
    else:
        items.append(_item("pack", "事实台账（数字来源）", "FAIL", "事实台账.csv 缺失或为空：正文里的数字没有可回溯来源", facts))

    mat = Path(outs.get("materials_csv") or (ms / "用户材料登记.csv"))
    m_rows = _read_csv_rows(mat)
    inp = manifest.get("inputs") or {}
    provided = bool(inp.get("outline") or inp.get("examples") or inp.get("target_journal"))
    if m_rows:
        items.append(_item("pack", "用户材料登记", "PASS", f"{len(m_rows)} 份用户材料已登记", mat))
    elif provided:
        items.append(_item("pack", "用户材料登记", "WARN",
                           "提供了大纲/例文/期刊要求，但登记表为空：请确认材料文件是否被读取", mat))
    else:
        items.append(_item("pack", "用户材料登记", "INFO",
                           "未提供大纲/例文/期刊要求（素材包按默认 IMRaD 提示；作者可补 --outline/--examples）", mat))

    claim = Path(outs.get("claim_map_template_csv") or (ms / "事实引文对照表模板.csv"))
    c_rows = _read_csv_rows(claim)
    if not claim.exists():
        items.append(_item("pack", "事实引文对照表", "WARN", "事实引文对照表模板.csv 不存在", claim))
    elif not c_rows:
        items.append(_item("pack", "事实引文对照表", "WARN",
                           "尚未填写：写正文时请逐句登记「草稿句子 → fact_id → 文献 ref_id → 是否核对原文」", claim))
    else:
        unchecked = sum(1 for r in c_rows
                        if str(r.get("是否已核对原文") or "").strip() not in ("是", "已核对", "yes", "YES", "Y", "true", "True", "1"))
        if unchecked:
            items.append(_item("pack", "事实引文对照表", "WARN", f"已填 {len(c_rows)} 句，其中 {unchecked} 句「是否已核对原文」未标为是", claim))
        else:
            items.append(_item("pack", "事实引文对照表", "PASS", f"已填 {len(c_rows)} 句，且均标记已核对原文", claim))

    nf, nt = int(manifest.get("n_figures") or 0), int(manifest.get("n_tables") or 0)
    fig_dir, tbl_dir = ms / "figures", ms / "tables"
    n_fig_files = len([p for p in fig_dir.iterdir() if p.is_file() and p.suffix.lower() in (".png", ".pdf")]) if fig_dir.exists() else 0
    n_tbl_files = len([p for p in tbl_dir.iterdir() if p.is_file() and p.suffix.lower() in (".csv", ".xlsx")]) if tbl_dir.exists() else 0
    if n_fig_files >= nf:
        items.append(_item("pack", "图表副本齐全", "PASS", f"素材包登记 {nf} 张图 / {nt} 个表；figures/ 内 {n_fig_files} 个文件，tables/ 内 {n_tbl_files} 个文件",
                           fig_dir if fig_dir.exists() else tbl_dir))
    else:
        items.append(_item("pack", "图表副本齐全", "WARN", f"素材包登记 {nf} 张图，但 figures/ 只有 {n_fig_files} 个文件", fig_dir))


def _check_refs(ms: Path, refs_dir: Optional[Path], items: List[Dict[str, Any]]) -> None:
    rdir = Path(refs_dir) if refs_dir else (ms / "refs")
    rman_path = rdir / "refs_manifest.json"
    rman: Optional[Dict[str, Any]] = None
    if rman_path.exists():
        try:
            rman = json.loads(rman_path.read_text("utf-8"))
        except Exception:
            rman = None
    if rman is None:
        items.append(_item("refs", "参考文献核验（refs）", "WARN",
                           "未找到 refs/refs_manifest.json：本次素材包未附参考文献核验；请在 manuscript/study 加 --refs 重新生成，或单独运行 lingshu refs check",
                           rman_path))
    else:
        s = rman.get("summary") or {}
        c = s.get("counts") or {}
        n = int(s.get("n_refs", rman.get("n_refs", 0)) or 0)
        blocking = sum(int(c.get(k, 0) or 0) for k in ("mismatch", "doi_not_found", "not_found", "missing_title"))
        warning = sum(int(c.get(k, 0) or 0) for k in ("probable", "network_error", "not_checked_offline"))
        detail = (f"共 {n} 条：已核实 {c.get('verified', 0)}、疑似吻合 {c.get('probable', 0)}、DOI 不符 {c.get('mismatch', 0)}、"
                  f"DOI 查无此号 {c.get('doi_not_found', 0)}、未检索到 {c.get('not_found', 0)}、缺标题 {c.get('missing_title', 0)}、"
                  f"网络失败 {c.get('network_error', 0)}、离线未核验 {c.get('not_checked_offline', 0)}")
        if blocking:
            items.append(_item("refs", "参考文献逐条核验", "FAIL",
                               detail + f"；有 {blocking} 条需作者处理（逐条见 refs/refs报告.docx，不得原样投稿）", rman_path))
        elif warning:
            items.append(_item("refs", "参考文献逐条核验", "WARN",
                               detail + f"；有 {warning} 条未完全核实，需人工复核或联网复跑", rman_path))
        else:
            items.append(_item("refs", "参考文献逐条核验", "PASS", detail + "；全部已核实", rman_path))
        cc = rman.get("citation_check")
        if cc:
            nl = cc.get("cited_not_listed") or []
            nc = cc.get("listed_not_cited") or []
            if nl:
                items.append(_item("refs", "文内引用编号核对", "FAIL",
                                   f"正文引用了但文献表中没有的编号：{nl}（共 {cc.get('n_citation_marks', 0)} 处引用标记）", rman_path))
            elif nc:
                items.append(_item("refs", "文内引用编号核对", "WARN",
                                   f"文献表中有但正文未引用的编号：{nc}（共 {cc.get('n_citation_marks', 0)} 处引用标记）", rman_path))
            else:
                items.append(_item("refs", "文内引用编号核对", "PASS",
                                   f"正文 {cc.get('n_citation_marks', 0)} 处引用标记与文献表一致", rman_path))
        else:
            items.append(_item("refs", "文内引用编号核对", "INFO",
                               "本次参考文献核验未记录文内引用核对（未提供正文文件，或报告由旧版本生成）", rman_path))

    rc = ms / "文献核验清单.csv"
    rows = _read_csv_rows(rc)
    if not rc.exists():
        items.append(_item("refs", "文献核验清单.csv", "FAIL", "文献核验清单.csv 不存在", rc))
        return
    u_rows = [r for r in rows if str(r.get("ref_id") or "").startswith("U")]
    r_rows = [r for r in rows if str(r.get("ref_id") or "").startswith("R")]
    if u_rows:
        ok = sum(1 for r in u_rows if "[verified]" in str(r.get("verification_status") or ""))
        if ok == len(u_rows):
            items.append(_item("refs", "文献核验清单（用户文献 U 行）", "PASS", f"{len(u_rows)} 条用户文献全部 verified", rc))
        else:
            items.append(_item("refs", "文献核验清单（用户文献 U 行）", "WARN",
                               f"{len(u_rows)} 条用户文献中 {ok} 条已核实，其余需按核验状态逐条处理", rc))
    else:
        items.append(_item("refs", "文献核验清单（用户文献 U 行）", "INFO", "清单中暂无用户文献行（未随素材包提供参考文献）", rc))
    if r_rows:
        items.append(_item("refs", "文献核验清单（内置方法学引用 R 行）", "INFO",
                           f"{len(r_rows)} 条内置方法学引用：工具不代查，需作者按原文与目标期刊格式核对后再引用", rc))


def _check_numbers(np_dir: Optional[str], paper: Optional[str], out: Path,
                   items: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not np_dir:
        items.append(_item("numbers", "数字与表述溯源", "SKIP",
                           "未提供 --np 结果目录：本次未做草稿数字/基因/通路/成分逐条溯源", ""))
        return None
    if not paper:
        items.append(_item("numbers", "数字与表述溯源", "WARN",
                           "提供了 --np 但未提供 --paper 草稿文件，无法逐句核对（加 --paper 论文.docx 即可）", np_dir))
        return None
    from ..np.audit import run_audit
    aout = out / "np_audit"
    try:
        res = run_audit(np_dir, paper, aout)
    except BaseException as exc:  # noqa: BLE001
        items.append(_item("numbers", "数字与表述溯源", "FAIL", f"数字溯源执行失败：{exc}", np_dir))
        return None
    detail = (f"{res['grade']} 级：可溯源 {res['n_green']}／待核 {res['n_yellow']}／红线 {res['n_red']}／豁免 {res['n_exempt']}，"
              f"可溯源率 {res['rate']:.1%}（明细见 np_audit/论文核验明细.csv）")
    if res["n_red"] > 0:
        items.append(_item("numbers", "数字与表述溯源", "FAIL", "存在红线：" + detail, res.get("report", "")))
    elif res["n_yellow"] > 0 or res["rate"] < 0.95:
        items.append(_item("numbers", "数字与表述溯源", "WARN",
                           "有待核项或可溯源率 < 95%：" + detail, res.get("report", "")))
    else:
        items.append(_item("numbers", "数字与表述溯源", "PASS", detail, res.get("report", "")))
    return res


def _check_papercheck(paper: Optional[str | Path], out: Path, items: List[Dict[str, Any]],
                      enabled: bool) -> Optional[Dict[str, Any]]:
    """把 lingshu papercheck（论文内部一致性）纳入总检清单。"""
    if not enabled:
        items.append(_item("papercheck", "论文反向核查（papercheck）", "SKIP",
                           "未开启：提供 --paper 草稿时默认自动做论文反向核查；也可显式加 --papercheck", ""))
        return None
    if not paper:
        items.append(_item("papercheck", "论文反向核查（papercheck）", "FAIL",
                           "--papercheck 需要同时提供 --paper（待投稿草稿 .docx/.md/.txt/.pdf）", ""))
        return None
    p = Path(paper)
    if not p.exists():
        items.append(_item("papercheck", "论文反向核查（papercheck）", "FAIL", f"草稿文件不存在：{p}", p))
        return None
    try:
        from ..papercheck import run_papercheck
        res = run_papercheck(p, out_dir=out / "反向核查", docx=False)
    except Exception as exc:  # noqa: BLE001
        items.append(_item("papercheck", "论文反向核查（papercheck）", "FAIL",
                           f"核查失败：{type(exc).__name__}: {exc}", p))
        return None
    c = res["counts"]
    detail = (f"{res['score']} 分 / 等级 {res['grade']}｜高 {c['高']} · 中 {c['中']} · 低 {c['低']}｜"
              f"字数 {res['chars']}、表格 {res['n_tables']}")
    status = "FAIL" if c["高"] else ("WARN" if c["中"] else "PASS")
    items.append(_item("papercheck", "论文内部一致性总评", status, detail,
                       res["files"].get("html") or res["files"].get("md") or ""))
    # 每条“高”级矛盾单列出来，便于按项修改（最多 10 条，其余在报告里）
    highs = [f for f in res["findings"] if f["level"] == "高"]
    for f in highs[:10]:
        items.append(_item("papercheck", f"{f['rule']}：{f['title']}", "FAIL",
                           f["detail"] + (f"（{f['location']}）" if f.get("location") else ""),
                           f.get("evidence", "")))
    if len(highs) > 10:
        items.append(_item("papercheck", "其余高级问题", "WARN",
                           f"另有 {len(highs) - 10} 条“高”级问题，见反向核查报告", res["files"].get("html") or ""))
    mids = [f for f in res["findings"] if f["level"] == "中"]
    for f in mids[:5]:
        items.append(_item("papercheck", f"{f['rule']}：{f['title']}", "WARN", f["detail"], f.get("evidence", "")))
    if len(mids) > 5:
        items.append(_item("papercheck", "其余中级问题", "INFO",
                           f"另有 {len(mids) - 5} 条“中”级问题，见反向核查报告", res["files"].get("html") or ""))
    lows = [f for f in res["findings"] if f["level"] == "低"]
    if lows:
        items.append(_item("papercheck", "表述/规范问题", "INFO",
                           f"{len(lows)} 条（错别字、术语不统一等），见反向核查报告", ""))
    return res


def run_checkup(manuscript: str | Path, np_dir: Optional[str | Path] = None, paper: Optional[str | Path] = None,
                out_dir: Optional[str | Path] = None, refs_dir: Optional[str | Path] = None,
                papercheck: Optional[bool] = None) -> Dict[str, Any]:
    """投稿前总检。

    papercheck=None（默认）表示「提供 --paper 草稿时自动做论文反向核查」；显式 False 可关闭。
    """
    if papercheck is None:
        papercheck = paper is not None
    ms = Path(manuscript)
    if not ms.exists():
        raise FileNotFoundError(f"素材包目录不存在：{ms}")
    out = Path(out_dir) if out_dir else (ms / "终检")
    out.mkdir(parents=True, exist_ok=True)
    manifest: Optional[Dict[str, Any]] = None
    mp = ms / "manifest.json"
    if mp.exists():
        try:
            manifest = json.loads(mp.read_text("utf-8"))
        except Exception:
            manifest = None
    items: List[Dict[str, Any]] = []
    _check_pack(ms, manifest, items)
    _check_refs(ms, Path(refs_dir) if refs_dir else None, items)
    numbers_res = _check_numbers(str(np_dir) if np_dir else None, str(paper) if paper else None, out, items)
    pc_res = _check_papercheck(str(paper) if paper else None, out, items, bool(papercheck))

    counts = {k: sum(1 for it in items if it["status"] == k) for k in ("PASS", "WARN", "FAIL", "INFO", "SKIP")}
    if counts["FAIL"]:
        verdict, grade = "不通过（存在硬性阻断项）", "C"
    elif counts["WARN"]:
        verdict, grade = "有条件通过（需处理警告项）", "B"
    else:
        verdict, grade = "通过", "A"
    run: Dict[str, Any] = {
        "ok": counts["FAIL"] == 0,
        "verdict": verdict,
        "grade": grade,
        "counts": counts,
        "items": items,
        "n_blocking": counts["FAIL"],
        "n_warning": counts["WARN"],
        "meta": {"version": VERSION, "generated_at": datetime.now().isoformat(timespec="seconds"),
                 "manuscript": str(ms), "np": str(np_dir) if np_dir else None,
                 "paper": str(paper) if paper else None, "refs_dir": str(refs_dir) if refs_dir else str(ms / "refs"),
                 "papercheck": bool(papercheck)},
        "numbers_audit": ({k: numbers_res.get(k) for k in ("grade", "rate", "n_green", "n_yellow", "n_red", "n_exempt", "report", "detail")}
                          if numbers_res else None),
        "papercheck": ({k: pc_res.get(k) for k in ("score", "grade", "counts", "verdict", "files")}
                       if pc_res else None),
    }
    from .report import save_all
    files = save_all(run, out)
    run["files"] = files
    return run
