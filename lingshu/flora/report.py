"""flora 结果输出：图、HTML 报告、Word 报告与复现清单。

报告遵循 IMRaD 骨架，但**只汇报确定性统计结果**；任何一句话都能回指某张表或某个检验。
"""

from __future__ import annotations

from ..provenance import stamp_file

import base64
import datetime as _dt
import json
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from .. import config
from ..report import write_tables
from ..viz import theme
from .analyses import RunResult

FIG_DIR = "figures"


def _fig_dir(out: Path) -> Path:
    p = out / FIG_DIR
    p.mkdir(parents=True, exist_ok=True)
    return p


# ------------------------------------------------------------------ 图
def fig_group_means(run: RunResult, out: Path) -> List[str]:
    tab = run.tables.get("组间比较")
    if tab is None or tab.empty or "指标" not in tab.columns:
        return []
    theme.setup_style()
    import matplotlib.pyplot as plt

    rows = tab.head(8)
    n = len(rows)
    fig, axes = plt.subplots(1, n, figsize=(max(2.2 * n, 4), 3.0), squeeze=False)
    dcol = None
    for name in ("效应量",):
        if name in rows.columns:
            dcol = name
    for ax, (_, r) in zip(axes[0], rows.iterrows()):
        val = r.get(dcol) if dcol else None
        ax.bar([0], [0], color="white")
        ax.set_xticks([])
        txt = f"{r['指标']}\n{r['检验']}\np={r['p']:.3g}"
        if "q(BH)" in rows.columns and pd.notna(r.get("q(BH)")):
            txt += f"\nq={r['q(BH)']:.3g}"
        if val is not None and pd.notna(val):
            txt += f"\n效应量={val:.3g}"
            ax.bar([0], [float(val)], color=theme.PALETTE["blue"], width=0.6)
            ax.set_ylim(min(0, float(val) * 1.2), max(0.1, float(val) * 1.4))
        ax.text(0, 0, txt, ha="center", va="bottom", fontsize=6.5)
        ax.set_title(r["指标"], fontsize=7.5)
        ax.spines["left"].set_visible(False)
        ax.set_yticks([])
    fig.suptitle("各指标处理效应量（效应量越大差异越明显，不代表更优）", fontsize=8.5)
    paths = theme.save(fig, _fig_dir(out) / "fig1_effect_sizes")
    return [str(p) for p in paths if p.suffix == ".png"]


def fig_correlation(run: RunResult, out: Path) -> List[str]:
    tab = run.tables.get("相关性")
    if tab is None or tab.empty:
        return []
    cols = sorted(set(tab["变量A"]) | set(tab["变量B"]))
    if len(cols) < 2:
        return []
    mat = pd.DataFrame(np.eye(len(cols)), index=cols, columns=cols)
    for _, r in tab.iterrows():
        mat.loc[r["变量A"], r["变量B"]] = r["Spearman rho"]
        mat.loc[r["变量B"], r["变量A"]] = r["Spearman rho"]
    theme.setup_style()
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(max(4, 0.55 * len(cols) + 2), max(3.2, 0.5 * len(cols) + 1.4)))
    im = ax.imshow(mat.to_numpy(dtype=float), cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(cols))); ax.set_yticks(range(len(cols)))
    ax.set_xticklabels(cols, rotation=45, ha="right", fontsize=6.5)
    ax.set_yticklabels(cols, fontsize=6.5)
    for i in range(len(cols)):
        for j in range(len(cols)):
            v = mat.iloc[i, j]
            ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=5.5,
                    color="white" if abs(v) > 0.6 else "#333")
    fig.colorbar(im, ax=ax, shrink=0.8, label="Spearman ρ")
    ax.set_title("指标间相关矩阵（BH 校正后的显著性见 `相关性` 表）", fontsize=8.5)
    paths = theme.save(fig, _fig_dir(out) / "fig2_correlation")
    return [str(p) for p in paths if p.suffix == ".png"]


