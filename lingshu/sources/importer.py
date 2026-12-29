"""通用表格导入：把 TCMSP / ETCM / SymMap / 自建 Excel 统一成数据包。

真实科研里，成分-靶点表往往来自不同数据库的导出文件，列名五花八门。
本模块用**列名别名匹配**做兼容，并强制记录来源，避免"数据来路不明"。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from ..datasets import DataPack

# 列名别名（全部转小写、去空格后匹配）
ALIASES: Dict[str, List[str]] = {
    "compound_id": ["molid", "mol_id", "mol", "id", "compoundid", "ligandid", "moleculeid",
                    "drugid", "ingredientid", "herb ingredient id"],
    "name": ["moleculename", "name", "compoundname", "ingredient", "molecule",
             "drugname", "ingredientname", "molecule_name", "herb ingredient name"],
    "ob": ["ob(%)", "ob%", "ob", "oralbioavailability", "obvalue"],
    "dl": ["dl", "druglikeness", "drug-likeness"],
    "mw": ["mw", "molecularweight", "molweight"],
    "cid": ["pubchemcid", "cid", "pubchem_id"],
    "smiles": ["smiles", "canonicalsmiles", "isomericsmiles"],
    "herb": ["herb", "herbname", "herb_cn", "中药", "药材", "herbnamecn", "herb name", "herb_name"],
    "gene": ["genename", "gene", "symbol", "genesymbol", "targetname", "gene_name",
             "targetgenesymbol", "targetgenesymbols", "targetsymbol", "gene_symbol",
             "target gene symbol", "hgnc symbol"],
    "target_name": ["targetname", "proteinname", "target"],
    "score": ["score", "pchembl", "relevance"],
    "disease": ["disease", "diseasename", "indication"],
}


# 数据来源预设：给常见网络药理学数据库导出表的特有列名补充别名
PRESETS: Dict[str, Dict[str, List[str]]] = {
    "auto": {},
    "tcmsp": {},
    "batman": {
        "compound_id": ["drugid", "drug_id", "drug key", "drugkey", "drug"],
        "name": ["drugname", "drug_name"],
        "gene": ["targetgenesymbol", "target symbol", "targetsymbol", "target symbol"],
        "score": ["score", "combined score", "comboscore"],
    },
    "herb": {
        "compound_id": ["ingredientid", "ingredient_id", "herb ingredient id"],
        "name": ["ingredientname", "ingredient_name", "herb ingredient name", "ingredient"],
        "gene": ["targetgenesymbol", "target gene symbol", "gene_symbol", "target_symbol"],
    },
    "etcm": {
        "compound_id": ["moleculeid", "molecule_id", "mol_id"],
        "name": ["moleculename", "molecule_name"],
        "gene": ["genename", "gene_name", "target_name", "gene_symbol"],
    },
    "symmap": {
        "compound_id": ["smid", "sm_id", "ingredient_id"],
        "name": ["ingredientname", "ingredient", "name"],
        "gene": ["genesymbol", "gene_symbol", "target"],
    },
}


GENE_RE = re.compile(r"^[A-Z0-9][A-Z0-9\-\.]*$")
_PLACEHOLDERS = {"", "NA", "NAN", "NONE", "NULL", "-", "--", "N/A"}


def clean_gene(g) -> str:
    """基因符号标准化：去空白、转大写、剔除占位符（人类基因符号标准为全大写）。"""
    if g is None or (isinstance(g, float) and g != g):
        return ""
    s = str(g).strip().upper()
    if s in _PLACEHOLDERS:
        return ""
    return s


def _norm(col: str) -> str:
    return re.sub(r"[\s_\-（）()%]+", "", str(col)).lower()


def _map_columns(df: pd.DataFrame, preset: str = "auto") -> Dict[str, str]:
    """返回 {标准名: 实际列名}。"""
    norm2real = {_norm(c): c for c in df.columns}
    out: Dict[str, str] = {}
    merged: Dict[str, List[str]] = {k: list(v) for k, v in ALIASES.items()}
    for std, extra in PRESETS.get(preset, {}).items():
        merged[std] = extra + merged.get(std, [])
    for std, aliases in merged.items():
        for a in aliases:
            key = _norm(a)
            if key in norm2real:
                out[std] = norm2real[key]
                break
        else:
            # 允许模糊包含（如 "OB (%)" → "ob(%)"）
            for key, real in norm2real.items():
                if any(_norm(a) == key for a in aliases):
                    out[std] = real
                    break
    return out


def read_tables(paths: List[str | Path]) -> pd.DataFrame:
    """读取多个 csv/xlsx（xlsx 全部 sheet），纵向合并。"""
    frames: List[pd.DataFrame] = []
    for p in paths:
        p = Path(p).expanduser()
        if not p.exists():
            raise FileNotFoundError(f"找不到文件：{p}")
        if p.suffix.lower() in (".xlsx", ".xls", ".xlsm"):
            book = pd.ExcelFile(p)
            for sheet in book.sheet_names:
                df = book.parse(sheet)
                if not df.empty:
                    df["__sheet"] = sheet
                    df["__file"] = p.name
                    frames.append(df)
        else:
            df = pd.read_csv(p, sep=None, engine="python")
            df["__file"] = p.name
            frames.append(df)
    if not frames:
        raise ValueError("没有读到任何表格")
    return pd.concat(frames, ignore_index=True, sort=False)


def import_tables(
    paths: List[str | Path],
    out_dir: str | Path,
    pack_name: str = "imported",
    source: str = "TCMSP",
    herb: Optional[str] = None,
    default_target_file: Optional[str | Path] = None,
    preset: str = "auto",
) -> DataPack:
    """把若干导出表整理成标准数据包。

    需要两类表：
    * 成分表（含 MOL ID / 名称 / OB / DL）
    * 成分-靶点表（含 MOL ID / Gene Name）
    若某表既含成分又含靶点（宽表），会按长表拆分。
    """
    df = read_tables(paths + ([default_target_file] if default_target_file else []))
    cols = _map_columns(df, preset=preset)
    id_from_name = False
    if "compound_id" not in cols and "name" in cols and "gene" in cols:
        # 如 HERB / 部分 BATMAN-TCM 结果表没有独立成分 ID：用成分名作为 ID
        cols["compound_id"] = cols["name"]
        id_from_name = True
    if "compound_id" not in cols:
        raise ValueError(
            f"未识别到成分 ID 列（如 MOL ID）。实际列：{list(df.columns)[:15]}…"
            "可用 --preset batman/herb/etcm/symmap，或在 README 的『自定义数据包』一节查看标准列名。"
        )

    cid_col = cols["compound_id"]
    gene_col = cols.get("gene")

    # 成分主表
    comp = pd.DataFrame({"compound_id": df[cid_col].astype(str).str.strip()})
    comp["name"] = df[cols["name"]].astype(str) if "name" in cols else comp["compound_id"]
    for std in ("ob", "dl", "mw", "cid", "smiles"):
        if std in cols:
            comp[std] = pd.to_numeric(df[cols[std]], errors="coerce") if std in ("ob", "dl", "mw") else df[cols[std]]
    if "herb" in cols:
        hraw0 = df[cols["herb"]].astype(str).str.strip()
        comp["herb_cn"] = hraw0.where(~hraw0.str.lower().isin(["nan", "none", "nat", ""]), herb or "未标注")
    else:
        comp["herb_cn"] = herb or "未标注"
    comp["source"] = source
    comp = comp.drop_duplicates("compound_id").reset_index(drop=True)

    # 成分-靶点表
    if gene_col:
        ct = pd.DataFrame(
            {
                "compound_id": df[cid_col].astype(str).str.strip(),
                "gene": df[gene_col].astype(str).str.strip(),
                "source": source,
            }
        )
        if "target_name" in cols:
            ct["target_name"] = df[cols["target_name"]].astype(str)
        if "score" in cols:
            ct["score"] = pd.to_numeric(df[cols["score"]], errors="coerce")
        ct["evidence"] = f"{source} 靶点预测"
        ct["gene"] = ct["gene"].map(clean_gene)
        n0 = len(ct)
        ct = ct[ct["gene"].str.len() > 0]
        ct = ct[ct["gene"].str.match(GENE_RE)]
        n_bad = n0 - len(ct)
        ct = ct.drop_duplicates(subset=["compound_id", "gene"]).reset_index(drop=True)
    else:
        ct = pd.DataFrame(columns=["compound_id", "gene", "source", "evidence"])

    # 草药-成分 多对多关系表：同一 MOL ID 可能属于多味药，compounds.csv 只存一份成分，
    # 归属关系全部记录在 herb_compounds.csv（避免多药共有成分只归到第一味药）
    if "herb" in cols:
        hraw = df[cols["herb"]].astype(str).str.strip()
        hraw = hraw.where(~hraw.str.lower().isin(["nan", "none", "nat", ""]), "")
        hc = pd.DataFrame({"herb": hraw.values, "compound_id": df[cid_col].astype(str).str.strip().values})
        hc = hc[hc["herb"].str.len() > 0].drop_duplicates().reset_index(drop=True)
        combo = hc.groupby("compound_id")["herb"].agg(lambda s: ";".join(sorted(set(s)))).to_dict()
        comp["herb_cn"] = comp["compound_id"].map(combo).fillna(comp["herb_cn"])
        herb_list = hc["herb"].drop_duplicates().tolist()
    else:
        hc = pd.DataFrame(columns=["herb", "compound_id"])
        herb_list = comp["herb_cn"].drop_duplicates().tolist()

    herbs = pd.DataFrame({"herb": herb_list, "herb_cn": herb_list, "source": source})

    pack = DataPack(
        name=pack_name,
        tables={
            "herbs": herbs,
            "compounds": comp,
            "compound_targets": ct,
            "disease_targets": pd.DataFrame(columns=["gene", "disease", "score", "source"]),
            "herb_compounds": hc,
        },
        meta={
            "name": pack_name,
            "source": source,
            "preset": preset,
            "compound_id_from_name": id_from_name,
            "files": [Path(p).name for p in paths],
            "license_note": "数据版权归原数据库所有；本工具仅做格式统一与分析，不重新分发数据库内容。",
        },
    )
    if ct.empty:
        raise ValueError("未识别到靶点列（如 Gene Name），无法构建成分-靶点关系。")
    pack.save(out_dir)
    return pack
