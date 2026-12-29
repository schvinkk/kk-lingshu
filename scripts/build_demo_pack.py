"""构建内置示例数据包（真实数据，可复现）。

数据链路：
    化合物名 → PubChem（结构/分子量） → ChEMBL（人源实测活性 pChEMBL ≥ 5）→ 靶点基因名

说明：示例包的**靶点**来自 ChEMBL 实测活性证据（比"预测靶点"更硬），
      **OB/DL** 只在有公开 TCMSP 报道值时才填写，缺失者保留并标记。
      论文级别的完整复现请用 `lingshu data import` 导入自己的 TCMSP 导出表。

用法：python scripts/build_demo_pack.py
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lingshu.config import ref_dir  # noqa: E402
from lingshu.sources import chembl, pubchem  # noqa: E402

OUT = ROOT / "lingshu" / "data" / "demo_huangqi_danshen"

HERBS = [
    {
        "herb": "Astragalus membranaceus",
        "herb_cn": "黄芪",
        "pinyin": "Huangqi",
        "latin": "Astragali Radix",
        "class_cn": "补气药",
        "meridian": "脾,肺",
    },
    {
        "herb": "Salvia miltiorrhiza",
        "herb_cn": "丹参",
        "pinyin": "Danshen",
        "latin": "Salviae Miltiorrhizae Radix et Rhizoma",
        "class_cn": "活血化瘀药",
        "meridian": "心,肝",
    },
]

# (中文名, 英文名/检索名, 所属药材, OB, DL)
COMPOUNDS = [
    ("黄芪甲苷", "Astragaloside IV", "黄芪", None, None),
    ("毛蕊异黄酮", "Calycosin", "黄芪", 47.75, 0.24),
    ("芒柄花黄素", "Formononetin", "黄芪", 69.67, 0.21),
    ("槲皮素", "Quercetin", "黄芪", 46.43, 0.28),
    ("山柰酚", "Kaempferol", "黄芪", 41.88, 0.24),
    ("异鼠李素", "Isorhamnetin", "黄芪", 49.60, 0.31),
    ("丹参酮IIA", "Tanshinone IIA", "丹参", 49.68, 0.39),
    ("隐丹参酮", "Cryptotanshinone", "丹参", 52.34, 0.40),
    ("丹参酮I", "Tanshinone I", "丹参", None, None),
    ("丹酚酸B", "Salvianolic acid B", "丹参", None, None),
    ("迷迭香酸", "Rosmarinic acid", "丹参", None, None),
    ("丹参素", "Danshensu", "丹参", None, None),
    ("木犀草素", "Luteolin", "丹参", 36.16, 0.25),
    ("β-谷甾醇", "beta-Sitosterol", "丹参", 36.91, 0.75),
]


def _cache_path() -> Path:
    return ref_dir() / "chembl_target_genes.json"


def load_cache() -> dict:
    p = _cache_path()
    if p.exists():
        try:
            return json.loads(p.read_text("utf-8"))
        except Exception:
            return {}
    return {}


def main() -> int:
    gene_cache = load_cache()
    rows, ct_rows = [], []
    errors = []

    for i, (cn, en, herb, ob, dl) in enumerate(COMPOUNDS, start=1):
        cid = f"MOL{9000 + i:05d}" if False else f"LS{i:04d}"
        info = pubchem.compound_by_name(en)
        if not info:
            errors.append(f"{cn} ({en}) PubChem 未找到")
            continue
        smiles = info.get("smiles") or ""
        mol = chembl.molecule_by_smiles(smiles) if smiles else None
        rows.append(
            {
                "compound_id": cid,
                "name": en,
                "name_cn": cn,
                "herb_cn": herb,
                "herb": next(h["herb"] for h in HERBS if h["herb_cn"] == herb),
                "ob": ob,
                "dl": dl,
                "mw": info.get("mw"),
                "cid": info.get("cid"),
                "smiles": smiles,
                "chembl_id": (mol or {}).get("chembl_id", ""),
                "source": "PubChem + ChEMBL",
                "evidence": "ChEMBL 人源实测活性 pChEMBL ≥ 5",
            }
        )
        if not mol:
            errors.append(f"{cn}: ChEMBL 未匹配结构")
            continue
        acts = chembl.molecule_targets(mol["chembl_id"], pchembl_cutoff=5.0, limit=1500)
        if acts.empty:
            errors.append(f"{cn}: 无 pChEMBL ≥ 5 的人源活性")
            continue
        tgts = list(acts["target_chembl_id"].unique())
        todo = [t for t in tgts if t not in gene_cache]
        if todo:
            with ThreadPoolExecutor(max_workers=6) as pool:
                futs = {pool.submit(chembl.target_genes, t): t for t in todo}
                for fut in as_completed(futs):
                    t = futs[fut]
                    try:
                        gene_cache[t] = fut.result()
                    except Exception:
                        gene_cache[t] = []
            _cache_path().write_text(json.dumps(gene_cache, ensure_ascii=False), "utf-8")

        for _, a in acts.iterrows():
            for gene in gene_cache.get(a["target_chembl_id"], []):
                ct_rows.append(
                    {
                        "compound_id": cid,
                        "gene": gene,
                        "source": "ChEMBL",
                        "evidence": f"pChEMBL={a['pchembl_value']:.2f}",
                        "score": round(float(a["pchembl_value"]), 3),
                        "target_name": a.get("target_pref_name"),
                        "chembl_target": a["target_chembl_id"],
                    }
                )
        print(f"[{i}/{len(COMPOUNDS)}] {cn}: {len(acts)} 靶点记录", flush=True)

    comp = pd.DataFrame(rows)
    ct = pd.DataFrame(ct_rows).drop_duplicates(subset=["compound_id", "gene"]) if ct_rows else pd.DataFrame(
        columns=["compound_id", "gene", "source", "evidence", "score"]
    )
    herbs = pd.DataFrame(HERBS)
    herbs["source"] = "中国药典/中药学教材"

    OUT.mkdir(parents=True, exist_ok=True)
    comp.to_csv(OUT / "compounds.csv", index=False, encoding="utf-8-sig")
    ct.to_csv(OUT / "compound_targets.csv", index=False, encoding="utf-8-sig")
    herbs.to_csv(OUT / "herbs.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(
        {"gene": [], "disease": [], "score": [], "source": []}
    ).to_csv(OUT / "disease_targets.csv", index=False, encoding="utf-8-sig")
    meta = {
        "name": "demo_huangqi_danshen",
        "display_name": "黄芪-丹参 示例数据包",
        "description": "用于快速验证流程的最小真实数据集：成分来自 PubChem，靶点来自 ChEMBL 人源实测活性。",
        "n_herbs": len(herbs),
        "n_compounds": int(len(comp)),
        "n_pairs": int(len(ct)),
        "built_at": pd.Timestamp.now().isoformat(timespec="seconds"),
        "source": "PubChem + ChEMBL",
        "license_note": "ChEMBL 数据遵循 CC BY-SA 3.0（EMBL-EBI）；PubChem 为公开数据。仅用于科研与教学。",
        "caveat": "OB/DL 仅在公开 TCMSP 报道值时填写，缺失者保留并在分析中标记；完整 TCMSP 复现请用 data import。",
    }
    (OUT / "pack.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")

    print(f"\n完成：{len(comp)} 成分 / {len(ct)} 成分-靶点 / {len(ct['gene'].unique()) if len(ct) else 0} 靶点基因")
    if errors:
        print("提示：")
        for e in errors:
            print("  -", e)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