def fig_alpha(run: RunResult, out: Path) -> List[str]:
    if "α多样性组间比较" not in run.tables or "α多样性" not in run.tables:
        return []
    theme.setup_style()
    import matplotlib.pyplot as plt
    adf = run.tables["α多样性"]
    met = [m for m in ("shannon", "simpson", "observed", "chao1") if m in adf.columns]
    fig, axes = plt.subplots(1, len(met), figsize=(2.6 * len(met), 3.0), squeeze=False)
    for ax, m in zip(axes[0], met):
        ax.boxplot(pd.to_numeric(adf[m], errors="coerce").dropna(), widths=0.4,
                   medianprops={"color": theme.PALETTE["red"]})
        ax.set_title({"shannon": "Shannon", "simpson": "Simpson", "observed": "Observed OTU/ASV",
                      "chao1": "Chao1"}.get(m, m), fontsize=8)
    fig.suptitle("α 多样性（组间检验结果见 `α多样性组间比较` 表）", fontsize=8.5)
    paths = theme.save(fig, _fig_dir(out) / "fig3_alpha_diversity")
    return [str(p) for p in paths if p.suffix == ".png"]


def fig_pcoa(run: RunResult, out: Path) -> List[str]:
    tab = run.tables.get("β多样性_PCoA")
    if tab is None or tab.empty:
        return []
    theme.setup_style()
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(3.6, 3.2))
    ax.scatter(tab["PCo1"], tab["PCo2"], s=22, color=theme.PALETTE["blue"], edgecolor="white", linewidth=0.4)
    ex1 = tab["explained_PCo1"].iloc[0] if "explained_PCo1" in tab.columns else None
    ex2 = tab["explained_PCo2"].iloc[0] if "explained_PCo2" in tab.columns else None
    ax.set_xlabel(f"PCo1 ({ex1 * 100:.1f}%)" if ex1 == ex1 and ex1 is not None else "PCo1")
    ax.set_ylabel(f"PCo2 ({ex2 * 100:.1f}%)" if ex2 == ex2 and ex2 is not None else "PCo2")
    ax.set_title("β 多样性 PCoA（Bray-Curtis）", fontsize=8.5)
    paths = theme.save(fig, _fig_dir(out) / "fig4_pcoa")
    return [str(p) for p in paths if p.suffix == ".png"]


def fig_suitability(run: RunResult, out: Path, df: Optional[pd.DataFrame] = None) -> List[str]:
    tab = run.tables.get("适生概率")
    if tab is None or tab.empty:
        tab = run.tables.get("环境包络评分")
    if tab is None or tab.empty:
        return []
    theme.setup_style()
    import matplotlib.pyplot as plt
    if "probability" in tab.columns:
        fig, ax = plt.subplots(figsize=(3.8, 3.0))
        ax.hist(tab["probability"], bins=12, color=theme.PALETTE["green"], edgecolor="white")
        ax.axvline(0.5, color=theme.PALETTE["red"], linestyle="--", linewidth=0.8)
        ax.set_xlabel("适生概率（逻辑回归）"); ax.set_ylabel("样本数")
        ax.set_title("适生概率分布（虚线=0.5 阈值）", fontsize=8.5)
    else:
        fig, ax = plt.subplots(figsize=(3.8, 3.0))
        ax.hist(tab["马氏距离"], bins=12, color=theme.PALETTE["sand"], edgecolor="white")
        ax.set_xlabel("环境马氏距离（越小越接近已知产地环境）"); ax.set_ylabel("样本数")
        ax.set_title("环境包络评分（非 MaxEnt）", fontsize=8.5)
    paths = theme.save(fig, _fig_dir(out) / "fig5_suitability")
    return [str(p) for p in paths if p.suffix == ".png"]


