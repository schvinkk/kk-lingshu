"""绘图实现：韦恩图、网络图、富集条形图/气泡图、枢纽基因图、处方分析图。

所有图都同时输出 PNG(300dpi) + PDF(矢量, 文字可编辑) + SVG。
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import networkx as nx
import numpy as np
import pandas as pd
from matplotlib.collections import LineCollection
from matplotlib.colors import Normalize
from matplotlib.patches import Ellipse
from matplotlib import patheffects

from . import theme


# --------------------------------------------------------------------------- #
# 韦恩图
# --------------------------------------------------------------------------- #
def _ellipse_membership(
    x: np.ndarray, y: np.ndarray, cx: float, cy: float, w: float, h: float, angle: float
) -> np.ndarray:
    """判断点是否落在（可旋转的）椭圆内。"""
    a, b = w / 2.0, h / 2.0
    t = math.radians(angle)
    dx, dy = x - cx, y - cy
    xr = dx * math.cos(t) + dy * math.sin(t)
    yr = -dx * math.sin(t) + dy * math.cos(t)
    return (xr**2) / a**2 + (yr**2) / b**2 <= 1.0


def venn(
    sets: Dict[str, Iterable[str]],
    out: str | Path,
    title: str = "",
    colors: Optional[Sequence[str]] = None,
) -> Dict[str, int]:
    """绘制 2/3 集合韦恩图，并返回各区域计数。

    用"网格取点 + 质心"定位每个区域的数字，因此形状变化不会让数字跑偏。
    """
    keys = list(sets.keys())
    data = {k: {str(x).upper() for x in sets[k]} for k in keys}
    if len(data) not in (2, 3):
        raise ValueError("韦恩图仅支持 2 或 3 个集合")

    theme.setup_style()
    colors = list(colors or theme.CYCLE)
    fig, ax = plt.subplots(figsize=(5.0, 4.4) if len(data) == 2 else (5.4, 5.2))

    if len(data) == 2:
        geo = [(-0.55, 0.0, 2.0, 2.0, 0.0), (0.55, 0.0, 2.0, 2.0, 0.0)]
    else:
        # 三个等半径圆，圆心成正三角形：7 个区域全部存在（标准 3 集合韦恩图）
        d, r = 1.02, 1.0
        geo = [
            (0.0, d / math.sqrt(3), 2 * r, 2 * r, 0.0),
            (-d / 2, -d / (2 * math.sqrt(3)), 2 * r, 2 * r, 0.0),
            (d / 2, -d / (2 * math.sqrt(3)), 2 * r, 2 * r, 0.0),
        ]

    for i, (cx, cy, w, h, ang) in enumerate(geo):
        ax.add_patch(
            Ellipse(
                (cx, cy),
                w,
                h,
                angle=ang,
                facecolor=colors[i % len(colors)],
                edgecolor=colors[i % len(colors)],
                alpha=0.28,
                lw=1.2,
            )
        )

    # 网格判区
    xs = np.linspace(-2.0, 2.0, 321)
    ys = np.linspace(-2.0, 2.0, 321)
    XX, YY = np.meshgrid(xs, ys)
    masks = [_ellipse_membership(XX, YY, g[0], g[1], g[2], g[3], g[4]) for g in geo]
    stack = np.stack(masks)  # (k, ny, nx)

    counts: Dict[str, int] = {}
    combos = []
    for r in range(1, 2 ** len(keys)):
        combos.append(tuple(i for i in range(len(keys)) if r >> i & 1))

    def region_count(combo: Tuple[int, ...]) -> int:
        core = set.intersection(*[data[keys[i]] for i in combo])
        rest = [data[keys[j]] for j in range(len(keys)) if j not in combo]
        if rest:
            core -= set().union(*rest)
        return len(core)

    for combo in combos:
        sel = np.ones(XX.shape, dtype=bool)
        for i in range(len(keys)):
            sel &= stack[i] if i in combo else ~stack[i]
        if sel.sum() == 0:
            continue
        gy, gx = np.where(sel)
        px, py = XX[gy, gx], YY[gy, gx]
        # 选区域内离边界最远的点（近似最大内接圆），数字不会压线
        cx, cy = np.median(px), np.median(py)
        d = np.sqrt((px - cx) ** 2 + (py - cy) ** 2)
        idx = int(np.argmin(d))
        label = "+".join(keys[i] for i in combo)
        counts[label] = region_count(combo)
        ax.text(px[idx], py[idx], str(counts[label]), ha="center", va="center",
                fontsize=12, fontweight="bold")

    # 集合名（放到底部，避开区域数字）
    def _place(txt, x, y, ha="center"):
        ax.text(x, y, theme.wrap(txt, 18), ha=ha, va="center", fontsize=8.5,
                bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="none", alpha=0.8))

    if len(keys) == 2:
        _place(keys[0], -0.92, -1.24)
        _place(keys[1], 0.92, -1.24)
    else:
        _place(keys[0], 0.0, 1.42)
        _place(keys[1], -1.35, -1.18)
        _place(keys[2], 1.35, -1.18)

    ax.set_xlim(-1.62, 1.62)
    ax.set_ylim(-1.42, 1.10)
    ax.set_aspect("equal")
    ax.axis("off")
    if title:
        ax.set_title(title, fontsize=10)
    theme.save(fig, out)
    return counts


# --------------------------------------------------------------------------- #
# 网络图
# --------------------------------------------------------------------------- #
def network(
    G: "nx.Graph",
    out: str | Path,
    title: str = "",
    node_type: Optional[Dict[str, str]] = None,
    node_value: Optional[Dict[str, float]] = None,
    value_label: str = "",
    label_top: int = 40,
    figsize: Tuple[float, float] = (7.2, 6.2),
    seed: int = 42,
    min_size: float = 45,
    max_size: float = 620,
    cmap: str = "RdBu_r",
    edge_alpha: float = 0.35,
) -> None:
    """通用网络图：节点大小∝度，颜色可分类或按连续值映射。"""
    theme.setup_style()
    has_bar = bool(node_value) and not node_type
    fig = plt.figure(figsize=figsize)
    ax = fig.add_axes([0.01, 0.04, 0.88 if has_bar else 0.98, 0.88])
    if G.number_of_nodes() == 0:
        ax.text(0.5, 0.5, "空网络", ha="center", va="center")
        ax.axis("off")
        theme.save(fig, out)
        return

    n = G.number_of_nodes()
    pos = _layout(G, seed=seed)

    segs, widths, colors = [], [], []
    for u, v, d in G.edges(data=True):
        segs.append([pos[u], pos[v]])
        w = float(d.get("weight", 0.5))
        widths.append(0.35 + 1.9 * max(0.0, min(1.0, w)))
        colors.append("#9aa3ad")
    ax.add_collection(LineCollection(segs, linewidths=widths, colors=colors, alpha=edge_alpha, zorder=1))

    deg = dict(G.degree())
    dmax = max(deg.values()) if deg else 1
    if not dmax:
        dmax = 1  # 全孤立节点图（无边）时避免除零
    nodes = list(G.nodes())
    sizes = [min_size + (max_size - min_size) * (deg[v] / dmax) ** 0.85 for v in nodes]
    xs = [pos[v][0] for v in nodes]
    ys = [pos[v][1] for v in nodes]

    legend_handles = []
    if node_type:
        cats = sorted({node_type.get(v, "other") for v in nodes})
        color_map = {c: theme.TYPE_COLORS.get(c, theme.CYCLE[i % len(theme.CYCLE)]) for i, c in enumerate(cats)}
        node_colors = [color_map[node_type.get(v, "other")] for v in nodes]
        ax.scatter(xs, ys, s=sizes, c=node_colors, edgecolors="white", linewidths=0.6, zorder=2)
        cn = {"compound": "成分", "target": "靶点", "pathway": "通路", "herb": "药材"}
        legend_handles = [
            mpatches.Patch(color=color_map[c], label=cn.get(c, c)) for c in cats
        ]
        sc = None
    elif node_value:
        vals = np.array([node_value.get(v, np.nan) for v in nodes], dtype=float)
        sc = ax.scatter(xs, ys, s=sizes, c=vals, cmap=cmap, edgecolors="white", linewidths=0.6, zorder=2)
        if value_label:
            cax = fig.add_axes([0.905, 0.30, 0.017, 0.42])
            cb = fig.colorbar(sc, cax=cax)
            cb.set_label(value_label, fontsize=8)
            cb.ax.tick_params(labelsize=7)
    else:
        sc = ax.scatter(xs, ys, s=sizes, c=theme.PALETTE["blue"], edgecolors="white", linewidths=0.6, zorder=2)

    # 标签：小图全标，大图只标前 label_top 个（按度）
    to_label = sorted(nodes, key=lambda v: -deg[v])[:label_top] if n > label_top else nodes
    fs = _label_font(n)

    # 深色节点用白字，浅色节点用黑字 + 白色描边，避免"黑底黑字"
    dark_nodes = set()
    if node_value:
        vmax = np.nanmax(vals) if np.isfinite(vals).any() else 1.0
        vmin = np.nanmin(vals) if np.isfinite(vals).any() else 0.0
        cm = plt.get_cmap(cmap)
        for v in nodes:
            val = node_value.get(v, np.nan)
            if not np.isfinite(val):
                continue
            t = 0.0 if vmax == vmin else (val - vmin) / (vmax - vmin)
            r, g, b, _ = cm(t)
            if 0.299 * r + 0.587 * g + 0.114 * b < 0.5:
                dark_nodes.add(v)
    elif node_type:
        dark_nodes = set()

    # 收紧画布：按节点包围盒 + 留白设定范围，避免 spring 布局造成的大片空白
    px_all = [pos[v][0] for v in nodes]
    py_all = [pos[v][1] for v in nodes]
    xmin, xmax, ymin, ymax = min(px_all), max(px_all), min(py_all), max(py_all)
    padx = max((xmax - xmin) * 0.10, 1e-3)
    pady = max((ymax - ymin) * 0.10, 1e-3)
    ax.set_xlim(xmin - padx, xmax + padx)
    ax.set_ylim(ymin - pady, ymax + pady)

    _place_labels(ax, fig, pos, nodes, to_label, deg, sizes, dark_nodes, fs)

    ax.set_aspect("equal")
    ax.axis("off")
    ax.margins(0.05)
    if title:
        fig.suptitle(title, fontsize=11, y=0.975)
    if legend_handles:
        ax.legend(handles=legend_handles, loc="lower right", frameon=True, framealpha=0.85, fontsize=7.5,
                  borderpad=0.5, labelspacing=0.4)
    theme.save(fig, out)


# --------------------------------------------------------------------------- #
# 富集图
# --------------------------------------------------------------------------- #
def enrich_bar(
    frames: Dict[str, pd.DataFrame],
    out: str | Path,
    top: int = 10,
    title: str = "GO 功能富集",
) -> None:
    """GO 三类（BP/CC/MF）横向条形图，clusterProfiler 风格。"""
    theme.setup_style()
    keys = [k for k in ("GO_BP", "GO_CC", "GO_MF") if k in frames and not frames[k].empty]
    if not keys:
        keys = [k for k, v in frames.items() if not v.empty][:1]
    if not keys:
        return
    fig, axes = plt.subplots(1, len(keys), figsize=(4.0 * len(keys), 0.30 * top * len(keys) ** 0.2 + 2.2),
                             squeeze=False)
    for i, key in enumerate(keys):
        ax = axes[0][i]
        df = frames[key].head(top).iloc[::-1]
        if df.empty:
            ax.axis("off")
            continue
        vals = -np.log10(np.clip(df["p_adjust"].values, 1e-300, 1))
        bars = ax.barh(range(len(df)), vals, color=theme.CYCLE[i % len(theme.CYCLE)], alpha=0.85,
                       edgecolor="none", height=0.68)
        ax.set_yticks(range(len(df)))
        ax.set_yticklabels([theme.wrap(t, 42) for t in df["description"]], fontsize=6.8)
        ax.set_xlabel(r"$-\log_{10}(q)$", fontsize=8)
        ax.set_title(frames[key]["category_cn"].iloc[0] if "category_cn" in df else key, fontsize=9)
        for b, cnt in zip(bars, df["gene_count"].values):
            ax.text(b.get_width() * 1.01, b.get_y() + b.get_height() / 2, str(int(cnt)),
                    va="center", fontsize=6.5, color="#444444")
        ax.grid(axis="x", ls=":", lw=0.5, alpha=0.5)
        ax.set_axisbelow(True)
    fig.suptitle(title, fontsize=11, y=1.01)
    fig.tight_layout()
    theme.save(fig, out)


def enrich_bubble(
    df: pd.DataFrame,
    out: str | Path,
    top: int = 20,
    title: str = "KEGG 通路富集",
) -> None:
    """气泡图：x=GeneRatio，点大小=基因数，颜色=−log10(q)。"""
    theme.setup_style()
    if df.empty:
        return
    d = df.head(top).iloc[::-1].copy()
    y = np.arange(len(d))
    v = -np.log10(np.clip(d["p_adjust"].values, 1e-300, 1))
    sizes = 18 + 190 * (d["gene_count"].values - d["gene_count"].min() + 1) / (
        d["gene_count"].max() - d["gene_count"].min() + 1
    )
    fig, ax = plt.subplots(figsize=(6.2, 0.36 * len(d) + 1.8))
    sc = ax.scatter(d["gene_ratio"], y, s=sizes, c=v, cmap="viridis", edgecolors="#333333",
                    linewidths=0.5, alpha=0.92)
    ax.set_yticks(y)
    ax.set_yticklabels([theme.wrap(t, 34) for t in d["description"]], fontsize=7)
    ax.set_xlabel("GeneRatio", fontsize=8.5)
    ax.set_title(title, fontsize=10.5)
    ax.grid(axis="x", ls=":", lw=0.5, alpha=0.55)
    ax.set_axisbelow(True)
    cb = fig.colorbar(sc, ax=ax, fraction=0.04, pad=0.02)
    cb.set_label(r"$-\log_{10}(q)$", fontsize=8)
    cb.ax.tick_params(labelsize=7)
    # 大小图例
    for cnt in sorted({int(d["gene_count"].min()), int(np.median(d["gene_count"])), int(d["gene_count"].max())}):
        ax.scatter([], [], s=18 + 190 * (cnt - d["gene_count"].min() + 1) / (
            d["gene_count"].max() - d["gene_count"].min() + 1), c="#888888", label=str(cnt),
            edgecolors="#333333", linewidths=0.5)
    ax.legend(title="基因数", loc="lower right", frameon=True, fontsize=6.5, title_fontsize=7,
              labelspacing=0.7, borderpad=0.5)
    fig.tight_layout()
    theme.save(fig, out)


def hub_bar(
    df: pd.DataFrame,
    out: str | Path,
    metric: str = "mcc",
    title: str = "",
) -> None:
    """枢纽基因排序条形图（默认 MCC），右侧标注 degree。"""
    theme.setup_style()
    if df.empty:
        return
    d = df.iloc[::-1]
    fig, ax = plt.subplots(figsize=(4.6, 0.32 * len(d) + 1.4))
    vals = d[metric].values.astype(float)
    ax.barh(range(len(d)), vals, color=theme.PALETTE["red"], alpha=0.85, height=0.65)
    ax.set_yticks(range(len(d)))
    ax.set_yticklabels(d["node"], fontsize=8)
    ax.set_xlabel(metric.upper() if metric != "mcc" else "MCC score", fontsize=8.5)
    if title:
        ax.set_title(title, fontsize=10)
    for i, (v, dg) in enumerate(zip(vals, d["degree"].values)):
        ax.text(v * 1.01 + max(vals) * 0.01, i, f"degree={int(dg)}", va="center", fontsize=6.5, color="#555555")
    ax.set_xlim(0, max(vals) * 1.28 if max(vals) > 0 else 1)
    ax.grid(axis="x", ls=":", lw=0.5, alpha=0.5)
    ax.set_axisbelow(True)
    fig.tight_layout()
    theme.save(fig, out)


# --------------------------------------------------------------------------- #
# 处方分析图
# --------------------------------------------------------------------------- #
def rx_freq_bar(df: pd.DataFrame, out: str | Path, top: int = 25, title: str = "药物频次统计") -> None:
    theme.setup_style()
    d = df.head(top).iloc[::-1]
    fig, ax = plt.subplots(figsize=(5.2, 0.30 * len(d) + 1.5))
    ax.barh(range(len(d)), d["count"].values, color=theme.PALETTE["navy"], alpha=0.85, height=0.66)
    ax.set_yticks(range(len(d)))
    ax.set_yticklabels(d["herb"].tolist(), fontsize=8)
    ax.set_xlabel("出现频次", fontsize=8.5)
    ax.set_title(title, fontsize=10.5)
    for i, (c, r) in enumerate(zip(d["count"].values, d.get("freq", pd.Series([0] * len(d))).values)):
        ax.text(c + max(d["count"]) * 0.01, i, f"{int(c)} ({r:.1%})" if r else str(int(c)),
                va="center", fontsize=6.5, color="#555555")
    ax.set_xlim(0, max(d["count"]) * 1.18)
    ax.grid(axis="x", ls=":", lw=0.5, alpha=0.5)
    ax.set_axisbelow(True)
    fig.tight_layout()
    theme.save(fig, out)


def rx_rules_scatter(df: pd.DataFrame, out: str | Path, top: int = 30, title: str = "关联规则") -> None:
    theme.setup_style()
    if df.empty:
        return
    d = df.head(top)
    fig, ax = plt.subplots(figsize=(5.4, 4.2))
    sc = ax.scatter(d["support"], d["confidence"], s=30 + 120 * (d["lift"] - d["lift"].min() + 1e-9) /
                    (d["lift"].max() - d["lift"].min() + 1e-9), c=d["lift"], cmap="plasma",
                    edgecolors="#333333", linewidths=0.5, alpha=0.9)
    ax.set_xlabel("支持度 (Support)", fontsize=8.5)
    ax.set_ylabel("置信度 (Confidence)", fontsize=8.5)
    ax.set_title(title, fontsize=10.5)
    ax.grid(ls=":", lw=0.5, alpha=0.5)
    ax.set_axisbelow(True)
    cb = fig.colorbar(sc, ax=ax, fraction=0.04, pad=0.02)
    cb.set_label("提升度 (Lift)", fontsize=8)
    cb.ax.tick_params(labelsize=7)
    for _, r in d.head(6).iterrows():
        ax.annotate(f"{r['antecedent']}→{r['consequent']}", (r["support"], r["confidence"]),
                    fontsize=5.6, xytext=(3, 3), textcoords="offset points", color="#333333")
    fig.tight_layout()
    theme.save(fig, out)


def dendrogram(linkage, labels: Sequence[str], out: str | Path, title: str = "药物聚类树") -> None:
    from scipy.cluster.hierarchy import dendrogram as _dend

    theme.setup_style()
    fig, ax = plt.subplots(figsize=(6.4, 0.26 * len(labels) + 1.6))
    _dend(linkage, labels=list(labels), orientation="right", ax=ax,
          color_threshold=0, above_threshold_color="#3C5488")
    ax.set_xlabel("Jaccard 距离", fontsize=8.5)
    ax.set_title(title, fontsize=10.5)
    ax.tick_params(axis="y", labelsize=7)
    fig.tight_layout()
    theme.save(fig, out)


# --------------------------------------------------------------------------- #
# 标签避让（出版级网络图的关键：不让中心节点标签糊成一团）
# --------------------------------------------------------------------------- #
def _text_width_pt(text: str, fs: float) -> float:
    """估算文本宽度（pt）：CJK 全角按 1.0em，拉丁按 0.56em。"""
    w = 0.0
    for ch in str(text):
        w += 1.0 if ord(ch) > 0x2E7F else 0.56
    return w * fs


def _label_font(n: int) -> float:
    if n <= 40:
        return 7.6
    if n <= 80:
        return 6.8
    if n <= 150:
        return 5.8
    return 5.0


def _place_labels(
    ax,
    fig,
    pos: Dict,
    nodes: Sequence,
    to_label: Sequence,
    deg: Dict,
    sizes: Sequence,
    dark_nodes: set,
    fs: float,
    max_iter: int = 300,
) -> None:
    """标签沿径向外推 + 两两避让，保证密集区文字不互相压住。"""
    if not to_label:
        return

    fig.canvas.draw()
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    bbox = ax.get_window_extent()
    dx_per_pt = (x1 - x0) / max(bbox.width, 1.0)
    dy_per_pt = (y1 - y0) / max(bbox.height, 1.0)

    size_of = dict(zip(nodes, sizes))
    cx = float(np.mean([pos[v][0] for v in nodes]))
    cy = float(np.mean([pos[v][1] for v in nodes]))

    items = []
    for v in to_label:
        name = str(v)
        px, py = pos[v]
        r_pt = math.sqrt(max(size_of.get(v, 100.0), 1.0) / math.pi)
        r_x, r_y = r_pt * dx_per_pt, r_pt * dy_per_pt
        w_x = (_text_width_pt(name, fs) + 2.0) * dx_per_pt
        h_y = (fs * 1.34 + 1.0) * dy_per_pt
        vx, vy = px - cx, py - cy
        norm = math.hypot(vx, vy)
        if norm < 1e-9:
            vx, vy, norm = 0.0, 1.0, 1.0
        ux, uy = vx / norm, vy / norm
        # 标签框沿径向的半宽 + 节点半径 = 标签锚点离圆心的距离（边缘刚好不压节点）
        r_eff = abs(ux) * r_x + abs(uy) * r_y
        ext = abs(ux) * w_x * 0.5 + abs(uy) * h_y * 0.5
        dist = (r_eff + ext) * 1.06
        ax_ = px + ux * dist
        ay_ = py + uy * dist
        items.append([name, ax_, ay_, w_x, h_y, px, py])
    items.sort(key=lambda it: deg.get(it[0], 0))

    for _ in range(max_iter):
        moved = False
        for i in range(len(items)):
            xi, yi, wi, hi = items[i][1], items[i][2], items[i][3], items[i][4]
            for j in range(i + 1, len(items)):
                xj, yj, wj, hj = items[j][1], items[j][2], items[j][3], items[j][4]
                ox = (wi + wj) * 0.5 - abs(xi - xj)
                oy = (hi + hj) * 0.5 - abs(yi - yj)
                if ox > 0 and oy > 0:
                    moved = True
                    if ox * hi < oy * wi:
                        push = (ox * 0.5 + 1e-12) * (1 if xi >= xj else -1)
                        items[i][1] = xi + push
                        items[j][1] = xj - push
                    else:
                        push = (oy * 0.5 + 1e-12) * (1 if yi >= yj else -1)
                        items[i][2] = yi + push
                        items[j][2] = yj - push
            xi, yi = items[i][1], items[i][2]
        # 把节点圆当障碍物：标签框压到节点上就沿径向外推
        node_circles = [
            (pos[v][0], pos[v][1], math.sqrt(max(size_of.get(v, 100.0), 1.0) / math.pi) * dx_per_pt)
            for v in nodes
        ]
        for it in items:
            lx, ly, w, h = it[1], it[2], it[3], it[4]
            for nx_, ny_, nr in node_circles:
                ex = max(abs(lx - nx_) - w * 0.5, 0.0)
                ey = max(abs(ly - ny_) - h * 0.5, 0.0)
                if math.hypot(ex, ey) < nr:
                    vx, vy = lx - nx_, ly - ny_
                    nrm = math.hypot(vx, vy) or 1e-9
                    need = nr - math.hypot(ex, ey) + 0.004 * (x1 - x0)
                    it[1] = lx + vx / nrm * need
                    it[2] = ly + vy / nrm * need
                    moved = True
        if not moved:
            break

    texts = []
    for name, lx, ly, w, h, px, py in items:
        t = ax.text(
            lx,
            ly,
            name,
            fontsize=fs,
            ha="center",
            va="center",
            color="#101214",
            zorder=6,
            path_effects=[patheffects.withStroke(linewidth=2.4, foreground="white")],
        )
        t._anchor = (lx, ly)  # type: ignore[attr-defined]
        texts.append(t)

    _center_texts(ax, fig, texts)


def _layout(G: "nx.Graph", seed: int = 42) -> Dict[str, tuple]:
    """分连通片的布局：最大片放中间用 Kamada-Kawai（比 spring 舒展），
    其余小片/孤立点按大小排布在外圈，避免"一圈孤点 + 中间一团"。"""
    comps = sorted(nx.connected_components(G), key=len, reverse=True)
    pos: Dict[str, tuple] = {}
    if not comps:
        return pos

    main = G.subgraph(comps[0])
    if main.number_of_nodes() > 2:
        try:
            p0 = nx.kamada_kawai_layout(main)
        except Exception:
            p0 = nx.spring_layout(main, seed=seed, iterations=300)
    else:
        p0 = nx.spring_layout(main, seed=seed)
    xs = [v[0] for v in p0.values()] or [0.0]
    ys = [v[1] for v in p0.values()] or [0.0]
    scale = max(max(xs) - min(xs), max(ys) - min(ys), 1e-6)
    p0 = {k: ((v[0]) / scale, (v[1]) / scale) for k, v in p0.items()}
    pos.update(p0)

    rest = comps[1:]
    if not rest:
        return pos
    # 外圈半径：主图半宽 ~0.5，留出间隙
    ring_r = 0.78
    for idx, comp in enumerate(rest):
        sub = G.subgraph(comp)
        if sub.number_of_nodes() == 1:
            ang = 2 * math.pi * idx / max(len(rest), 1)
            pos[next(iter(comp))] = (ring_r * math.cos(ang), ring_r * math.sin(ang))
            continue
        psub = nx.spring_layout(sub, seed=seed, iterations=200)
        sx = [v[0] for v in psub.values()]
        sy = [v[1] for v in psub.values()]
        srange = max(max(sx) - min(sx), max(sy) - min(sy), 1e-6)
        shrink = 0.16 / srange if srange > 0.16 else 1.0
        ang = 2 * math.pi * idx / max(len(rest), 1)
        cx, cy = ring_r * math.cos(ang), ring_r * math.sin(ang)
        for k, v in psub.items():
            pos[k] = (cx + (v[0] - (max(sx) + min(sx)) / 2) * shrink,
                      cy + (v[1] - (max(sy) + min(sy)) / 2) * shrink)
    return pos


def _center_texts(ax, fig, texts: Sequence, passes: int = 2) -> None:
    """把文本真正摆到锚点上（ha/va=center 在部分 CJK 字体下会偏移半个字宽）。"""
    if not texts:
        return
    for _ in range(passes):
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        inv = ax.transData.inverted()
        for t in texts:
            try:
                bb = t.get_window_extent(renderer=renderer)
            except Exception:
                continue
            ax_, ay_ = t._anchor  # type: ignore[attr-defined]
            px, py = ax.transData.transform((ax_, ay_))
            cx, cy = (bb.x0 + bb.x1) / 2.0, (bb.y0 + bb.y1) / 2.0
            if abs(px - cx) < 0.6 and abs(py - cy) < 0.6:
                continue
            nx, ny = inv.transform((px + (px - cx), py + (py - cy)))
            t.set_position((nx, ny))


def rx_attribute_panels(df: pd.DataFrame, out: str | Path, top: int = 10,
                        title: str = "高频药物性味归经分布") -> None:
    """三面板条形图：性味 / 归经 / 功效分类 的频次占比（按出现次数加权）。"""
    theme.setup_style()
    if df is None or df.empty:
        return
    dims = [("性味", "性味（四气五味）"), ("归经", "归经"), ("功效分类", "功效分类")]
    dims = [(k, lbl) for k, lbl in dims if (df["dimension"] == k).any()]
    if not dims:
        return
    n = len(dims)
    fig, axes = plt.subplots(1, n, figsize=(4.4 * n + 0.6, 3.9), squeeze=False)
    colors = [theme.PALETTE["red"], theme.PALETTE["navy"], theme.PALETTE["green"]]
    for idx, (key, lbl) in enumerate(dims):
        ax = axes[0, idx]
        d = df[df["dimension"] == key].head(top).iloc[::-1]
        total = d["count"].sum() or 1
        vals = d["count"].values.astype(float)
        ax.barh(range(len(d)), vals, color=colors[idx % len(colors)], alpha=0.86, height=0.66)
        ax.set_yticks(range(len(d)))
        ax.set_yticklabels(d["value"].tolist(), fontsize=8)
        ax.set_xlabel("频次（按使用次数加权）", fontsize=8)
        ax.set_title(lbl, fontsize=10)
        ax.set_xlim(0, max(vals) * 1.28 if max(vals) > 0 else 1)
        for i, (v, n_h) in enumerate(zip(vals, d["n_herbs"].values)):
            ax.text(v + max(vals) * 0.015, i, f"{int(v)}（{int(n_h)}味）", va="center", fontsize=6.6,
                    color="#555555")
        ax.grid(axis="x", ls=":", lw=0.5, alpha=0.5)
        ax.set_axisbelow(True)
    fig.suptitle(title, fontsize=11, y=1.01)
    fig.tight_layout()
    theme.save(fig, out)


def similarity_heatmap(matrix, clusters, out: str | Path,
                       title: str = "方剂 Jaccard 相似度矩阵（按类方簇排序）") -> None:
    """方剂×方剂 Jaccard 相似度热图；按类方簇排序，簇号标在坐标轴上。"""
    theme.setup_style()
    if matrix is None or matrix.empty:
        return
    labels = matrix.attrs.get("labels") or list(matrix.index)
    fid_to_label = dict(zip(matrix.index, labels))
    order = list(matrix.index)
    cluster_map = {}
    if clusters is not None and not clusters.empty and "cluster" in clusters.columns:
        cluster_map = dict(zip(clusters["formula_id"], clusters["cluster"]))
        order = sorted(order, key=lambda f: (cluster_map.get(f, 0), f))
    mat = matrix.loc[order, order].values.astype(float)
    n = len(order)
    fig, ax = plt.subplots(figsize=(max(5.0, 0.34 * n + 1.8), max(4.6, 0.34 * n + 1.6)))
    im = ax.imshow(mat, cmap="YlOrRd", vmin=0.0, vmax=1.0, aspect="equal")
    ax.set_xticks(range(n))
    ax.set_yticks(range(n))
    tick_labels = [f"{fid_to_label.get(f, f)}" for f in order]
    if cluster_map:
        tick_labels = [f"[{cluster_map.get(f, '-')}] {fid_to_label.get(f, f)}" for f in order]
    ax.set_xticklabels(tick_labels, rotation=90, fontsize=6.2)
    ax.set_yticklabels(tick_labels, fontsize=6.2)
    if n <= 22:
        for i in range(n):
            for j in range(n):
                v = mat[i, j]
                if i != j and v > 0:
                    ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=5.6,
                            color="white" if v > 0.6 else "#333333")
    # 簇分隔线
    if cluster_map:
        cl = [cluster_map.get(f, 0) for f in order]
        for k in range(1, n):
            if cl[k] != cl[k - 1]:
                ax.axhline(k - 0.5, color="#3C5488", lw=0.7, ls="-")
                ax.axvline(k - 0.5, color="#3C5488", lw=0.7, ls="-")
    ax.set_title(title, fontsize=10.5, pad=10)
    cb = fig.colorbar(im, ax=ax, fraction=0.045, pad=0.03)
    cb.set_label("Jaccard 相似度", fontsize=8)
    cb.ax.tick_params(labelsize=7)
    fig.tight_layout()
    theme.save(fig, out)


# --------------------------------------------------------------------------- #
# 网络邻近度零分布图
# --------------------------------------------------------------------------- #
def proximity_null_plot(
    null_values: Sequence[float],
    observed: float,
    out: str | Path,
    xlabel: str = "统计量",
    title: str = "随机置换零分布",
    obs_label: str = "观测值",
) -> None:
    """随机置换零分布直方图 + 观测值标线（网络邻近度 z/p 的可视化依据）。"""
    theme.setup_style()
    vals = np.asarray([v for v in null_values if np.isfinite(v)], dtype=float)
    fig, ax = plt.subplots(figsize=(5.4, 3.5))
    if vals.size:
        ax.hist(vals, bins=min(40, max(10, int(np.sqrt(vals.size)))), color=theme.PALETTE["grey"],
                alpha=0.75, edgecolor="white", linewidth=0.4, density=True)
    if np.isfinite(observed):
        ax.axvline(observed, color=theme.PALETTE["red"], lw=1.8, ls="-")
        ymax = ax.get_ylim()[1] if ax.get_ylim()[1] > 0 else 1.0
        ax.annotate(f"{obs_label} = {observed:.3f}", xy=(observed, ymax * 0.92),
                    xytext=(6, 0), textcoords="offset points", fontsize=8,
                    color=theme.PALETTE["red"], va="top")
    ax.set_xlabel(xlabel, fontsize=8.5)
    ax.set_ylabel("概率密度", fontsize=8.5)
    ax.set_title(title, fontsize=10)
    ax.grid(axis="y", ls=":", lw=0.5, alpha=0.5)
    ax.set_axisbelow(True)
    fig.tight_layout()
    theme.save(fig, out)


# --------------------------------------------------------------------------- #
# 性味归经组合（PCCMM）条形图
# --------------------------------------------------------------------------- #
def rx_combo_bar(df: pd.DataFrame, out: str | Path, top: int = 15,
                 title: str = "高频性-味-归经组合（方剂覆盖率）") -> None:
    """性味归经组合的方剂覆盖数横向条形图（优先画 性-味-归经，不足时退回 性-味）。"""
    theme.setup_style()
    if df is None or df.empty:
        return
    sub = df[df["dimension"] == "性-味-归经"] if (df["dimension"] == "性-味-归经").any() else df
    d = sub.head(top).iloc[::-1]
    if d.empty:
        return
    fig, ax = plt.subplots(figsize=(5.8, 0.32 * len(d) + 1.5))
    ax.barh(range(len(d)), d["n_formulas"].values.astype(float),
            color=theme.PALETTE["navy"], alpha=0.85, height=0.66)
    ax.set_yticks(range(len(d)))
    ax.set_yticklabels(d["combo"].astype(str), fontsize=8)
    maxv = float(d["n_formulas"].max()) if len(d) else 1.0
    for i, (nf, freq) in enumerate(zip(d["n_formulas"].values, d["formula_freq"].values)):
        ax.text(float(nf) + maxv * 0.015, i, f"{int(nf)} 首（{float(freq) * 100:.1f}%）",
                va="center", fontsize=6.8, color="#555555")
    ax.set_xlim(0, maxv * 1.35 if maxv > 0 else 1)
    ax.set_xlabel("含该属性组合的方剂数", fontsize=8.5)
    if title:
        ax.set_title(title, fontsize=10)
    ax.grid(axis="x", ls=":", lw=0.5, alpha=0.5)
    ax.set_axisbelow(True)
    fig.tight_layout()
    theme.save(fig, out)


# --------------------------------------------------------------------------- #
# 双口径对比（全量 vs 剔除复核成分）
# --------------------------------------------------------------------------- #
def review_compare(rows: Sequence[Tuple[str, int, int]], out: str | Path, footer: str = "") -> None:
    """每个核心指标一对柱：全量口径 vs 剔除复核成分。

    rows: [(指标名, 全量值, 剔除复核值), ...]
    """
    theme.setup_style()
    rows = [(str(k), int(a), int(b)) for k, a, b in rows]
    if not rows:
        return
    ncols = min(4, len(rows))
    nrows = int(math.ceil(len(rows) / ncols))
    fig, axes = plt.subplots(nrows, ncols, figsize=(2.55 * ncols + 0.6, 2.5 * nrows + (0.75 if footer else 0.45)))
    axes = np.atleast_1d(axes).ravel()
    for ax, (label, a, b) in zip(axes, rows):
        ax.bar([0, 1], [a, b], width=0.62,
               color=[theme.PALETTE["navy"], theme.PALETTE["green"]], alpha=0.9)
        ax.set_xticks([0, 1])
        ax.set_xticklabels(["全量口径", "剔除复核"], fontsize=7)
        ax.set_title(label, fontsize=9)
        top = max(a, b, 1)
        ax.set_ylim(0, top * 1.30)
        for x, v in enumerate([a, b]):
            ax.text(x, v + top * 0.035, f"{v}", ha="center", va="bottom", fontsize=7.2)
        ax.tick_params(axis="y", labelsize=6.5)
        ax.grid(axis="y", ls=":", lw=0.5, alpha=0.5)
        ax.set_axisbelow(True)
    for ax in axes[len(rows):]:
        ax.axis("off")
    if footer:
        fig.text(0.5, 0.015, footer, ha="center", fontsize=7.5, color="#555555")
    fig.suptitle("全量口径 vs 剔除复核成分：核心指标对比", fontsize=11)
    fig.tight_layout(rect=(0, 0.05 if footer else 0.0, 1, 0.95))
    theme.save(fig, out)
