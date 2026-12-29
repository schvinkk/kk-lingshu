# 更新日志

本文件记录灵素每个公开版本的变化。版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## v0.2.0 — 2026-12-29

**主题：全能。** 把「拓扑指标只到 MCC」「只能一次跑一组」「只能用命令行」这三块短板补齐。

### 新增

- **cytoHubba 全套 12 项拓扑指标**：`degree`、`betweenness`、`bottleneck`、`closeness`、`clustering`、`eccentricity`、`radiality`、`stress`、`mcc`、`mnc`、`dmnc`、`epc` 全部写入 `tables/ppi_nodes.csv`（外加 `mcc_raw`）。
  - `stress` 由本工具自实现（networkx 3.7 已移除 `stress_centrality`），BFS-DAG 精确计数，n>400 自动跳过
  - `mnc` / `dmnc` 按 cytoHubba 定义在邻域诱导子图最大连通分量上计算
  - `eccentricity` 列存离心率倒数（方向与其他指标一致），`bottleneck` 为未归一化介数
- **`--hub-method`**：可选 12 个指标任一（默认 `mcc`），或 `consensus`——12 指标排名均值投票，对单指标偏差不敏感，推荐做论文主图
- **枢纽基因表补齐全部 12 个指标列**：`hub_genes.csv` 输出 `rank, node, <指标>, 全部拓扑指标, method`
- **批量分析 `lingshu np batch --spec jobs.csv --out ./batch`**：一份任务表跑多组「药材 × 疾病」，每组一个完整子目录，另出 `batch_summary.csv` / `.xlsx` 对比矩阵；单组失败不中断整批
- **多个疾病基因文件**：`--disease-genes a.txt b.csv c.xlsx`，新增 `--disease-merge union|intersection`；自动识别 txt / csv / xlsx 的基因列
- **本地网页界面 `lingshu ui`**（零依赖、全内联、数据不出本机）：网络药理学 + 处方分析两个页签，填表点按钮 → KPI 卡片 + 内嵌报告
- **`lingshu rx demo`**：一条命令用内置 30 首安神方跑处方分析
- 新增文档 `docs/批量与界面.md`；`docs/方法学.md` 第 5.2/5.3 节重写为 12 指标 + consensus 的完整口径
- 新增测试 8 条（拓扑指标、stress、DMNC、consensus、基因文件读取、UI 模块）；测试总数 38 条
- 新增 GitHub Actions CI（push / PR 自动跑离线测试，Python 3.9–3.12）

### 修复 / 改进

- `topology()` 输出列从 6 个扩充到 14 个，列顺序固定、空网络返回空表并保留列名
- `hub_genes()` 返回全部拓扑列（原先只回 degree/betweenness/closeness 三列）
- `lingshu np demo/run` 的帮助文本补齐新参数；`--version` 跟随 `config.VERSION`
- 网页界面并发保护：同一时刻只跑一个任务

---

## v0.1.0 — 2026-12-29

首个公开版本。

### 网络药理学
- 活性成分筛选（OB ≥ 30%、DL ≥ 0.18，缺失值保留并标记）
- 成分靶点（数据包 / ChEMBL 实测活性）、疾病靶点（Open Targets / 自备列表）
- 交集 + 韦恩图（2/3 集合，集合名用真实药名）
- PPI（STRING）+ MCC/MNC/EPC 等拓扑 + MCODE 模块
- GO（BP/CC/MF）与 KEGG 富集（超几何 + BH，背景集显式、可导出）
- 成分-靶点-通路（C-T-P）网络
- 8 张出版级图（PNG 300 dpi + PDF + SVG）、多 sheet Excel、`methods_zh.md` / `methods_en.md`、`run_manifest.json`（数据源 URL、抓取时间、参数、输出 sha256）
- Cytoscape 三件套（SIF / 节点属性 / 边属性 / GraphML）
- `lingshu data import` 导入 TCMSP 等导出表形成数据包
- 内置示例包 `demo_huangqi_danshen`（14 成分 / 302 对 / 173 基因）

### 处方分析
- 频次统计、高频药物共现网络、频繁项集（药对/角药）、Apriori 关联规则、Jaccard 层次聚类
- 4 张图 + Excel + HTML 报告；内置示例 `formulas_insomnia.csv`（30 首安神方）

### 工程
- `lingshu doctor` 数据源体检、`--json` 机器接口、`SKILL.md`（AI 技能说明）
- 30 条离线测试；`scripts/check_sources.py` 六源连通性检查