def fig_map(run: RunResult, out: Path, df: pd.DataFrame) -> List[str]:
    if "latitude" not in df.columns or "longitude" not in df.columns:
        return []
    lat = pd.to_numeric(df["latitude"], errors="coerce")
    lon = pd.to_numeric(df["longitude"], errors="coerce")
    m = lat.notna() & lon.notna()
    if m.sum() < 2:
        return []
    theme.setup_style()
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(4.0, 3.4))
    ax.scatter(lon[m], lat[m], s=26, c=theme.PALETTE["navy"], alpha=0.85, edgecolor="white", linewidth=0.4)
    ax.set_xlabel("经度 (°E)"); ax.set_ylabel("纬度 (°N)")
    ax.set_title(f"采样点分布（n={int(m.sum())}）", fontsize=8.5)
    ax.grid(alpha=0.15, linewidth=0.4)
    paths = theme.save(fig, _fig_dir(out) / "fig0_sampling_map")
    return [str(p) for p in paths if p.suffix == ".png"]


def fig_growth(run: RunResult, out: Path, df: pd.DataFrame) -> List[str]:
    fits = run.blocks.get("growth_curve")
    if not isinstance(fits, dict):
        return []
    from .analyses import TIME_CANDIDATES
    tcol = next((c for c in TIME_CANDIDATES if c in df.columns), None)
    if not tcol:
        return []
    best = None
    for k, v in fits.items():
        if isinstance(v, dict) and v.get("best_r2"):
            if best is None or v["best_r2"] > best[1]["best_r2"]:
                best = (k, v)
    if not best:
        return []
    var, f = best
    theme.setup_style()
    import matplotlib.pyplot as plt
    x = pd.to_numeric(df[tcol], errors="coerce"); y = pd.to_numeric(df[var], errors="coerce")
    m = x.notna() & y.notna()
    fig, ax = plt.subplots(figsize=(3.8, 3.0))
    ax.scatter(x[m], y[m], s=20, color=theme.PALETTE["blue"], edgecolor="white", linewidth=0.4, label="观测")
    xs = np.linspace(float(x[m].min()), float(x[m].max()), 100)
    model = {mm["model"]: mm for mm in f.get("models", []) if mm.get("model")}
    if "logistic" in model and "params" in model["logistic"]:
        pr = model["logistic"]["params"]
        ys = pr["K"] / (1 + np.exp(-pr["r"] * (xs - pr["t0"])))
        ax.plot(xs, ys, color=theme.PALETTE["red"], linewidth=1.2, label=f"Logistic R²={model['logistic']['r2']:.3f}")
    elif "polynomial_deg2" in model:
        ax.plot(xs, np.polyval(model["polynomial_deg2"]["coef"], xs), color=theme.PALETTE["red"],
                linewidth=1.2, label=f"二次 R²={model['polynomial_deg2']['r2']:.3f}")
    ax.set_xlabel(tcol); ax.set_ylabel(var); ax.legend(frameon=False, fontsize=6.5)
    ax.set_title(f"{var} 随时间变化", fontsize=8.5)
    paths = theme.save(fig, _fig_dir(out) / "fig6_growth_curve")
    return [str(p) for p in paths if p.suffix == ".png"]


# ------------------------------------------------------------------ HTML
_CSS = """
body{font-family:-apple-system,"Segoe UI","Noto Sans CJK SC",sans-serif;max-width:960px;margin:28px auto;
padding:0 20px;color:#1f2328;line-height:1.65;font-size:14px;background:#fff}
h1{font-size:24px;border-bottom:2px solid #00A087;padding-bottom:8px;margin-bottom:4px}
h2{font-size:18px;margin-top:34px;border-left:4px solid #00A087;padding-left:10px}
h3{font-size:15px;margin-top:22px;color:#0b6b5c}
.sub{color:#6b7280;font-size:12.5px;margin-bottom:18px}
.card{background:#f6f9f8;border:1px solid #e2ece8;border-radius:8px;padding:12px 16px;margin:14px 0}
.warn{background:#fff8e6;border-color:#f0d9a8}
.block{background:#fdecec;border-color:#f3c2c2}
table{border-collapse:collapse;width:100%;margin:10px 0;font-size:12px}
th,td{border:1px solid #dde3e0;padding:5px 7px;text-align:left}
th{background:#eef5f2}
img{max-width:100%;margin:8px 0;border:1px solid #eee;border-radius:4px}
code{background:#f2f4f3;padding:1px 5px;border-radius:3px;font-size:12px}
.badge{display:inline-block;padding:1px 8px;border-radius:10px;font-size:11.5px;background:#e6f4ef;color:#0b6b5c}
.tag-block{background:#fdecec;color:#b42318}
.foot{margin-top:40px;color:#6b7280;font-size:12px;border-top:1px solid #eee;padding-top:12px}
ul.lim li{margin:3px 0}
"""


