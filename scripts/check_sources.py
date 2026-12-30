#!/usr/bin/env python3
"""逐个体检灵素依赖的公开数据源：是否可达、是否免密钥、返回体是否可解析。

用法：
    python scripts/check_sources.py            # 全部检查
    python scripts/check_sources.py string kegg  # 只查指定几个

说明：这些接口都会限速，脚本里每个请求之间默认 sleep 0.6 s。
如果你在公司/校园网出口被限流，结果可能与本文件记录的实测不一致，
这属于网络环境问题，不是数据源失效。
"""

from __future__ import annotations

import sys
import time
from typing import Callable, Dict, List, Tuple

import requests

UA = {"User-Agent": "lingshu-doctor/0.1 (+https://github.com/schvinkk/kk-lingshu)"}
PAUSE = 0.6


def _get(url: str, **kw) -> requests.Response:
    time.sleep(PAUSE)
    return requests.get(url, headers=UA, timeout=40, **kw)


def check_pubchem() -> Tuple[bool, str]:
    r = _get(
        "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/"
        "quercetin/property/CanonicalSMILES,MolecularWeight/JSON"
    )
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}"
    props = r.json()["PropertyTable"]["Properties"][0]
    return True, f"quercetin MW={props.get('MolecularWeight')}"


def check_chembl() -> Tuple[bool, str]:
    r = _get(
        "https://www.ebi.ac.uk/chembl/api/data/molecule.json",
        params={"pref_name__iexact": "quercetin", "limit": 1},
    )
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}"
    mols = r.json().get("molecules", [])
    return True, f"命中 {len(mols)} 条 molecule"


def check_opentargets() -> Tuple[bool, str]:
    q = '{ search(queryString: "diabetic nephropathy", entityNames: ["disease"]) { hits { id name } } }'
    time.sleep(PAUSE)
    r = requests.post(
        "https://api.platform.opentargets.org/api/v4/graphql",
        json={"query": q},
        headers={**UA, "Content-Type": "application/json"},
        timeout=40,
    )
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}"
    hits = r.json().get("data", {}).get("search", {}).get("hits", [])
    if not hits:
        return False, "GraphQL 返回空 hits"
    return True, f"解析到 {hits[0]['name']}（{hits[0]['id']}）"


def check_string() -> Tuple[bool, str]:
    r = _get(
        "https://string-db.org/api/tsv/network",
        params={"identifiers": "TP53%0dAKT1", "species": 9606, "required_score": 400},
    )
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}"
    lines = [ln for ln in r.text.splitlines() if ln.strip()]
    return True, f"返回 {max(len(lines) - 1, 0)} 条边"


def check_kegg() -> Tuple[bool, str]:
    r = _get("https://rest.kegg.jp/link/hsa/pathway")
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}"
    lines = [ln for ln in r.text.splitlines() if ln.strip()]
    return True, f"人通路-基因映射 {len(lines)} 行"


def check_enrichr() -> Tuple[bool, str]:
    r = _get(
        "https://maayanlab.cloud/Enrichr/geneSetLibrary",
        params={"mode": "text", "libraryName": "KEGG_2021_Human"},
    )
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}"
    lines = [ln for ln in r.text.splitlines() if ln.strip()]
    return True, f"KEGG_2021_Human {len(lines)} 个 term"


CHECKS: Dict[str, Callable[[], Tuple[bool, str]]] = {
    "pubchem": check_pubchem,
    "chembl": check_chembl,
    "opentargets": check_opentargets,
    "string": check_string,
    "kegg": check_kegg,
    "enrichr": check_enrichr,
}


def main(argv: List[str]) -> int:
    names = argv or list(CHECKS)
    bad = 0
    print("灵素 · 数据源体检\n" + "-" * 46)
    for name in names:
        fn = CHECKS.get(name)
        if fn is None:
            print(f"{name:<12} 未知数据源")
            bad += 1
            continue
        try:
            ok, msg = fn()
        except Exception as exc:  # 网络异常也算失败，但要区分现象
            ok, msg = False, f"{type(exc).__name__}: {exc}"
        print(f"{name:<12} {'OK  ' if ok else 'FAIL'} {msg}")
        bad += 0 if ok else 1
    print("-" * 46)
    print("全部可用。" if bad == 0 else f"{bad} 项不可用，请检查网络或数据源状态。")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
