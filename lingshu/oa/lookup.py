"""开放获取（OA）全文定位：OpenAlex + Europe PMC，全部为免费公开 API、无需密钥。

目标：在不绕过任何付费墙/不下载盗版的前提下，告诉研究者“这篇文献有没有作者/出版社合法公开的免费全文、在哪”。
规则：
  - 有 DOI 先用 DOI 精确查 OpenAlex；无 DOI 用标题检索（相似度≥0.85 才采信，否则标 not_matched）；
  - OpenAlex 未给出免费全文时，再用 Europe PMC（生物医学/中医药英文文献常被 PMC 收录）兜底；
  - 只输出公开接口实际返回的链接；查不到就写“未发现免费全文”，绝不编造链接。
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..config import VERSION, cache_dir
from ..refs.parse import parse_references, title_similarity

OPENALEX_WORKS = "https://api.openalex.org/works"
EUROPEPMC_SEARCH = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
SEMANTIC_SEARCH = "https://api.semanticscholar.org/graph/v1/paper"
UA = f"lingshu-oa/{VERSION} (open-access full text locating; https://github.com/schvinkk/kk-lingshu)"

OA_STATUS_CN = {
    "gold": "金色 OA（出版社完全免费开放）",
    "green": "绿色 OA（仓储/预印本/机构库有免费全文）",
    "hybrid": "混合 OA（期刊订阅，但本文开放）",
    "bronze": "青铜 OA（出版社页面可免费读，但无明确开放许可）",
    "diamond": "钻石 OA（免费读、免费发）",
    "closed": "未发现免费全文（闭源）",
    "not_matched": "未匹配到文献记录",
    "error": "查询失败（网络/接口错误，未核实）",
}


# 未发现合法免费全文时的“正规获取途径”（非 OA 兜底，全部为公开公益/机构渠道）
RETRIEVAL_GUIDES = [
    {"channel": "机构订阅（首选）", "url": "",
     "how": "通过学校/医院图书馆的校园网或远程访问（VPN）使用已订购的知网、万方、维普、ScienceDirect、Web of Science 等数据库",
     "note": "多数高校与三甲医院已购买中文数据库；远程入口以本校图书馆说明为准"},
    {"channel": "国家科技图书文献中心 NSTL", "url": "https://www.nstl.gov.cn",
     "how": "注册后按篇申请文献传递（可能按页收取成本费）",
     "note": "国家级科技文献平台；网址与收费标准以官网为准"},
    {"channel": "国家哲学社会科学文献中心", "url": "https://www.ncpssd.org",
     "how": "免费注册后检索并在线阅读/下载人文社科类中文期刊论文",
     "note": "公益免费平台；收录范围以官网为准"},
    {"channel": "馆际互借 / 文献传递（CALIS、CASHL）", "url": "",
     "how": "向本校图书馆馆际互借处提交申请，由合作馆提供文献传递",
     "note": "CALIS 面向高校系统，CASHL 面向人文社科；入口与费用以本校图书馆为准"},
    {"channel": "ChinaXiv 预印本平台", "url": "http://www.chinaxiv.org",
     "how": "检索作者是否上传过预印本或接受稿",
     "note": "中国科学院科技论文预发布平台；仅有作者主动上传的版本"},
    {"channel": "联系通讯作者", "url": "",
     "how": "用机构邮箱礼貌写信索取作者接受稿（accepted manuscript），注明论文标题、DOI 与用途",
     "note": "多数作者愿在合规范围内分享；不得用于商业传播或二次分发"},
]


def _get_json(url: str, timeout: int = 20) -> Dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="ignore"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {}
        raise RuntimeError(f"HTTP {e.code}") from e
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"{type(e).__name__}: {e}") from e


def _mailto(mailto: str) -> str:
    return f"&mailto={urllib.parse.quote(mailto)}" if mailto else ""


def _norm_openalex(w: Dict[str, Any]) -> Dict[str, Any]:
    oa = w.get("open_access") or {}
    best = w.get("best_oa_location") or {}
    locs = w.get("locations") or []
    pdf = best.get("pdf_url") or ""
    landing = best.get("landing_page_url") or oa.get("oa_url") or ""
    license_ = best.get("license") or ""
    version = best.get("version") or ""
    src = (best.get("source") or {}).get("display_name") or ""
    # 兜底：从 locations 里找带 pdf 的
    if not pdf:
        for loc in locs:
            if loc.get("pdf_url"):
                pdf = loc.get("pdf_url") or ""
                landing = landing or loc.get("landing_page_url") or ""
                license_ = license_ or loc.get("license") or ""
                src = src or (loc.get("source") or {}).get("display_name") or ""
                break
    status = str(oa.get("oa_status") or "").lower() or ("closed" if oa.get("is_oa") is False else "")
    if oa.get("is_oa") and status not in OA_STATUS_CN:
        status = "green" if "repository" in str(locs).lower() else "gold"
    return {
        "matched_title": w.get("display_name") or w.get("title") or "",
        "doi": str(w.get("doi") or "").replace("https://doi.org/", "").lower(),
        "year": str(w.get("publication_year") or ""),
        "venue": ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or "",
        "is_oa": bool(oa.get("is_oa")),
        "oa_status": status or "closed",
        "best_url": pdf or oa.get("oa_url") or landing,
        "pdf_url": pdf,
        "landing_url": landing,
        "license": license_,
        "version": version,
        "source_venue": src,
        "source": "OpenAlex",
    }


def lookup_openalex(doi: str = "", title: str = "", mailto: str = "") -> Optional[Dict[str, Any]]:
    doi = str(doi or "").strip().lower()
    if doi:
        url = f"{OPENALEX_WORKS}/https://doi.org/{urllib.parse.quote(doi, safe='/:')}?{_mailto(mailto).lstrip('&')}"
        data = _get_json(url)
        if data and (data.get("id") or data.get("display_name")):
            return _norm_openalex(data)
    title = str(title or "").strip()
    if not title:
        return None
    url = f"{OPENALEX_WORKS}?search={urllib.parse.quote(title)}&per-page=3{_mailto(mailto)}"
    data = _get_json(url)
    for w in (data or {}).get("results") or []:
        sim = title_similarity(title, w.get("display_name") or w.get("title") or "")
        if sim >= 0.85:
            out = _norm_openalex(w)
            out["title_similarity"] = round(sim, 3)
            return out
    return None


def lookup_europepmc(doi: str = "", title: str = "", mailto: str = "") -> Optional[Dict[str, Any]]:
    q = f'DOI:"{doi}"' if doi else f'TITLE:"{title}"'
    url = f"{EUROPEPMC_SEARCH}?query={urllib.parse.quote(q)}&format=json&resultType=core&pageSize=3"
    if mailto:
        url += f"&email={urllib.parse.quote(mailto)}"
    data = _get_json(url)
    for it in ((data or {}).get("resultList") or {}).get("result") or []:
        t = it.get("title") or ""
        if title and not doi and title_similarity(title, t) < 0.85:
            continue
        pmcid = it.get("pmcid") or ""
        is_oa = str(it.get("isOpenAccess") or "").upper() == "Y" or bool(pmcid)
        urls = (((it.get("fullTextUrlList") or {}).get("fullTextUrl")) or [])
        free = [u for u in urls if str(u.get("availabilityCode") or "").lower() == "f" or "free" in str(u.get("availability") or "").lower()]
        pdf = next((u.get("url") for u in free if "pdf" in str(u.get("documentStyle") or "").lower()), "")
        landing = next((u.get("url") for u in free if "html" in str(u.get("documentStyle") or "").lower()), "")
        if pmcid and not landing:
            landing = f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/"
        best = pdf or landing
        return {
            "matched_title": t,
            "doi": str(it.get("doi") or "").lower(),
            "year": str(it.get("pubYear") or ""),
            "venue": it.get("journalTitle") or "",
            "is_oa": bool(is_oa and (best or pmcid)),
            "oa_status": "green" if (is_oa and (best or pmcid)) else "closed",
            "best_url": best or "",
            "pdf_url": pdf or (best if str(best).lower().endswith(".pdf") else ""),
            "landing_url": landing or "",
            "license": it.get("license") or "",
            "pmcid": pmcid,
            "source_venue": "Europe PMC" if best else "",
            "source": "Europe PMC",
        }
    return None


# ------------------------------------------------------------------ 磁盘缓存（7 天）
CACHE_TTL_DAYS = 7


def _cache_enabled() -> bool:
    """回归测试（pytest）下默认不读写缓存，避免测试假数据污染真实缓存；可用 LINGSHU_OA_CACHE=1 强制开启。"""
    if os.environ.get("LINGSHU_OA_CACHE_FORCE") == "1":
        return True
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    return True


def _cache_file() -> Path:
    d = cache_dir() / "oa"
    d.mkdir(parents=True, exist_ok=True)
    return d / "oa_cache.json"


def _cache_key(doi: str, title: str) -> str:
    raw = (doi or "").strip().lower() or ("title:" + " ".join((title or "").lower().split()))
    return hashlib.sha1(raw.encode("utf-8", errors="ignore")).hexdigest()[:20]


def _cache_get(key: str) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(_cache_file().read_text("utf-8"))
    except Exception:
        return None
    rec = (data or {}).get(key)
    if not rec:
        return None
    try:
        ts = _dt.datetime.fromisoformat(rec.get("ts", ""))
    except Exception:
        return None
    if (_dt.datetime.now() - ts).days > CACHE_TTL_DAYS:
        return None
    val = rec.get("value")
    return dict(val) if isinstance(val, dict) else None


def _cache_put(key: str, value: Dict[str, Any]) -> None:
    fp = _cache_file()
    try:
        data = json.loads(fp.read_text("utf-8")) if fp.exists() else {}
        if not isinstance(data, dict):
            data = {}
        data[key] = {"ts": _dt.datetime.now().isoformat(timespec="seconds"), "value": value}
        # 只保留最近 2000 条，避免文件无限增长
        if len(data) > 2000:
            ordered = sorted(data.items(), key=lambda kv: kv[1].get("ts", ""), reverse=True)[:2000]
            data = dict(ordered)
        fp.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    except Exception:
        pass


def lookup_semanticscholar(doi: str = "", title: str = "", mailto: str = "") -> Optional[Dict[str, Any]]:
    """Semantic Scholar（免费公开接口，无需密钥）兜底：返回 openAccessPdf。"""
    doi = str(doi or "").strip().lower()
    if doi:
        url = f"{SEMANTIC_SEARCH}/DOI:{urllib.parse.quote(doi, safe='/:')}?fields=title,year,venue,openAccessPdf,isOpenAccess,externalIds"
    elif title:
        url = f"{SEMANTIC_SEARCH}/search?query={urllib.parse.quote(title)}&limit=3&fields=title,year,venue,openAccessPdf,isOpenAccess,externalIds"
    else:
        return None
    data = _get_json(url, timeout=15)
    items = data.get("data") if isinstance(data, dict) and "data" in data else ([data] if isinstance(data, dict) and data else [])
    for it in items or []:
        t = it.get("title") or ""
        if title and not doi and title_similarity(title, t) < 0.85:
            continue
        pdf = ((it.get("openAccessPdf") or {}).get("url") or "").strip()
        if not pdf:
            continue
        return {
            "matched_title": t,
            "doi": (it.get("externalIds") or {}).get("DOI", "").lower() or doi,
            "year": str(it.get("year") or ""),
            "venue": it.get("venue") or "",
            "is_oa": True,
            "oa_status": "green",
            "best_url": pdf,
            "pdf_url": pdf,
            "landing_url": "",
            "license": "",
            "source_venue": "Semantic Scholar",
            "source": "Semantic Scholar",
        }
    return None


def locate_ref(ref: Dict[str, Any], *, mailto: str = "") -> Dict[str, Any]:
    """对单条文献定位开放获取全文；返回统一结构。"""
    doi = str(ref.get("doi") or "").strip().lower()
    title = str(ref.get("title") or "").strip()
    out: Dict[str, Any] = {
        "index": ref.get("index") or ref.get("seq") or "",
        "title": title, "doi": doi,
        "doi_url": f"https://doi.org/{doi}" if doi else "",
        "matched_title": "", "year": ref.get("year", ""), "venue": ref.get("journal", ""),
        "is_oa": False, "oa_status": "not_matched", "paper_url": "", "pdf_url": "",
        "landing_url": "", "license": "", "oa_source": "", "source_venue": "",
        "note": "",
    }
    if not doi and not title:
        out.update(oa_status="not_matched", note="缺少标题与 DOI，无法检索")
        return out
    ck = _cache_key(doi, title)
    if _cache_enabled():
        cached = _cache_get(ck)
        if cached:
            cached["index"] = out["index"]
            cached["note"] = (cached.get("note") or "") + "（来自本地缓存，7 天内有效）"
            return cached
    found: Optional[Dict[str, Any]] = None
    errors = []
    try:
        found = lookup_openalex(doi=doi, title=title, mailto=mailto)
    except Exception as e:  # noqa: BLE001
        errors.append(f"OpenAlex: {e}")
    if found is None or not found.get("best_url"):
        # OpenAlex 没找到或未提供免费全文 → Europe PMC 兜底
        try:
            ep = lookup_europepmc(doi=doi or (found or {}).get("doi", ""), title=title if not doi else "", mailto=mailto)
            if ep and (ep.get("best_url") or ep.get("pmcid")):
                if found is None:
                    found = ep
                else:
                    found = dict(found)
                    found.update({k: v for k, v in ep.items() if v})
                    found["source"] = "OpenAlex + Europe PMC"
        except Exception as e:  # noqa: BLE001
            errors.append(f"Europe PMC: {e}")
    if found is None or not found.get("best_url"):
        # 仍无免费全文 → Semantic Scholar 兜底（其 openAccessPdf 常覆盖机构库/预印本）
        try:
            s2 = lookup_semanticscholar(doi=doi or (found or {}).get("doi", ""), title=title if not doi else "", mailto=mailto)
            if s2 and s2.get("best_url"):
                if found is None:
                    found = s2
                else:
                    found = dict(found)
                    found.update({k: v for k, v in s2.items() if v})
                    found["source"] = (found.get("source") or "") + " + Semantic Scholar"
        except Exception as e:  # noqa: BLE001
            errors.append(f"Semantic Scholar: {e}")
    if found is None:
        if errors:
            out.update(oa_status="error", note="；".join(errors)[:160])
        else:
            out.update(oa_status="not_matched", note="OpenAlex / Europe PMC / Semantic Scholar 均未检索到足够相似的记录")
            if _cache_enabled():
                _cache_put(ck, out)
        return out
    status = found.get("oa_status") or "closed"
    out.update({
        "matched_title": found.get("matched_title", ""),
        "doi": found.get("doi") or doi,
        "doi_url": f"https://doi.org/{found.get('doi') or doi}" if (found.get("doi") or doi) else "",
        "year": found.get("year") or out["year"], "venue": found.get("venue") or out["venue"],
        "is_oa": bool(found.get("is_oa") and found.get("best_url")),
        "oa_status": status if found.get("is_oa") and found.get("best_url") else "closed",
        "paper_url": found.get("best_url") or "",
        "pdf_url": found.get("pdf_url") or "",
        "landing_url": found.get("landing_url") or "",
        "license": found.get("license") or "",
        "oa_source": found.get("source") or "",
        "source_venue": found.get("source_venue") or "",
        "note": ("免费全文来源：" + (found.get("source_venue") or found.get("source") or "")) if found.get("is_oa") else "未发现合法免费全文；可用 DOI 走机构订阅/馆际互借/联系作者索取",
    })
    if errors and out["oa_status"] == "closed":
        out["note"] += f"（部分接口报错：{'；'.join(errors)[:100]}）"
    if _cache_enabled() and out["oa_status"] in ("gold", "green", "hybrid", "bronze", "diamond", "closed", "not_matched"):
        _cache_put(ck, out)
    return out


def locate_all(refs: List[Dict[str, Any]], *, mailto: str = "", pause: float = 0.25,
               workers: int = 4) -> List[Dict[str, Any]]:
    """批量定位：默认 4 路并发（保持输入顺序）；workers<=1 时退回串行并按 pause 间隔。"""
    refs = list(refs)
    if not refs:
        return []
    if workers and workers > 1 and len(refs) > 1:
        with ThreadPoolExecutor(max_workers=min(int(workers), len(refs))) as ex:
            return list(ex.map(lambda r: locate_ref(r, mailto=mailto), refs))
    out = []
    for i, ref in enumerate(refs):
        out.append(locate_ref(ref, mailto=mailto))
        if pause and i < len(refs) - 1:
            time.sleep(pause)
    return out


def run_oa(refs_path=None, *, dois: Optional[List[str]] = None, mailto: str = "", out_dir=None,
           pause: float = 0.25, workers: int = 4) -> Dict[str, Any]:
    refs: List[Dict[str, Any]] = []
    src_desc = ""
    if refs_path:
        p = Path(refs_path)
        if not p.exists():
            raise FileNotFoundError(f"找不到文献文件：{p}")
        parsed = parse_references(p)
        refs.extend(parsed["refs"])
        src_desc = str(p)
    for d in dois or []:
        d = str(d).strip().lower()
        if d:
            refs.append({"index": str(len(refs) + 1), "raw": d, "title": "", "doi": d})
    if not refs:
        raise ValueError("没有可查询的文献：请提供参考文献文件或 --doi")
    results = locate_all(refs, mailto=mailto, pause=pause, workers=workers)
    counts: Dict[str, int] = {}
    for r in results:
        counts[r["oa_status"]] = counts.get(r["oa_status"], 0) + 1
    now = _dt.datetime.now()
    res = {
        "meta": {"version": VERSION, "module": "oa", "generated_at": now.isoformat(timespec="seconds"),
                 "refs_path": src_desc, "n_refs": len(refs), "mailto": mailto},
        "declaration": "本模块只查询 OpenAlex / Europe PMC / Semantic Scholar 的公开接口，给出合法的免费全文（OA）链接；不绕过付费墙、不下载或托管任何论文全文，查不到就写未发现，不编造链接。",
        "summary": {"n_refs": len(results), "n_oa": sum(1 for r in results if r["is_oa"]),
                    "n_closed": sum(1 for r in results if r["oa_status"] == "closed"),
                    "n_not_matched": sum(1 for r in results if r["oa_status"] == "not_matched"),
                    "n_error": sum(1 for r in results if r["oa_status"] == "error"),
                    "by_status": counts,
                    "by_status_cn": {OA_STATUS_CN.get(k, k): v for k, v in counts.items()}},
        "results": results,
        "oa_status_cn": OA_STATUS_CN,
        "retrieval_guides": RETRIEVAL_GUIDES,
        "limitations": [
            "OpenAlex 覆盖全球开放获取记录与仓储，Europe PMC 覆盖生物医学/部分中医药英文文献，Semantic Scholar 作为第三兜底；中文期刊（知网/万方/维普）多为闭源，查不到属正常，不代表文献不存在",
            "同一 DOI/标题 7 天内重复查询会命中本地缓存（~/.lingshu/cache/oa）；结果按 4 路并发查询，顺序与输入一致",
            "OA 状态来自 OpenAlex/Europe PMC 公开元数据，链接可用性以出版社实际页面为准；部分链接可能需要机构网络或验证码",
            "只提供合法公开链接，不含任何付费墙绕过或盗版下载",
            "预印本/作者接受稿（绿色 OA）与正式发表版内容可能不同，引用时请核对版本",
        ],
    }
    out = Path(out_dir) if out_dir else Path.cwd() / f"开放获取_{now.strftime('%Y%m%d_%H%M%S')}"
    out.mkdir(parents=True, exist_ok=True)
    from .report import save_all
    res["files"] = save_all(res, out)
    return res