def _img_b64(p: str | Path) -> str:
    data = base64.b64encode(Path(p).read_bytes()).decode()
    return f"data:image/png;base64,{data}"


def _tbl(df: pd.DataFrame, max_rows: int = 20) -> str:
    if df is None or df.empty:
        return "<p class='sub'>（无数据）</p>"
    d = df.head(max_rows).copy()
    for c in d.columns:
        if d[c].dtype.kind == "f":
            d[c] = d[c].map(lambda v: f"{v:.4g}" if pd.notna(v) else "")
    html = ["<table><thead><tr>" + "".join(f"<th>{c}</th>" for c in d.columns) + "</tr></thead><tbody>"]
    for _, r in d.iterrows():
        html.append("<tr>" + "".join(f"<td>{'' if pd.isna(v) else v}</td>" for v in r) + "</tr>")
    html.append("</tbody></table>")
    if len(df) > max_rows:
        html.append(f"<p class='sub'>仅显示前 {max_rows} 行，完整数据见 <code>tables/</code> 与 Excel。</p>")
    return "".join(html)


def _methods_cn(run: RunResult, df: pd.DataFrame) -> str:
    st = run.study_type
    parts = [
        f"本研究按灵素 flora「{st.cn}」（`{st.key}`）分析模板执行。样本表共 {len(df)} 条记录，"
        f"字段 {df.shape[1]} 个。物种名先经正名归一（内置/用户参考表），归一依据与置信度见“物种映射”表；"
        f"未能归一的名称按阻断处理，不做推测。",
        "所有统计分析在本地完成，随机过程固定种子 "
        f"{run.provenance.get('seed')}，显著性水平 α={run.provenance.get('alpha')}，"
        "多重比较采用 Benjamini–Hochberg 校正并报告 q 值。",
    ]
    b = run.blocks
    if "group_effect" in b and isinstance(b["group_effect"], dict) and b["group_effect"].get("tests"):
        parts.append("组间比较：先做 Shapiro–Wilk 正态性检验与 Levene 方差齐性检验；两组按结果选用 Welch t 检验或 "
                     "Mann–Whitney U 检验，三组及以上选用单因素方差分析或 Kruskal–Wallis 检验，"
                     "效应量分别为 Cohen's d（含 95% CI）、秩二列相关、η² 或 ε²。")
    if "correlation" in b and isinstance(b["correlation"], dict) and b["correlation"].get("rows"):
        parts.append("相关分析：以 Spearman 秩相关为主（不要求正态），同时给出 Pearson r 作为敏感性参考，"
                     "相关系数 95% 置信区间用 Fisher z 变换估计，并对全部检验做 BH 校正。")
    if "diversity" in b and isinstance(b["diversity"], dict) and not b["diversity"].get("skipped"):
        parts.append("α 多样性：按丰度表计算 Observed、Shannon、Simpson 与 Chao1；"
                     "若提供分组，则对多样性指数重复组间检验流程。")
    if "community" in b and isinstance(b["community"], dict) and b["community"].get("permanova"):
        pm = b["community"]["permanova"]
        parts.append(f"β 多样性：基于 Bray–Curtis 距离做 PCoA，并用 PERMANOVA 检验分组差异"
                     f"（置换 {pm.get('permutations')} 次，随机种子 {pm.get('seed')}）。")
    if "genetic_diversity" in b and isinstance(b["genetic_diversity"], dict) and b["genetic_diversity"].get("table"):
        g = b["genetic_diversity"]
        parts.append(f"遗传多样性：基于 {g.get('loci_used')} 个位点、{g.get('n_individuals')} 个个体，"
                     "计算每位点的等位基因数（Na）、有效等位基因数（Ne）、观测杂合度（Ho）、"
                     "期望杂合度（He）与多态信息含量（PIC），按居群取均值。")
    if "suitability" in b and isinstance(b["suitability"], dict) and not b["suitability"].get("skipped"):
        s = b["suitability"]
        if s.get("model") == "logistic_regression":
            parts.append(f"适生性：以环境变量为自变量、出现/背景为因变量拟合逻辑回归（IRLS，含岭稳定项），"
                         f"以 AUC 评价判别力（AUC={s.get('auc'):.3f}）。该模型为线性可分性模型，"
                         "不等同于 MaxEnt 的生态位模型。")
        else:
            parts.append("适生性：未提供背景点，采用环境包络（各变量 5%–95% 分位）与马氏距离给出简化适生评分，"
                         "结果标为探索性，不等同于 MaxEnt/BIOMOD 输出。")
    if "barcode" in b and isinstance(b["barcode"], dict) and not b["barcode"].get("skipped"):
        parts.append("条形码比对：以 6-mer Jaccard 相似度对参考库逐条比较，"
                     "≥0.98 判为种级、0.95–0.98 判为属级、其余判为 unassigned；"
                     "该相似度为确定性替代指标，非 BLAST 最大相似度。")
    if "enrichment" in b and isinstance(b["enrichment"], dict) and not b["enrichment"].get("skipped"):
        parts.append("通路富集：超几何检验，背景为基因集并集，结果做 BH 校正。")
    if "draft_assessment" in b and isinstance(b["draft_assessment"], dict) and b["draft_assessment"].get("EOO_km2"):
        d = b["draft_assessment"]
        parts.append(f"分布区评估：分布点去重后以凸包估算 EOO（{d['EOO_km2']:.1f} km²），"
                     f"以 2×2 km 网格占用数估算 AOO（{d['AOO_km2']:.1f} km²），"
                     "并按 IUCN 准则 B/D 的阈值给出草案条目（非正式评估）。")
    parts.append(st.imrad_hint)
    return "\n".join(f"<p>{p}</p>" for p in parts if p)


