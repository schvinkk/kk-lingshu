---
name: lingshu
description: 中药网络药理学（成分-靶点-通路）与中药处方分析（频次/关联规则/聚类/共现网络）的开源分析引擎。当用户要求做网络药理学分析、复现某篇中药网络药理学论文的流程、从药材/复方/药对出发找潜在靶点与通路、或做中医处方用药规律数据挖掘（频次统计、Apriori 关联规则、聚类、共现网络）并需要出版级图表时使用。
---

# 灵素 Lingshu —— 中药网络药理学与处方分析

## 这个技能解决的问题

用户（多为中药学/中西医结合方向的研究生、临床医生、科研人员）通常说：

- "帮我做黄芪-丹参治疗糖尿病肾病的网络药理学"
- "我要复现这篇论文的分析流程，图要能改"
- "我有一批方剂，想做用药规律分析，出频次图和关联规则"

**不要给流程、不要给教程、不要只写代码片段。** 直接调用 CLI 跑出结果，再交付图、表、报告与方法学段落。

## 前置检查（每次会话第一次调用前）

```bash
lingshu doctor          # 或 pip show lingshu 确认已安装
```
若显示 `command not found`：`pip install -e <仓库路径>`。若某组件 `FAIL`，按提示处理（多为网络受限），并**明确告知用户**哪一步降级了。

## 网络药理学标准调用

```bash
lingshu --json np run \
  --pack <数据包目录或内置包名> \
  --herbs 黄芪,丹参 \
  --disease "diabetic nephropathy" \
  --out ./out
```

关键参数：

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--pack` | `demo_huangqi_danshen` | 用户自己的 TCMSP 导出请先 `lingshu data import` |
| `--herbs` | 整包 | 中文名，逗号分隔；药对/复方直接列全 |
| `--disease` | `type 2 diabetes mellitus` | 必须是 Open Targets 能检索到的疾病名（英文） |
| `--disease-genes` | 无 | 用户提供 GeneCards/OMIM 导出列表时优先用这个，更贴近论文 |
| `--ob` / `--dl` | 30 / 0.18 | 论文通行阈值 |
| `--ppi-score` | 400 | STRING 置信度 ×1000 |
| `--hub-n` | 10 | 枢纽基因个数（MCC 排序） |
| `--fdr` | 0.05 | BH 校正阈值 |

## 处方分析调用

```bash
lingshu --json rx run --input formulas.csv --out ./rx_out \
  --min-support 0.10 --min-confidence 0.60 --top 40
```

输入支持长表（`formula_id,formula_name,herb`）或宽表（每行一个方剂、每列一味药）。

## 数据导入

```bash
lingshu data import --files ingredients.xlsx targets.xlsx --source TCMSP --out ./my_pack
```
自动识别 `MOL ID / Molecule Name / OB (%) / DL / Gene Name / Herb` 等列名。识别失败时，先 `head` 看列名，把列名改成标准名再导入，**不要**手工编造数据。

## 产物（交付给用户时必须说明路径）

- `out/report.html` —— 单文件报告，图内嵌，直接可看
- `out/methods_zh.md` / `methods_en.md` —— 方法学段落，数字已自动填好
- `out/网络药理学结果.xlsx` —— 多 sheet 汇总
- `out/figures/*.png|pdf|svg` —— 每张图 3 种格式（300 dpi + 矢量）
- `out/tables/*.csv` —— 全部明细
- `out/cytoscape/*` —— SIF/节点/边/GraphML，供 Cytoscape 复核
- `out/run_manifest.json` —— 数据源、参数、版本、时间

## 硬性规则

1. **不许编造**：任何靶点、p 值、通路、模块都必须来自工具实际输出。工具失败就报失败，不要用"一般来说""通常会富集到"来填空。
2. **必须交代数据来源**：交付时说明用的是内置示例包、TCMSP 导入表还是 ChEMBL 实测活性；疾病靶点来自 Open Targets 还是用户列表。这三件事决定结论能不能写进论文。
3. **必须提示预测性质**：网络药理学结果是计算预测，需实验验证；不得表述为"证实了机制"。
4. **OB/DL 缺失不等于无效**：工具默认保留并标记（`ob_dl_missing`），解释结果时要说明这一点。
5. **p 值口径**：本工具用超几何 + BH，背景集为注释库全集，写在 `methods_zh.md` 里。不要声称与 Metascape/DAVID 的 p 值"完全一致"——背景集不同，数值必然有差异，这是正常现象。
6. **中药名用中文**：图表标签、报告叙述都用中文药名（黄芪、丹参），不要擅自改成拼音。

## 常见追问的处理

- "图能不能改颜色/字号" → 改 `lingshu/viz/theme.py` 的 `PALETTE` 和 `setup_style(font_size=)`；或让用户提供目标期刊要求。
- "能不能加分子对接" → 当前版本不提供，`docs/路线图` 里在 v0.2；不要假装能对接。
- "和 XX 软件结果不一样" → 先核对数据版本（TCMSP 年份）、阈值、背景集，再谈算法；参考 `docs/复现与对照.md`。
- "我要投英文期刊" → 交付 `methods_en.md`，图注用英文，标签保留拉丁学名 + 中文。
