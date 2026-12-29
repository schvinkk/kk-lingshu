# 示例

三个可以直接跑的例子。都不需要改代码。

## 1 最小网络药理学：复方 → 疾病

```bash
lingshu np demo --disease "diabetic nephropathy" --out ./demo_out
open demo_out/report.html
```

内置数据包是"黄芪 + 丹参"（14 个成分、302 条成分-靶点、173 个靶点基因），靶点来自 PubChem 结构 + ChEMBL pChEMBL ≥ 5 的人源实测活性。跑完你会拿到：

- 韦恩图（成分靶点 ∩ 疾病靶点 = 50）
- PPI 网络（STRING，50 节点 / 414 边），枢纽基因 TP53、AKT1、NFKB1、STAT3…
- GO/KEGG 富集（本地超几何 + BH）
- 成分-靶点-通路网络
- `methods_zh.md` / `methods_en.md`：数字已填好的方法学段落
- `cytoscape/`：想在 Cytoscape 里继续排版，直接导入 `ppi.graphml`

## 2 处方分析：30 首安神方

```bash
lingshu rx run --input lingshu/data/formulas_insomnia.csv --out ./rx_out
```

得到频次图、共现网络、关联规则气泡图、Jaccard 聚类树，以及 `处方分析结果.xlsx`（6 个 sheet）。

想换成自己的数据，只要满足"长表两列：方剂 id + 药名"即可：

```csv
formula_id,herb
F01,人参
F01,白术
```

## 3 批量 + 网页界面（v0.2）

```bash
# 批量：写一份 jobs.csv（name, herbs, disease），一次跑多组
printf 'name,herbs,disease\n黄芪-丹参,黄芪、丹参,diabetic nephropathy\n黄芪单药,黄芪,diabetic nephropathy\n' > jobs.csv
lingshu np batch --spec jobs.csv --out ./batch_out --hub-method consensus

# 网页界面：浏览器里点按钮
lingshu ui
```

## 4 用自备的 TCMSP 导出表

```bash
# 1) 在 TCMSP 网页检索并导出 ingredients / targets 两张表（xlsx 或 csv 都行）
# 2) 转成数据包
lingshu data import --files tcmsp_ingredients.xlsx tcmsp_targets.xlsx \
  --source TCMSP --out ./my_pack

# 3) 指定药材与疾病跑流程
lingshu np run --pack ./my_pack --herbs 黄芪,丹参 \
  --disease "diabetic nephropathy" --out ./my_out

# 4) 想复现某篇论文的数字？把它的疾病靶点列表直接喂进来
lingshu np run --pack ./my_pack --herbs 黄芪,丹参 \
  --disease "diabetic nephropathy" --disease-genes ./genecards_export.txt --out ./repro_out
```

## 5 给 AI 用（JSON 模式）

```bash
lingshu --json np demo --disease "diabetic nephropathy" --out ./ai_out
# → {"out": "...", "report": "...", "counts": {...}, "figures": {...}}
```

Agent 拿到这个 JSON 就能读出产物路径、关键计数，再继续做解读或写方法学。仓库根目录的 `SKILL.md` 是技能说明。

## 6 离线重跑（数据源限流时）

```bash
LINGSHU_OFFLINE=1 lingshu np demo --out ./offline_out
```

只要有 `~/.lingshu/cache`，就不需要联网；缓存里同时记录了每个请求的 URL 与时间，`run_manifest.json` 会标注 `from_cache: true`。