def write_html(run: RunResult, df: pd.DataFrame, out: Path, *, title: str,
               inputs: Dict[str, str] | None = None, figures: List[str] | None = None,
               command: str = "") -> Path:
    out.mkdir(parents=True, exist_ok=True)
    st = run.study_type
    issues_block = [i for i in run.contract.issues if i.severity == "block"]
    issues_warn = [i for i in run.contract.issues if i.severity == "warn"]
    figs = figures or []
    ts = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")

    h = [f"<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><title>{title}</title>",
         f"<style>{_CSS}</style></head><body>"]
    h.append(f"<h1>{title}</h1>")
    h.append(f"<div class='sub'>灵素 Lingshu v{config.VERSION} · flora / {st.cn}（<code>{st.key}</code>）"
             f" · 生成于 {ts} · 样本 {len(df)} 条 · 物种 {df['species_name'].nunique() if 'species_name' in df else 0} 个</div>")

    if not run.ok:
        h.append("<div class='card block'><b>本次运行未通过门禁，未产出统计结果。</b><ul>")
        for i in issues_block:
            h.append(f"<li><code>{i.code}</code> {i.message}</li>")
        h.append("</ul></div>")

    # 一页速览
    h.append("<h2>一、一页速览</h2><div class='card'>")
    h.append(f"<p><b>研究类型：</b>{st.cn} —— {st.focus}</p>")
    errs = f"{len(issues_block)} 项阻断 / {len(issues_warn)} 项提醒" if run.contract.issues else "0 项阻断 / 0 项提醒"
    h.append(f"<p><b>门禁结果：</b>{errs}</p>")
    sig = []
    if run.ok:
        gt = run.tables.get("组间比较")
        if gt is not None and not gt.empty and "q(BH)" in gt.columns:
            hit = gt[(pd.to_numeric(gt["q(BH)"], errors="coerce") < 0.05)]
            for _, r in hit.head(5).iterrows():
                sig.append(f"{r['指标']}：{r['检验']} p={r['p']:.4g}，q={r['q(BH)']:.4g}")
        ct = run.tables.get("相关性")
        if ct is not None and not ct.empty and "q(BH)" in ct.columns:
            hit = ct[(pd.to_numeric(ct["q(BH)"], errors="coerce") < 0.05) &
                     (pd.to_numeric(ct["Spearman rho"], errors="coerce").abs() >= 0.3)]
            for _, r in hit.head(5).iterrows():
                sig.append(f"{r['变量A']} ↔ {r['变量B']}：ρ={r['Spearman rho']:.3f}，q={r['q(BH)']:.4g}")
        h.append("<p><b>达到 q&lt;0.05 的统计结果（前 5 条，均无因果含义）：</b></p><ul>")
        h.extend([f"<li>{s}</li>" for s in sig] or ["<li>无达到校正阈值的组间差异或相关。</li>"])
        h.append("</ul>")
    h.append("</div>")

    # 数据与门禁
    h.append("<h2>二、数据与门禁</h2>")
    if run.contract.issues:
        rows = pd.DataFrame([{"级别": i.severity, "错误码": i.code, "说明": i.message,
                              "行": i.row if i.row is not None else ""} for i in run.contract.issues])
        h.append(_tbl(rows, 40))
    else:
        h.append("<p>全部样本通过门禁校验。</p>")
    if run.contract.normalization:
        nm = pd.DataFrame([{"原始名": v["raw"], "标准名": v["standard"], "依据": v["basis"],
                            "置信度": v["confidence"]} for v in run.contract.normalization.values()])
        h.append("<h3>物种正名归一</h3>")
        h.append("<p class='sub'>置信度 low/medium 的条目须人工确认后回写样本表；未确认前不得作为最终物种结论。</p>")
        h.append(_tbl(nm, 40))

    # 方法
    h.append("<h2>三、方法</h2>")
    h.append(_methods_cn(run, df))

    # 结果
    h.append("<h2>四、结果</h2>")
    if figs:
        for f in figs:
            cap = Path(f).stem.replace("fig", "图 ").replace("_", " ")
            h.append(f"<img src='{_img_b64(f)}' alt='{cap}'/><div class='sub'>{cap}</div>")
    order = ["描述统计", "物种构成", "组间比较", "相关性", "列联表", "列联检验", "α多样性", "α多样性组间比较",
             "PERMANOVA", "β多样性_PCoA", "遗传多样性", "条形码比对", "物种映射", "适生模型系数",
             "适生概率", "环境包络评分", "增长曲线拟合", "保护评估草案", "通路富集"]
    for name in order:
        t = run.tables.get(name)
        if t is None or t.empty:
            continue
        h.append(f"<h3>{name}</h3>")
        h.append(_tbl(t, 25))
    if run.skipped:
        h.append("<h3>未执行的统计块（如实记录）</h3><ul class='lim'>")
        h.extend([f"<li><code>{s}</code></li>" for s in run.skipped])
        h.append("</ul>")

    # 限制
    h.append("<h2>五、限制与 AI 边界</h2>")
    h.append("<div class='card warn'><b>本报告的结论边界</b><ul class='lim'>")
    for l in run.limitations:
        h.append(f"<li>{l}</li>")
    h.append("</ul><b>AI 边界</b><ul class='lim'>")
    for a in st.ai_boundary:
        h.append(f"<li>{a}</li>")
    h.append("</ul></div>")

    # 复现
    h.append("<h2>六、复现与溯源</h2>")
    prov = run.provenance
    h.append("<div class='card'><p><b>命令：</b><code>" + (command or "lingshu flora run ...") + "</code></p>")
    h.append(f"<p><b>参数：</b>study_type={prov.get('study_type')}，alpha={prov.get('alpha')}，seed={prov.get('seed')}</p>")
    if inputs:
        h.append("<p><b>输入文件（SHA256）：</b></p><ul class='lim'>")
        for k, v in inputs.items():
            h.append(f"<li>{k}: <code>{v}</code></li>")
        h.append("</ul>")
    h.append("</div>")

    # 验收
    h.append("<h2>七、本类型的验收判据（自检）</h2><ul class='lim'>")
    for a in st.acceptance:
        h.append(f"<li>{a}</li>")
    h.append("</ul>")

    # 规范三件套：English Summary / 圆桌评审 / 与裸 AI 的对比
    from ..report_standards import ai_compare_rows, html_table, roundtable_rows
    n_sp = int(df["species_name"].nunique()) if "species_name" in df else 0
    en = (f"This report presents a deterministic {st.key} analysis of {len(df)} records covering {n_sp} species. "
          f"Input gate check: {len(issues_block)} blocking and {len(issues_warn)} warning issues. ")
    if run.ok:
        en += (f"{len(sig)} result(s) reached BH-adjusted q < 0.05; "
               + ("; ".join(sig[:3]) + ". " if sig else "no significant between-group difference or correlation was detected. "))
    en += (f"Skipped analysis blocks: {len(run.skipped)}. All statistics are recomputable from the input table with "
           "recorded parameters and seed; results are statistical associations, not causal or clinical conclusions.")
    h.append("<h2>八、English Summary</h2><div class='card'>" + f"<p>{en}</p></div>")
    h.append("<h2>九、圆桌评审（分角色自审）</h2>")
    h.append(html_table(roundtable_rows("flora"), ("角色", "本报告替用户看了什么", "仍需人工判断")))
    h.append("<h2>十、与裸 AI 的对比</h2>")
    h.append(html_table(ai_compare_rows("flora"), ("方面", "只用裸 AI 的常见风险", "灵素的做法")))
    h.append(f"<div class='foot'>灵素 Lingshu v{config.VERSION} · 本报告由确定性统计流程生成，"
             "所有数值可由输入表复算；不包含 AI 生成的结论性判断。</div>")
    h.append("</body></html>")
    p = out / "flora报告.html"
    p.write_text("\n".join(h), encoding="utf-8")
    stamp_file(p)
    return p


