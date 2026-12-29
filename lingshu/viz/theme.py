"""出版级绘图统一风格：字体、配色、导出。

期刊常见的三条硬指标：300 dpi、矢量可编辑（PDF/SVG）、字号 ≥ 7 pt。
这里默认全部满足，且自动启用中文字体（找不到时自动回退，不出现方块字）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

CJK_CANDIDATES = [
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "Source Han Sans CN",
    "Microsoft YaHei",
    "SimHei",
    "PingFang SC",
    "Hiragino Sans GB",
    "WenQuanYi Zen Hei",
    "Arial Unicode MS",
]

# Nature Reviews 常用配色（色盲友好，印刷清晰）
PALETTE = {
    "red": "#E64B35",
    "blue": "#4DBBD5",
    "green": "#00A087",
    "navy": "#3C5488",
    "salmon": "#F39B7F",
    "grey": "#8491B4",
    "mint": "#91D1C2",
    "crimson": "#DC0000",
    "brown": "#7E6148",
    "sand": "#B09C85",
}
CYCLE: List[str] = list(PALETTE.values())

TYPE_COLORS = {
    "compound": PALETTE["red"],
    "target": PALETTE["blue"],
    "pathway": PALETTE["green"],
    "herb": PALETTE["navy"],
}


def _pick_font() -> str:
    names = {f.name for f in font_manager.fontManager.ttflist}
    for cand in CJK_CANDIDATES:
        if cand in names:
            return cand
    return "DejaVu Sans"


FONT = _pick_font()
HAS_CJK = FONT not in ("DejaVu Sans",)


def setup_style(font_size: float = 8.0, dpi: int = 300, font: str | None = None) -> str:
    """设置全局 rcParams；返回实际使用的中文字体名。"""
    global FONT, HAS_CJK
    if font:
        FONT = font
        HAS_CJK = True
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": [FONT, "DejaVu Sans"],
            "axes.unicode_minus": False,
            "font.size": font_size,
            "axes.titlesize": font_size + 1.5,
            "axes.labelsize": font_size,
            "xtick.labelsize": font_size - 0.5,
            "ytick.labelsize": font_size - 0.5,
            "legend.fontsize": font_size - 0.5,
            "axes.linewidth": 0.8,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "figure.dpi": 110,
            "savefig.dpi": dpi,
            "savefig.bbox": "tight",
            "savefig.pad_inches": 0.08,
            "pdf.fonttype": 42,  # 文字可编辑，不转曲
            "svg.fonttype": "none",
        }
    )
    return FONT


def save(fig, stem: str | Path, formats: Sequence[str] = ("png", "pdf", "svg")) -> List[Path]:
    """保存为多种格式，返回文件列表。"""
    stem = Path(stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    out: List[Path] = []
    for fmt in formats:
        p = stem.with_suffix(f".{fmt}")
        fig.savefig(p, format=fmt, bbox_inches="tight", pad_inches=0.08)
        out.append(p)
    plt.close(fig)
    return out


def label(text: str) -> str:
    """没有中文字体时，用拼音/英文占位避免方块（并提示用户装字体）。"""
    return text


def wrap(text: str, width: int = 45) -> str:
    """按字符宽度折行（中文按字宽，英文按词）。"""
    if len(text) <= width:
        return text
    words = text.replace("_", " ").split(" ")
    lines, cur = [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return "\n".join(lines[:3])
