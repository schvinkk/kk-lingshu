"""参考文献核验（Crossref REST API，无需密钥）。

规则：
  - 只做「核验」不做「补写」：找不到就报 not_found，绝不替作者编一个 DOI；
  - 有 DOI 先按 DOI 查（Crossref /works/{doi}），无 DOI 用 query.bibliographic 检索（rows=5，按官方建议不堆筛选参数）；
  - 判定只看可复核的量：标题相似度（归一化编辑相似度）、年份差、期刊相似度；
  - 网络不可用时返回 network_error / not_checked_offline，不假装核验过。
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from .parse import DOI_RE, clean_text, has_cjk, title_similarity

CROSSREF_API = "https://api.crossref.org/works"
VERIFY_RULES = {
    "verified": "标题相似度 ≥ 0.85 且年份一致（或缺年份）；DOI 命中且标题一致",
    "probable": "标题相似度 0.70–0.85，或年份相差 1 年内，需人工复核",
    "mismatch": "给出的 DOI 指向的文献与标题明显不符（< 0.60）",
    "not_found": "Crossref 未检索到相近条目（中文/非英文期刊可能未被 Crossref 收录，需改用 CNKI/万方核对）",
    "doi_not_found": "给出的 DOI 在 Crossref 查无此号，但按标题检索到了相近记录（DOI 可能写错）",
    "network_error": "网络请求失败，未能完成核验（不视为通过）",
    "not_checked_offline": "离线模式，仅做结构检查，未联网核验",
    "missing_title": "条目缺少标题，无法核验",
}
STATUS_ORDER = ["verified", "probable", "mismatch", "doi_not_found", "not_found", "missing_title",
                "network_error", "not_checked_offline"]
STATUS_CN = {
    "verified": "已核实", "probable": "疑似吻合（需人工复核）", "mismatch": "DOI 与标题不符",
    "doi_not_found": "DOI 查无此号（疑似写错）", "not_found": "未检索到", "missing_title": "缺标题",
    "network_error": "网络失败未核验", "not_checked_offline": "离线未核验",
}


class NetworkError(RuntimeError):
    pass


def _http_get_json(url: str, timeout: int = 20) -> Dict[str, Any]:
    """唯一的网络出口：GET JSON。返回 dict；HTTP 404 返回 {}；其他失败抛 NetworkError。"""
    req = urllib.request.Request(url, headers={"User-Agent": "lingshu-refs/1.0 (reference verification; https://github.com/schvinkk/kk-lingshu)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="ignore"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {}
        raise NetworkError(f"HTTP {e.code}") from e
    except Exception as e:  # noqa: BLE001
        raise NetworkError(f"{type(e).__name__}: {e}") from e


def _norm_candidate(item: Dict[str, Any]) -> Dict[str, Any]:
    msg = item.get("message", item) if isinstance(item, dict) else {}
    titles = msg.get("title") or []
    authors = []
    for a in (msg.get("author") or [])[:6]:
        nm = " ".join([str(a.get("family", "")).strip(), str(a.get("given", "")).strip()]).strip()
        if nm:
            authors.append(nm)
    issued = (msg.get("issued") or {}).get("date-parts") or [[None]]
    year = str(issued[0][0]) if issued and issued[0] and issued[0][0] else ""
    container = msg.get("container-title") or []
    return {
        "doi": str(msg.get("DOI", "") or "").lower(),
        "title": clean_text(titles[0]) if titles else "",
        "authors": "; ".join(authors),
        "year": year,
        "journal": clean_text(container[0]) if container else "",
        "volume": str(msg.get("volume", "") or ""),
        "pages": str(msg.get("page", "") or ""),
        "type": str(msg.get("type", "") or ""),
    }


def _mailto_qs(mailto: str) -> str:
    return f"&mailto={urllib.parse.quote(mailto)}" if mailto else ""


def search_crossref(query: str, mailto: str = "", rows: int = 5) -> List[Dict[str, Any]]:
    """query.bibliographic 检索，返回候选列表（按 Crossref score 降序）。"""
    url = f"{CROSSREF_API}?query.bibliographic={urllib.parse.quote(query)}&rows={int(rows)}{_mailto_qs(mailto)}"
    data = _http_get_json(url)
    items = ((data or {}).get("message") or {}).get("items") or []
    return [_norm_candidate(it) for it in items]


def lookup_doi(doi: str, mailto: str = "") -> Optional[Dict[str, Any]]:
    doi = str(doi or "").strip().lower()
    if not doi:
        return None
    url = f"{CROSSREF_API}/{urllib.parse.quote(doi)}{('?mailto=' + urllib.parse.quote(mailto)) if mailto else ''}"
    data = _http_get_json(url)
    if not data or "message" not in data:
        return None
    return _norm_candidate(data)


def _compare_fields(ref: Dict[str, Any], cand: Dict[str, Any]) -> Dict[str, Any]:
    sim = title_similarity(ref.get("title", ""), cand.get("title", ""))
    y_ref, y_cand = str(ref.get("year", "")).strip(), str(cand.get("year", "")).strip()
    year_diff: Optional[int] = None
    year_ok: Optional[bool] = None
    if y_ref.isdigit() and y_cand.isdigit():
        year_diff = abs(int(y_ref) - int(y_cand))
        year_ok = year_diff <= 1
    journal_sim: Optional[float] = None
    if ref.get("journal") and cand.get("journal"):
        journal_sim = title_similarity(ref["journal"], cand["journal"])
    issues: List[str] = []
    if sim < 0.85:
        issues.append(f"标题相似度仅 {sim:.2f}（原文：{ref.get('title', '')[:60]} / 命中：{cand.get('title', '')[:60]}）")
    if year_ok is False:
        issues.append(f"年份不一致：原条目 {y_ref}，Crossref {y_cand}")
    if journal_sim is not None and journal_sim < 0.55:
        issues.append(f"期刊名相似度低（{journal_sim:.2f}）：原「{ref.get('journal')}」vs Crossref「{cand.get('journal')}」")
    return {"title_similarity": sim, "year_match": year_ok, "year_diff": year_diff,
            "journal_similarity": journal_sim, "issues": issues}


def verify_ref(ref: Dict[str, Any], *, mailto: str = "", rows: int = 5, offline: bool = False) -> Dict[str, Any]:
    out: Dict[str, Any] = {"index": ref.get("index") or ref.get("seq"), "raw": ref.get("raw", ""),
                           "title": ref.get("title", ""), "authors": ref.get("authors", ""),
                           "journal": ref.get("journal", ""), "year": ref.get("year", ""),
                           "doi": ref.get("doi", ""), "status": "missing_title",
                           "status_cn": STATUS_CN["missing_title"], "best_match": None,
                           "title_similarity": None, "year_match": None, "journal_similarity": None,
                           "issues": [], "suggested_doi": "", "checked_by": "none", "note": ""}
    if offline:
        out.update(status="not_checked_offline", status_cn=STATUS_CN["not_checked_offline"],
                   note="离线模式：仅做结构检查（缺标题/缺 DOI/缺年份等），未联网核验")
        if not ref.get("title"):
            out.update(status="missing_title", status_cn=STATUS_CN["missing_title"])
        return out
    if not ref.get("title"):
        if ref.get("doi"):
            # 只有 DOI 时按 DOI 查并回填标题（不编造，仅转录 Crossref）
            try:
                cand = lookup_doi(ref["doi"], mailto)
            except NetworkError as e:
                out.update(status="network_error", status_cn=STATUS_CN["network_error"], note=str(e))
                return out
            if cand:
                out.update(status="verified", status_cn=STATUS_CN["verified"], best_match=cand,
                           suggested_doi=cand["doi"], checked_by="crossref_doi", title=cand["title"],
                           note="原条目未写标题，按 DOI 从 Crossref 取回并核实")
            else:
                out.update(status="doi_not_found", status_cn=STATUS_CN["doi_not_found"], checked_by="crossref_doi",
                           note="给出的 DOI 在 Crossref 查无此号")
            return out
        out["note"] = "条目缺标题，无法核验"
        return out

    out["checked_by"] = "crossref"
    doi = str(ref.get("doi") or "").strip().lower()
    try:
        if doi:
            cand = lookup_doi(doi, mailto)
            if cand:
                out["best_match"] = cand
                cmp_ = _compare_fields(ref, cand)
                out.update(title_similarity=cmp_["title_similarity"], year_match=cmp_["year_match"],
                           journal_similarity=cmp_["journal_similarity"], issues=list(cmp_["issues"]))
                sim = cmp_["title_similarity"]
                if sim >= 0.85:
                    status = "verified"
                elif sim >= 0.60:
                    status = "probable"
                else:
                    status = "mismatch"
                out.update(status=status, status_cn=STATUS_CN[status], suggested_doi=cand["doi"], checked_by="crossref_doi")
                if status != "verified":
                    out["note"] = "DOI 命中但需人工复核" if status == "probable" else "DOI 指向的文献与所给标题不符"
                return out
            # DOI 查无此号 → 尝试按标题检索
            q = " ".join(x for x in (ref.get("title", ""), ref.get("authors", "").split(";")[0], ref.get("year", "")) if x).strip()
            cands = search_crossref(q, mailto, rows)
            if not cands:
                out.update(status="doi_not_found", status_cn=STATUS_CN["doi_not_found"], checked_by="crossref_doi",
                           note="DOI 查无此号，且按标题检索无结果")
                return out
            best = max(cands, key=lambda c: title_similarity(ref.get("title", ""), c.get("title", "")))
            cmp_ = _compare_fields(ref, best)
            out["best_match"] = best
            out.update(title_similarity=cmp_["title_similarity"], year_match=cmp_["year_match"],
                       journal_similarity=cmp_["journal_similarity"], issues=list(cmp_["issues"]),
                       suggested_doi=best["doi"], checked_by="crossref_doi")
            if cmp_["title_similarity"] >= 0.85 and cmp_["year_match"] is not False:
                out.update(status="doi_not_found", status_cn=STATUS_CN["doi_not_found"],
                           note=f"疑似 DOI 写错：按标题命中的记录 DOI 为 {best['doi']}，请核对")
            else:
                sim = cmp_["title_similarity"]
                status = "probable" if sim >= 0.70 else "not_found"
                out.update(status=status, status_cn=STATUS_CN[status], note="DOI 查无此号，标题检索亦未找到高相似记录")
            return out

        # 无 DOI：按标题 + 第一作者 + 年份检索
        q = " ".join(x for x in (ref.get("title", ""), ref.get("authors", "").split(";")[0], ref.get("year", "")) if x).strip()
        cands = search_crossref(q, mailto, rows)
        if not cands:
            out.update(status="not_found", status_cn=STATUS_CN["not_found"],
                       note="Crossref 无结果；中文文献数据库（CNKI/万方/维普）收录的条目可能查不到，请到对应数据库人工核对")
            return out
        best = max(cands, key=lambda c: title_similarity(ref.get("title", ""), c.get("title", "")))
        cmp_ = _compare_fields(ref, best)
        out["best_match"] = best
        out.update(title_similarity=cmp_["title_similarity"], year_match=cmp_["year_match"],
                   journal_similarity=cmp_["journal_similarity"], issues=list(cmp_["issues"]),
                   suggested_doi=best["doi"])
        sim = cmp_["title_similarity"]
        if sim >= 0.85 and cmp_["year_match"] is not False:
            status = "verified"
            out["note"] = f"原条目未给 DOI，Crossref 命中记录 DOI：{best['doi']}（建议补上）"
        elif sim >= 0.70:
            status = "probable"
            out["note"] = "标题相近，请人工复核作者/年份/期刊"
        else:
            status = "not_found"
            out["note"] = "Crossref 未检索到足够相近的条目（中文文献请到 CNKI/万方/维普核对）"
        out.update(status=status, status_cn=STATUS_CN[status])
        return out
    except NetworkError as e:
        out.update(status="network_error", status_cn=STATUS_CN["network_error"], note=str(e))
        # 保留已填的匹配信息（若有）
        return out


def verify_all(refs: List[Dict[str, Any]], *, mailto: str = "", rows: int = 5, offline: bool = False,
               pause: float = 0.4, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    todo = refs if not limit else refs[:limit]
    for i, r in enumerate(todo):
        res = verify_ref(r, mailto=mailto, rows=rows, offline=offline)
        results.append(res)
        if not offline and i < len(todo) - 1 and pause > 0 and res["status"] not in ("missing_title",):
            time.sleep(pause)
    if limit and len(refs) > limit:
        for r in refs[limit:]:
            results.append({"index": r.get("index") or r.get("seq"), "raw": r.get("raw", ""), "title": r.get("title", ""),
                            "authors": r.get("authors", ""), "journal": r.get("journal", ""), "year": r.get("year", ""),
                            "doi": r.get("doi", ""), "status": "not_checked_offline", "status_cn": "超出本次核验上限，未核验",
                            "best_match": None, "title_similarity": None, "year_match": None, "journal_similarity": None,
                            "issues": [], "suggested_doi": "", "checked_by": "none", "note": f"--limit {limit} 限制"})
    return results