# ------------------------------------------------------------------ DOCX
def write_docx(run: RunResult, df: pd.DataFrame, out: Path, *, title: str,
               figures: List[str] | None = None) -> Optional[Path]:
    try:
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml.ns import qn
        from docx.shared import Cm, Pt
    except Exception:
        return None

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")

    t = doc.add_heading(title, level=0)
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    st = run.study_type
    p = doc.add_paragraph(f"灵素 Lingshu v{config.VERSION}｜flora / {st.cn}（{st.key}）｜"
                          f"{_dt.datetime.now():%Y-%m-%d %H:%M}")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for r in p.runs:
        r.font.size = Pt(9)

    def add_table(name: str, limit: int = 18):
        d = run.tables.get(name)
        if d is None or d.empty:
            return
        doc.add_heading(name, level=3)
        sub = d.head(limit).copy()
        for c in sub.columns:
            if sub[c].dtype.kind == "f":
                sub[c] = sub[c].map(lambda v: f"{v:.4g}" if pd.notna(v) else "")
        table = doc.add_table(rows=1, cols=len(sub.columns))
        table.style = "Light Grid Accent 1"
        for i, c in enumerate(sub.columns):
            table.rows[0].cells[i].text = str(c)
        for _, r in sub.iterrows():
            cells = table.add_row().cells
            for i, v in enumerate(r):
                cells[i].text = "" if pd.isna(v) else str(v)
        if len(d) > limit:
            doc.add_paragraph(f"（完整数据见 Excel 与 tables/ 目录，共 {len(d)} 行）").runs[0].font.size = Pt(8)

    doc.add_heading("一、一页速览", level=1)
    if not run.ok:
        doc.add_paragraph("本次运行未通过门禁，未产出统计结果。以下为阻断项：")
        for i in run.contract.issues:
            if i.severity == "block":
                doc.add_paragraph(f"{i.code}：{i.message}", style="List Bullet")
    else:
        doc.add_paragraph(f"研究类型：{st.cn} —— {st.focus}")
        doc.add_paragraph(f"样本 {len(df)} 条，物种 {df['species_name'].nunique() if 'species_name' in df else 0} 个，"
                          f"门禁 {'通过' if run.ok else '未通过'}。")

    doc.add_heading("二、方法", level=1)
    for line in _methods_cn(run, df).replace("<p>", "").split("</p>"):
        if line.strip():
            doc.add_paragraph(line.strip())

    doc.add_heading("三、结果", level=1)
    if figures:
        for f in figures:
            try:
                doc.add_picture(f, width=Cm(15.2))
                doc.add_paragraph(Path(f).stem).alignment = WD_ALIGN_PARAGRAPH.CENTER
            except Exception:
                pass
    for name in ["描述统计", "物种构成", "组间比较", "相关性", "列联检验", "α多样性", "α多样性组间比较",
                 "PERMANOVA", "遗传多样性", "条形码比对", "物种映射", "适生模型系数", "适生概率",
                 "环境包络评分", "增长曲线拟合", "保护评估草案", "通路富集"]:
        add_table(name)

    doc.add_heading("四、限制与 AI 边界", level=1)
    for l in run.limitations:
        doc.add_paragraph(l, style="List Bullet")
    for a in st.ai_boundary:
        doc.add_paragraph(a, style="List Bullet")

    doc.add_heading("五、复现信息", level=1)
    prov = run.provenance
    doc.add_paragraph(f"study_type={prov.get('study_type')}；alpha={prov.get('alpha')}；seed={prov.get('seed')}；"
                      f"行数={prov.get('n_rows')}；列数={prov.get('n_cols')}")

    out.mkdir(parents=True, exist_ok=True)
    p = out / "flora报告.docx"
    doc.save(p)
    stamp_file(p)
    return p


