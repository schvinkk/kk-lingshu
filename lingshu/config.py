"""全局配置：路径、默认参数、物种。"""

from __future__ import annotations

import ntpath
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "Lingshu"
APP_CN = "灵素"
VERSION = "0.42.0"
USER_AGENT = f"lingshu/{VERSION} (open-source TCM network pharmacology; https://github.com/schvinkk/kk-lingshu)"


def is_c_drive(path) -> bool:
    """判断路径是否位于 Windows 系统盘 C:（跨平台纯字符串判断，便于测试）。"""
    s = str(path).strip()
    if not s:
        return False
    drive, _ = ntpath.splitdrive(s)
    return drive.rstrip(":\\/").upper() == "C"


def assert_not_c_drive(path, label: str = "灵素目录", platform_name: str | None = None) -> None:
    """Windows 下禁止把灵素安装/数据目录放到 C 盘系统盘。"""
    pf = os.name if platform_name is None else platform_name
    if pf == "nt" and is_c_drive(path):
        raise RuntimeError(
            f"{label} 不能位于 C 盘系统盘：{path}\n"
            "灵素明确禁止安装/写入 C 盘。请将仓库、虚拟环境和数据目录放到 D: / E: 等非系统盘"
            "（例如 E:\\Lingshu、E:\\LingshuHome），或设置 LINGSHU_HOME 指向非 C 盘目录；"
            "如果机器只有 C 盘，请使用外接盘/其他电脑或云主机。"
        )


def _pick_windows_home() -> Path:
    """Windows 下自动选第一个可用非 C 盘（D/E/F…）存放数据与缓存。"""
    for letter in "DEFGHIJKLMNOPQRSTUVWXYZ":
        root = Path(f"{letter}:\\")
        try:
            if not root.exists():
                continue
            if shutil.disk_usage(root).free < 200 * 1024 * 1024:
                continue
            cand = root / "LingshuHome"
            cand.mkdir(parents=True, exist_ok=True)
            assert_not_c_drive(cand, "LINGSHU_HOME")
            return cand
        except OSError:
            continue
    raise RuntimeError(
        "未找到可用的非 C 盘（需要至少 200MB 空间）存放灵素数据/缓存。\n"
        "灵素禁止写入 C 盘系统盘：请设置环境变量 LINGSHU_HOME 到 D: / E: 等非系统盘目录，"
        "或使用云主机 / 其他电脑。"
    )


def home() -> Path:
    """用户级数据目录，可用 LINGSHU_HOME 覆盖（云端/共享机器推荐）。

    Windows 下禁止使用 C 盘：未设置 LINGSHU_HOME 时自动选择 D:/E:/F: 等非系统盘下的
    ``LingshuHome``；显式把 LINGSHU_HOME 指到 C 盘会直接报错，避免缓存/参考库/运行记录落到系统盘。
    """
    raw = os.environ.get("LINGSHU_HOME")
    if raw:
        p = Path(raw).expanduser()
        assert_not_c_drive(p, "LINGSHU_HOME")
        try:
            p = p.resolve()
        except OSError:
            pass
        assert_not_c_drive(p, "LINGSHU_HOME")
    elif os.name == "nt":
        p = _pick_windows_home()
    else:
        p = Path.home() / ".lingshu"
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
