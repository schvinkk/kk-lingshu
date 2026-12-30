"""全局配置：路径、默认参数、物种。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "Lingshu"
APP_CN = "灵素"
VERSION = "0.16.0"
USER_AGENT = f"lingshu/{VERSION} (open-source TCM network pharmacology; https://github.com/schvinkk/lingshu)"


def home() -> Path:
    """用户级数据目录，可用 LINGSHU_HOME 覆盖（云端/共享机器推荐）。"""
    raw = os.environ.get("LINGSHU_HOME")
    p = Path(raw).expanduser() if raw else Path.home() / ".lingshu"
    p.mkdir(parents=True, exist_ok=True)
    return p


def cache_dir() -> Path:
    p = home() / "cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def ref_dir() -> Path:
    """参考库缓存（GO 注释、KEGG 通路基因集等）。"""
    p = home() / "refs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def runs_dir() -> Path:
    p = home() / "runs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def package_data_dir() -> Path:
    return Path(__file__).resolve().parent / "data"


def data_file(name: str) -> Path:
    """内置示例数据文件的绝对路径。"""
    p = package_data_dir() / name
    if not p.exists():
        raise FileNotFoundError(f"内置数据文件不存在：{p}")
    return p


@dataclass(frozen=True)
class Species:
    """分析物种。默认人类（网络药理学论文的通行设定）。"""

    taxid: int = 9606
    name: str = "Homo sapiens"
    kegg_code: str = "hsa"
    string_taxid: int = 9606

    @classmethod
    def human(cls) -> "Species":
        return cls()


@dataclass
class Defaults:
    """论文里最常见的默认阈值，全部可在命令行覆盖。"""

    ob_cutoff: float = 30.0
    dl_cutoff: float = 0.18
    pchembl_cutoff: float = 5.0  # ChEMBL 证据强度（-log10 活性值）
    ppi_score: int = 400  # STRING 置信度 0.4 = "medium"
    fdr_alpha: float = 0.05
    top_terms: int = 10
    top_pathways: int = 20
    hub_top_n: int = 10
    min_network_size: int = 3


DEFAULTS = Defaults()