# ------------------------------------------------------------------ 清单
def write_manifest(run: RunResult, out: Path, *, title: str, inputs: Dict[str, str],
                   command: str, output_files: List[str]) -> Path:
    prov = run.provenance
    manifest = {
        "tool": "lingshu",
        "version": config.VERSION,
        "module": "flora",
        "title": title,
        "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "study_type": prov.get("study_type"),
        "params": {"alpha": prov.get("alpha"), "seed": prov.get("seed")},
        "inputs": inputs,
        "contract": {"ok": run.ok, "n_samples": run.contract.n_samples,
                     "issues": [i.as_dict() for i in run.contract.issues],
                     "species_normalization_count": len(run.contract.normalization)},
        "blocks_run": list(run.blocks.keys()),
        "blocks_skipped": run.skipped,
        "tables": {k: int(len(v)) for k, v in run.tables.items()},
        "limitations": run.limitations,
        "ai_boundary": run.study_type.ai_boundary,
        "command": command,
        "outputs": output_files,
    }
    out.mkdir(parents=True, exist_ok=True)
    p = out / "flora_manifest.json"
    p.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def save_all(run: RunResult, df: pd.DataFrame, out: str | Path, *, title: str,
             inputs: Dict[str, str], command: str = "") -> Dict[str, object]:
    """一次性落盘：表、图、HTML、DOCX、manifest。"""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    tables = {k: v for k, v in (run.tables or {}).items() if v is not None and not v.empty}
    if not tables:
        tables = {"说明": pd.DataFrame([{
            "提示": "本次运行未通过门禁，未产出统计结果",
            "阻断项": "；".join(f"{i.code}: {i.message}" for i in run.contract.blocks) or "—",
        }])}
    paths = write_tables(tables, out, "flora结果.xlsx")
    figs: List[str] = []
    figs += fig_map(run, out, df)
    figs += fig_group_means(run, out)
    figs += fig_correlation(run, out)
    figs += fig_alpha(run, out)
    figs += fig_pcoa(run, out)
    figs += fig_suitability(run, out, df)
    figs += fig_growth(run, out, df)
    html = write_html(run, df, out, title=title, inputs=inputs, figures=figs, command=command)
    docx = write_docx(run, df, out, title=title, figures=figs)
    outputs = [str(p) for p in figs] + [str(html)] + ([str(docx)] if docx else []) + \
              [str(out / "flora结果.xlsx")]
    man = write_manifest(run, out, title=title, inputs=inputs, command=command, output_files=outputs)
    return {"excel": paths.get("_excel"), "html": html, "docx": docx, "manifest": man, "figures": figs}
