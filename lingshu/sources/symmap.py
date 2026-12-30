"""SymMap v2.0 自动数据源（免注册、公开学术数据库）。

为什么加这一层：TCMSP 的 Full Search 与批量导出需要邮箱注册，对只想"把处方/药对交给 AI
直接得到结果"的用户是额外门槛。SymMap（北京中医药大学，NAR 2019）公开免费、**无需注册**，
提供 698 味中药、2.6 万成分、2 万靶点的药材-成分-靶点关联，且站点自带公开数据接口：
  POST http://www.symmap.org/search/               table_name=Herb, key=<中文药名>
  POST http://www.symmap.org/related_components/   rrid=<SMHB/ SMIT...>, table_name=Mol|Gene, filter=0

本模块只做三件事：
1. 按药名解析 SymMap 药材 → 成分 → 靶点（全部带磁盘缓存，可断网重跑）；
2. 组装成灵素标准数据包（herbs / compounds / compound_targets / herb_compounds / pack.json）；
3. 在 pack.json 里如实写明来源、检索日期、过滤规则与**未做的事**（SymMap 不提供 DL，
   DL≥0.18 不能假装做过；OB 有值才按阈值筛，缺失时默认不纳入，可用 include_ob_missing 调整）。

数据来源与引用：Xu HY, Zhang YQ, Liu ZM, et al. ETCM / SymMap: an integrative database of
traditional Chinese medicine enhanced by symptom mapping. Nucleic Acids Res. 2019;47(D1):D1110-D1117.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

import pandas as pd
import requests

from ..config import USER_AGENT, cache_dir

BASE = "http://www.symmap.org"
CITE = ("Xu HY, Zhang YQ, Liu ZM, et al. SymMap: an integrative database of traditional Chinese "
        "medicine enhanced by symptom mapping. Nucleic Acids Res. 2019;47(D1):D1110-D1117.")
LICENSE_NOTE = ("SymMap v2.0 为公开免费学术数据库（无需注册）；数据用于科研与教学，"
                "使用时请引用 Nucleic Acids Res 2019;47:D1110-D1117。灵素仅在线读取公开接口，"
                "不重新分发 SymMap 数据；缓存仅保存在本机。")
_UA = {"User-Agent": "Mozilla/5.0 (compatible; " + USER_AGENT + ")",
       "Referer": BASE + "/", "X-Requested-With": "XMLHttpRequest"}


class SymMapError(RuntimeError):
    pass


def _cache_root() -> Path:
    p = cache_dir() / "symmap"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _cache_file(key: str) -> Path:
    h = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]
    return _cache_root() / f"{key[:48].replace('/', '_')}_{h}.json"


def _post(path: str, data: Dict, cache_key: Optional[str] = None, retries: int = 4,
          timeout: int = 45, use_cache: bool = True) -> Dict:
    """POST 公开接口；成功响应写磁盘缓存（同一 key 不再联网）。"""
    cf = _cache_file(cache_key) if (cache_key and use_cache) else None
    if cf is not None and cf.exists():
        try:
            return json.loads(cf.read_text("utf-8"))
        except Exception:
            pass
    url = BASE + path
    last_err: Optional[Exception] = None
    for i in range(retries):
        try:
            r = requests.post(url, data=data, headers=_UA, timeout=timeout)
            if r.status_code == 200:
                js = r.json()
                if cf is not None:
                    tmp = cf.with_suffix(".tmp")
                    tmp.write_text(json.dumps(js, ensure_ascii=False), "utf-8")
                    tmp.replace(cf)
                return js
            last_err = SymMapError(f"HTTP {r.status_code}: {url}")
        except Exception as exc:  # noqa: BLE001
            last_err = exc
        time.sleep(0.8 * (i + 1))
    raise SymMapError(f"SymMap 请求失败（{url}，{data}）：{last_err}")


# --------------------------------------------------------------------------- #
# 基础查询
# --------------------------------------------------------------------------- #
def search_herb(name: str, use_cache: bool = True) -> List[Dict]:
    js = _post("/search/", {"table_name": "Herb", "key": name},
               cache_key=f"search_herb_{name}", use_cache=use_cache)
    data = js.get("data") or []
    return [d for d in data if isinstance(d, dict)]


def herb_ingredients(herb_id: str, use_cache: bool = True) -> List[Dict]:
    js = _post("/related_components/", {"rrid": herb_id, "table_name": "Mol", "filter": 0},
               cache_key=f"herb_mol_{herb_id}", use_cache=use_cache)
    return [d for d in (js.get("data") or []) if isinstance(d, dict)]


def ingredient_targets(mol_id: str, use_cache: bool = True) -> List[Dict]:
    js = _post("/related_components/", {"rrid": mol_id, "table_name": "Gene", "filter": 0},
               cache_key=f"mol_gene_{mol_id}", use_cache=use_cache)
    return [d for d in (js.get("data") or []) if isinstance(d, dict)]


def _canonical_herb(name: str) -> Tuple[str, Optional[str]]:
    """用灵素别名/炮制规则得到正名（如 炙甘草→甘草、云苓→茯苓）。失败则原样返回。"""
    raw = str(name).strip()
    if not raw:
        return "", None
    try:
        from ..rx.normalize import load_alias_table, normalize_herb

        alias_map, known = load_alias_table()
        rec = normalize_herb(raw, alias_map, known)
        if rec.get("canonical_herb"):
            proc = rec.get("processing") or ""
            return str(rec["canonical_herb"]), (str(proc) if proc else None)
    except Exception:
        pass
    return raw, None


def resolve_herb(name: str, use_cache: bool = True) -> Optional[Dict]:
    """药名（含别名/炮制）→ SymMap 药材记录；返回 None 表示未找到。"""
    canon, proc = _canonical_herb(name)
    cands: List[Dict] = []
    for q in [canon, str(name).strip()]:
        if not q:
            continue
        try:
            cands = search_herb(q, use_cache=use_cache)
        except SymMapError:
            cands = []
        if cands:
            break
    if not cands:
        return None
    exact = [c for c in cands if str(c.get("Chinese_name", "")).strip() == canon]
    hit = (exact or cands)[0]
    hid_num = str(hit.get("Herb_id", "")).strip()
    m = re.search(r"(\d+)$", hid_num)
    hid = f"SMHB{int(m.group(1)):05d}" if m else hid_num
    return {
        "query": str(name).strip(), "canonical": canon, "processing": proc,
        "herb_id": hid, "raw_id": hid_num,
        "herb_cn": _clean_name(hit.get("Chinese_name") or canon),
        "pinyin": _clean_name(hit.get("Pinyin_name") or ""),
        # SymMap 的拉丁名里常带换行（如 "Salviae Miltiorrhizae\nRadix Et Rhizoma"），
        # 直接写进 CSV 会让 Excel 里同一味药被拆成两行、也让按药材分组统计失真
        "latin": _clean_name(hit.get("Latin_name") or ""),
        "english": _clean_name(hit.get("English_name") or ""),
        "class_cn": _clean_name(hit.get("Class_Chinese") or ""),
        "meridian": "",
        "n_matches": len(cands),
        "exact_match": bool(exact),
    }


def _num(v) -> Optional[float]:
    try:
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return None
        x = float(v)
        return None if math.isnan(x) else x
    except Exception:
        return None


def _clean_name(s) -> str:
    t = html.unescape(str(s or ""))
    t = re.sub(r"<[^>]+>", "", t)
    t = t.replace("\ufffd", "").strip()
    return re.sub(r"\s+", " ", t)


def _print_progress(msg: str) -> None:
    import sys

    print(f"[灵素·SymMap] {msg}", file=sys.stderr, flush=True)


# --------------------------------------------------------------------------- #
# 组装数据包
# --------------------------------------------------------------------------- #
def build_pack(
    herbs: Iterable[str],
    out: str | Path,
    ob: float = 30.0,
    dl: float = 0.18,
    include_ob_missing: bool = False,
    max_ingredients: Optional[int] = None,
    workers: int = 4,
    use_cache: bool = True,
    log: Callable[[str], None] = _print_progress,
) -> Dict:
    """按药名列表从 SymMap v2.0 自动组装灵素数据包。

    规则（写进 pack.json，不隐瞒）：
    - 药名先经灵素别名/炮制规则归正（云苓→茯苓、炙甘草→甘草），再按中文正名检索 SymMap；
    - 成分：药材-成分关联中 OB_score 为数值且 ≥ ob 者纳入；OB_score 缺失者默认不纳入
      （include_ob_missing=True 可纳入并标记）；**SymMap 不提供 DL，故不执行 DL≥阈值 筛选**
      （dl 参数仅记录到 pack.json 的 filters 供追溯，不改变纳入），论文中不得写成做过 DL 筛选；
    - 靶点：逐个成分查询 SymMap 成分-靶点关联（带缓存；多线程只读公开接口）；
    - 同一成分归属多味药时写入 herb_compounds 多对多归属表，不丢归因。
    """
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    herb_list = [str(h).strip() for h in herbs if str(h).strip()]
    if not herb_list:
        raise SymMapError("herbs 不能为空")

    # 1) 解析药名（并发）
    log(f"解析药名 {len(herb_list)} 个 …")
    resolved: List[Optional[Dict]] = []
    with ThreadPoolExecutor(max_workers=min(workers, 4)) as ex:
        futs = {ex.submit(resolve_herb, h, use_cache): h for h in herb_list}
        tmp = {}
        for fu in as_completed(futs):
            h = futs[fu]
            try:
                tmp[h] = fu.result()
            except Exception as exc:  # noqa: BLE001
                log(f"解析 {h} 失败：{exc}")
                tmp[h] = None
        resolved = [tmp.get(h) for h in herb_list]
    found = [r for r in resolved if r]
    missing = [h for h, r in zip(herb_list, resolved) if not r]
    if not found:
        raise SymMapError(f"SymMap 中未检索到任何药名：{missing or herb_list}")

    # 2) 取每味药的成分列表（并发）
    log(f"读取 {len(found)} 味药的成分列表 …")
    ing_by_herb: Dict[str, List[Dict]] = {}
    with ThreadPoolExecutor(max_workers=min(workers, 4)) as ex:
        futs = {ex.submit(herb_ingredients, r["herb_id"], use_cache): r for r in found}
        for fu in as_completed(futs):
            r = futs[fu]
            try:
                ing_by_herb[r["herb_id"]] = fu.result()
            except Exception as exc:  # noqa: BLE001
                log(f"读取 {r['herb_cn']} 成分失败：{exc}")
                ing_by_herb[r["herb_id"]] = []

    def _ingredients_for(hid: str) -> List[Dict]:
        allr = ing_by_herb.get(hid, [])
        kept, missing_ob = [], 0
        for x in allr:
            if not x.get("MOL_id") or not _clean_name(x.get("Molecule_name")):
                continue
            obv = _num(x.get("OB_score"))
            if obv is None:
                missing_ob += 1
                if include_ob_missing:
                    kept.append(x)
                continue
            if obv >= ob:
                kept.append(x)
        if not kept and not include_ob_missing:
            # 极端情况：该药在 SymMap 里所有成分都无 OB 值，则纳入缺失 OB 者（标记），避免整味药消失
            for x in allr:
                if x.get("MOL_id") and _clean_name(x.get("Molecule_name")) and _num(x.get("OB_score")) is None:
                    kept.append(x)
                    if max_ingredients and len(kept) >= max_ingredients:
                        break
        kept.sort(key=lambda x: (_num(x.get("OB_score")) is not None, _num(x.get("OB_score")) or -1,
                                 _num(x.get("score")) or 0), reverse=True)
        if max_ingredients:
            kept = kept[:max_ingredients]
        return kept

    # 3) 全局成分集合 + 多对多归属
    comp_meta: Dict[str, Dict] = {}
    herb_comp_rows: List[Dict] = []
    herb_rows: List[Dict] = []
    n_before = 0
    for r in found:
        allr = ing_by_herb.get(r["herb_id"], [])
        kept = _ingredients_for(r["herb_id"])
        n_before += len(allr)
        # 缓存里可能仍存着旧版未清洗的拉丁名（含换行），写包时统一兜底清洗一次
        latin = _clean_name(r.get("latin") or "") or _clean_name(r["herb_cn"])
        herb_rows.append({
            "herb": latin, "herb_cn": r["herb_cn"], "pinyin": _clean_name(r.get("pinyin") or ""),
            "latin": latin, "class_cn": r["class_cn"], "meridian": r["meridian"],
            "source": f"SymMap v2.0 ({r['herb_id']})", "query_name": r["query"],
        })
        for x in kept:
            mid = str(x["MOL_id"]).strip()
            if mid not in comp_meta:
                cid = str(x.get("PubChem_CID") or "").split("|")[0].strip()
                comp_meta[mid] = {
                    "compound_id": mid, "name": _clean_name(x.get("Molecule_name")),
                    "name_cn": "", "herb": latin,
                    "herb_cn": r["herb_cn"], "ob": _num(x.get("OB_score")), "dl": None,
                    "mw": None, "cid": cid, "smiles": "",
                    "source": "SymMap v2.0",
                    "evidence": (f"SymMap herb-ingredient association; TCMSP_id={x.get('TCMSP_id') or ''}"
                                 if x.get("TCMSP_id") else "SymMap herb-ingredient association"),
                    "symmap_herb_id": r["herb_id"],
                }
            herb_comp_rows.append({"herb": latin, "herb_cn": r["herb_cn"],
                                   "compound_id": mid})
        log(f"{r['herb_cn']}（{r['herb_id']}）：药材-成分记录 {len(allr)} 条 → 按 OB≥{ob:g} 保留 {len(kept)} 个"
            + ("" if r["exact_match"] else f"（未精确匹配，采用首条结果 {r['herb_cn']}）"))

    if not comp_meta:
        raise SymMapError("按当前 OB 阈值没有拿到任何成分；可降低 --ob 或加 --include-ob-missing")

    # 4) 查每个成分的靶点（并发 + 缓存）
    log(f"查询 {len(comp_meta)} 个成分的靶点（并发 {workers}，首次较慢，之后走本地缓存）…")
    target_rows: List[Dict] = []
    n_no_target = 0
    done = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = {ex.submit(ingredient_targets, mid, use_cache): mid for mid in comp_meta}
        for fu in as_completed(futs):
            mid = futs[fu]
            done += 1
            try:
                tgs = fu.result()
            except Exception as exc:  # noqa: BLE001
                log(f"成分 {mid} 靶点查询失败：{exc}")
                tgs = []
            seen = set()
            for t in tgs:
                gene = str(t.get("Gene_symbol") or "").strip()
                if not gene or gene.upper() in ("NA", "NAN", "-") or gene in seen:
                    continue
                seen.add(gene)
                target_rows.append({
                    "compound_id": mid, "gene": gene, "source": "SymMap v2.0",
                    "evidence": f"SymMap ingredient-target association (score={t.get('score')})",
                    "score": _num(t.get("score")),
                })
            if not seen:
                n_no_target += 1
            if done % 25 == 0 or done == len(comp_meta):
                log(f"靶点进度 {done}/{len(comp_meta)}（{time.time() - t0:.0f}s）")

    # 5) 写标准数据包
    herbs_df = pd.DataFrame(herb_rows)
    comp_df = pd.DataFrame(list(comp_meta.values()))
    ct_df = pd.DataFrame(target_rows, columns=["compound_id", "gene", "source", "evidence", "score"])
    hc_df = pd.DataFrame(herb_comp_rows).drop_duplicates()
    dis_df = pd.DataFrame(columns=["gene", "disease", "score", "source"])
    if not ct_df.empty:
        ct_df = ct_df.drop_duplicates(subset=["compound_id", "gene"])
    herbs_df.to_csv(out / "herbs.csv", index=False, encoding="utf-8-sig")
    comp_df.to_csv(out / "compounds.csv", index=False, encoding="utf-8-sig")
    ct_df.to_csv(out / "compound_targets.csv", index=False, encoding="utf-8-sig")
    hc_df.to_csv(out / "herb_compounds.csv", index=False, encoding="utf-8-sig")
    dis_df.to_csv(out / "disease_targets.csv", index=False, encoding="utf-8-sig")

    kept_ob = comp_df["ob"].dropna()
    meta = {
        "name": f"symmap_auto_{'+'.join(r['herb_cn'] for r in found)}",
        "display_name": f"SymMap v2.0 自动数据包（{'、'.join(r['herb_cn'] for r in found)}）",
        "description": "由灵素按药名从 SymMap v2.0 公开接口自动组装；免注册、无需手工导出。",
        "source": "SymMap v2.0", "url": BASE + "/", "retrieved_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "license_note": LICENSE_NOTE, "citation": CITE,
        "filters": {
            "ob": ob, "dl_requested": dl, "dl_available": False,
            "ob_rule": f"OB_score 为数值且 ≥ {ob:g}（OB 缺失者{'纳入并标记' if include_ob_missing else '不纳入'}）",
            "dl_rule": "SymMap 不提供 DL（类药性）字段，未执行 DL 筛选；论文中不得写成做过 DL≥阈值筛选",
            "max_ingredients_per_herb": max_ingredients,
        },
        "n_herbs": int(len(herbs_df)), "n_compounds": int(len(comp_df)),
        "n_pairs": int(len(ct_df)), "n_herb_compound_links": int(len(hc_df)),
        "n_compounds_without_targets": int(n_no_target),
        "n_ingredients_raw": int(n_before),
        "ob_range_kept": [float(kept_ob.min()), float(kept_ob.max())] if len(kept_ob) else None,
        "query_names": herb_list,
        "unresolved_herbs": missing,
        "resolved": [{"query": r["query"], "canonical": r["canonical"], "herb_id": r["herb_id"],
                      "herb_cn": r["herb_cn"], "exact_match": r["exact_match"],
                      "processing": r["processing"]} for r in found],
        "built_at": datetime.now().isoformat(timespec="seconds"),
    }
    (out / "pack.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")
    log(f"数据包已写入 {out}：{meta['n_herbs']} 味药 / {meta['n_compounds']} 个成分 / "
        f"{meta['n_compounds_without_targets']} 个无靶点 / {meta['n_pairs']} 条成分-靶点")
    if missing:
        log(f"未在 SymMap 检索到的药名（已跳过）：{'、'.join(missing)}")
    return {"out": out, "meta": meta, "unresolved": missing}

# --------------------------------------------------------------------------- #
# 与主流程对接：数据包不够时自动补建（不让用户去注册/手动导出）
# --------------------------------------------------------------------------- #
def _herb_universe(pack) -> set:
    names = set(str(x) for x in pack.herb_names())
    try:
        h = pack.herbs
        for col in ("herb", "herb_cn", "pinyin", "latin"):
            if col in h.columns:
                names |= set(h[col].dropna().astype(str).str.strip())
    except Exception:
        pass
    return names


def missing_herbs(pack, herbs: Iterable[str]) -> List[str]:
    """数据包里缺少的药名（按别名/炮制规则归正后比较）。"""
    universe = _herb_universe(pack)
    out = []
    for h in herbs:
        h = str(h).strip()
        if not h:
            continue
        canon, _ = _canonical_herb(h)
        if h in universe or canon in universe:
            continue
        out.append(h)
    return out


def ensure_pack_for_herbs(
    pack_spec: str | Path,
    herbs: Iterable[str],
    auto: bool = True,
    out_dir: Optional[str | Path] = None,
    ob: float = 30.0,
    dl: float = 0.18,
    log: Callable[[str], None] = _print_progress,
    workers: int = 4,
) -> Tuple[object, Optional[Dict]]:
    """加载数据包；若所需药味不在包里且 auto=True，自动从 SymMap 补建标准数据包。

    返回 (DataPack, info)。info 为 None 表示用的是用户原数据包；否则为自动构建信息
    （含包路径、meta、未检索到的药名）。自动补建失败时给出可执行的下一步提示。
    """
    from ..datasets import PackError, load_pack

    herb_list = [str(h).strip() for h in herbs if str(h).strip()]
    pack = None
    miss: List[str] = []
    try:
        pack = load_pack(pack_spec)
        if herb_list:
            miss = missing_herbs(pack, herb_list)
    except PackError:
        if not (auto and herb_list):
            raise
    if pack is not None and not miss:
        return pack, None
    if not (auto and herb_list):
        raise PackError(
            f"数据包 {getattr(pack, 'name', pack_spec)} 中找不到这些草药：{miss}；"
            "可运行 `lingshu data auto --herbs " + ",".join(herb_list) + " --out ./my_pack` 自动构建，"
            "或去掉 --no-auto-pack 让灵素自动从 SymMap 补建"
        )
    target = Path(out_dir) if out_dir else Path.cwd() / "lingshu_symmap_pack"
    log(f"数据包缺少 {'、'.join(miss) if miss else '全部药材'}：自动从 SymMap v2.0 公开接口构建（免注册）→ {target}")
    try:
        info = build_pack(herb_list, target, ob=ob, dl=dl, workers=workers, log=log)
        new_pack = load_pack(target)
        return new_pack, info
    except Exception as exc:  # noqa: BLE001
        raise PackError(
            f"自动构建 SymMap 数据包失败（{exc}）。可重试，或手动导出数据包后 "
            "`lingshu data import --files ... --out ./my_pack` 再运行。"
        ) from exc
