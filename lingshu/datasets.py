"""数据包（Data Pack）：草药-成分-靶点-疾病靶点的标准化容器。

设计要点
--------
网络药理学的可复现性，一半在算法、一半在**数据版本**。因此本项目不把任何
数据库"烧死"进代码，而是把不同来源的数据统一成四张表，运行时显式指定数据包：

    herbs.csv            草药主表
    compounds.csv        成分主表（含 OB / DL / 分子描述符）
    compound_targets.csv 成分-靶点关系
    disease_targets.csv  疾病-靶点关系
    pack.json            来源、版本、许可、抓取时间

这样 TCMSP / ETCM / SymMap / HERB / 自建表都能用同一套算法跑，
论文里也能写清"数据版本"，别人可以逐位复现。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

REQUIRED = {
    "compounds": ["compound_id", "name"],
    "compound_targets": ["compound_id", "gene"],
    "disease_targets": ["gene"],
}

OPTIONAL_DEFAULTS: Dict[str, List[str]] = {
    "compounds": [
        "name_cn",
        "herb",
        "herb_cn",
        "ob",
        "dl",
        "mw",
        "cid",
        "smiles",
        "source",
        "evidence",
    ],
    "herbs": ["herb", "herb_cn", "pinyin", "latin", "class_cn", "meridian", "source"],
    "compound_targets": ["source", "evidence", "score"],
    "disease_targets": ["disease", "score", "source"],
    "herb_compounds": ["herb", "compound_id"],
}


class PackError(ValueError):
    """数据包结构不合法。"""


@dataclass
class DataPack:
    name: str
    root: Optional[Path] = None
    tables: Dict[str, pd.DataFrame] = field(default_factory=dict)
    meta: Dict = field(default_factory=dict)

    # ---------- 构造 ----------
    @classmethod
    def empty(cls, name: str = "custom") -> "DataPack":
        return cls(name=name, root=None, tables={}, meta={})

    @classmethod
    def load(cls, path: str | Path) -> "DataPack":
        root = Path(path).expanduser()
        if root.is_file():  # 允许直接给一个目录里的 csv
            root = root.parent
        if not root.exists():
            raise PackError(f"数据包不存在：{root}")
        tables: Dict[str, pd.DataFrame] = {}
        for stem in ("herbs", "compounds", "compound_targets", "disease_targets", "herb_compounds"):
            f = root / f"{stem}.csv"
            if f.exists():
                tables[stem] = pd.read_csv(f, dtype={"compound_id": str, "cid": str})
        if "compounds" not in tables:
            raise PackError(f"数据包缺少 compounds.csv：{root}")
        meta = {}
        mf = root / "pack.json"
        if mf.exists():
            meta = json.loads(mf.read_text("utf-8"))
        pack = cls(name=meta.get("name", root.name), root=root, tables=tables, meta=meta)
        pack.validate()
        return pack

    # ---------- 校验 ----------
    def validate(self) -> None:
        for table, cols in REQUIRED.items():
            if table not in self.tables:
                if table == "disease_targets":
                    continue  # 疾病靶点可运行时在线取
                raise PackError(f"数据包缺少表：{table}.csv")
            missing = [c for c in cols if c not in self.tables[table].columns]
            if missing:
                raise PackError(f"{table}.csv 缺少必需列：{missing}")
        df = self.tables["compounds"]
        if df["compound_id"].duplicated().any():
            dup = df.loc[df["compound_id"].duplicated(), "compound_id"].head(5).tolist()
            raise PackError(f"compound_id 重复：{dup}")

    def _get(self, table: str) -> pd.DataFrame:
        return self.tables.get(table, pd.DataFrame(columns=OPTIONAL_DEFAULTS.get(table, [])))

    # ---------- 便捷访问 ----------
    @property
    def herbs(self) -> pd.DataFrame:
        return self._get("herbs")

    @property
    def compounds(self) -> pd.DataFrame:
        return self.tables["compounds"]

    @property
    def compound_targets(self) -> pd.DataFrame:
        return self.tables["compound_targets"]

    @property
    def disease_targets(self) -> pd.DataFrame:
        return self._get("disease_targets")

    def herb_names(self) -> List[str]:
        df = self.herbs
        if df.empty:
            return sorted(self.compounds.get("herb_cn", pd.Series(dtype=str)).dropna().unique().tolist())
        col = "herb_cn" if "herb_cn" in df.columns else "herb"
        return df[col].astype(str).tolist()

    def subset_herbs(self, herbs: List[str]) -> "DataPack":
        """按草药中文名/拼音/拉丁名筛选子包（药对、复方常用）。"""
        herb_df = self.herbs
        comp = self.compounds.copy()
        want = {h.strip() for h in herbs if h and h.strip()}

        hc_keep = None
        if not herb_df.empty:
            mask = pd.Series(False, index=herb_df.index)
            for col in ("herb_cn", "herb", "pinyin", "latin"):
                if col in herb_df.columns:
                    mask |= herb_df[col].astype(str).str.strip().isin(want)
            matched = herb_df[mask]
            if matched.empty:
                raise PackError(
                    f"数据包 {self.name} 中找不到这些草药：{sorted(want)}；"
                    f"可用示例：{self.herb_names()[:12]}"
                )
            herb_df = matched
            keys = set()
            if "herb_cn" in matched.columns:
                keys |= set(matched["herb_cn"].astype(str))
            if "herb" in matched.columns:
                keys |= set(matched["herb"].astype(str))
            hc = self.tables.get("herb_compounds")
            if hc is not None and not hc.empty and {"herb", "compound_id"}.issubset(hc.columns):
                # 优先用多对多归属表：同一成分可同时属于多味药
                keep_herbs = set(herb_df.get("herb", pd.Series(dtype=str)).astype(str)) | keys
                hc_keep = hc[hc["herb"].astype(str).str.strip().isin(keep_herbs)].copy()
                ok_ids = set(hc_keep["compound_id"].astype(str))
                comp = comp[comp["compound_id"].astype(str).isin(ok_ids)]
            elif "herb_cn" in comp.columns:
                comp = comp[comp["herb_cn"].astype(str).isin(keys) | comp["herb_cn"].isna()]
            elif "herb" in comp.columns:
                comp = comp[comp["herb"].astype(str).isin(keys) | comp["herb"].isna()]

        ids = set(comp["compound_id"])
        ct = self.compound_targets[self.compound_targets["compound_id"].isin(ids)]
        sub_tables = {
            "herbs": herb_df,
            "compounds": comp,
            "compound_targets": ct,
            "disease_targets": self.disease_targets,
        }
        if hc_keep is not None and not hc_keep.empty:
            sub_tables["herb_compounds"] = hc_keep.reset_index(drop=True)
        sub = DataPack(
            name=f"{self.name}[{'+'.join(herbs)}]",
            root=self.root,
            tables=sub_tables,
            meta=dict(self.meta, subset_herbs=sorted(want)),
        )
        return sub

    def save(self, out_dir: str | Path) -> Path:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        for name, df in self.tables.items():
            df.to_csv(out / f"{name}.csv", index=False, encoding="utf-8-sig")
        meta = dict(self.meta, name=self.name)
        (out / "pack.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")
        return out


def list_builtin_packs() -> List[str]:
    from .config import package_data_dir

    root = package_data_dir()
    if not root.exists():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir() and (p / "compounds.csv").exists())


def load_pack(spec: str) -> DataPack:
    """支持三种写法：内置包名 / 目录路径 / 相对路径。"""
    from .config import package_data_dir

    p = Path(spec).expanduser()
    if p.exists():
        return DataPack.load(p)
    builtin = package_data_dir() / spec
    if builtin.exists():
        return DataPack.load(builtin)
    raise PackError(
        f"找不到数据包 '{spec}'。内置数据包：{list_builtin_packs()}；也可直接传目录路径。"
    )
