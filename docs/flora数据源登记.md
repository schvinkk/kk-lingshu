# flora 数据源与标准登记

> 规则（策划书第六部分）：每个数据源记录**名称、获取方式、许可证、版本/日期、字段映射、已知缺陷、核实状态**；
> 标注【待核实】的条目**不得直接写进论文**，使用前请自行确认并在此文件更新核实结果。

---

## 1. 内置参考数据（随包发布）

| 名称 | 内容 | 获取方式 | 许可证 | 版本 | 核实状态 | 已知缺陷 |
| --- | --- | --- | --- | --- | --- | --- |
| `lingshu/data/flora_species_cn.csv` | 78 条常用药用植物：中文正名 / 拉丁名 / 别名 / 科 | 随仓库分发，人工整理 | MIT（与项目一致） | 2026-12 | 中文名—拉丁名对应按《中国药典》2020 年版药材名与通行异名整理，**逐条待与药典原文核对**【待核实】 | 只覆盖常用种；命名人（authority）未收录；变种/栽培品种未细分；部分异名（如 *Polygonum multiflorum* → *Reynoutria multiflora*）按药典口径保留旧名 |
| `lingshu/data/herb_properties_cn.csv` 等 | 处方分析用性味归经、别名表 | 同上 | MIT | 既有版本 | 已用于 rx 模块 | 与 flora 无直接关系 |

**使用建议**：涉及分类学争议的物种，一律以你所在单位认可的《中国植物志》/Flora of China/POWO 口径为准，用 `--species-ref` 覆盖内置表。

---

## 2. 可接入的外部数据源（用于生态、分类、保护）

| 数据源 | 用途 | 获取方式 | 许可证 | 版本记录方式 | 核实状态 |
| --- | --- | --- | --- | --- | --- |
| WorldClim 2.1 | 气候图层（19 个生物气候变量） | <https://www.worldclim.org> 下载 GeoTIFF | 官方标注 CC BY 4.0 风格许可【待核实具体条款】 | 在样本表 `env_version=2.1`、`env_resolution=30 arc-sec` 中显式记录 | 未内置，需用户自行下载并按点位取值 |
| SRTM / ASTER GDEM | 海拔 | USGS / NASA 分发 | 公共领域 / 需署名【待核实】 | `env_source` 记录 | 同上 |
| GBIF | 物种分布点（occurrence） | API / 批量下载 | 各数据集许可不一（CC0 / CC BY / CC BY-NC），**必须逐数据集记录** | 下载 DOI + 日期 | 未内置；若接入，`locality` 与 `latitude/longitude` 必须保留原始精度与来源 DOI |
| NCBI GenBank / BOLD | 条形码参考序列 | 公开下载 | 公共数据，使用需遵守各自条款 | `--references` 表中记录 accession 与下载日期 | 未内置（避免随包分发第三方序列） |
| 中国植物志 / Flora of China | 分类核对 | 网站/纸本 | 版权归各自出版方【待核实】 | 引用条目号 | 仅作为人工核对依据，**不随包分发** |
| IUCN Red List Categories and Criteria v3.1 | 保护评估阈值（EOO/AOO/种群） | <https://www.iucnredlist.org> 公开 PDF | 引用使用 | 版本 v3.1（2012） | 阈值口径已按公开版本实现：EOO<2000 km²、AOO<10 km²；**正式评估仍需专家评议** |

---

## 3. 计算口径登记（避免"同一名词两种算法"）

| 指标 | 本工具口径 | 依据 | 备注 |
| --- | --- | --- | --- |
| Shannon 指数 | \(H'=-\sum p_i\ln p_i\)，自然对数 | 群落生态学习惯 | 用 log2 会得到不同数值，报告已注明用 ln |
| Simpson 指数 | \(1-\sum p_i^2\)（Gini-Simpson） | 同上 | 不是 \(1/\sum p_i^2\)（那是 Hill 数） |
| Chao1 | 仅当 \(f_2>0\) 用 \(S_{obs}+f_1^2/(2f_2)\)，否则用 \(S_{obs}+f_1(f_1-1)/2\) | Chao 1984 | 稀疏样本偏低，报告标注 |
| Bray-Curtis | \(\sum\lvert x_i-y_i\rvert/\sum(x_i+y_i)\) | 常用 | 组成数据首选 |
| PERMANOVA | Anderson 2001 的 pseudo-F，置换检验 | 同上 | n 小时 p 有下限（等价划分数决定），已在结果中给出 `min_achievable_p` |
| He / Ho / PIC | Nei 期望杂合度、观测杂合度、Botstein PIC | 群体遗传学通行定义 | 位点 < 5 时结论不稳，报告标注 |
| Cohen's d | 合并标准差版本，含 95% CI | Cohen 1988 | 两组比较且满足正态时使用 |
| η² / ε² | 方差分析 / Kruskal-Wallis 的效应量 | 通行做法 | 三组及以上 |
| BH-FDR | Benjamini–Hochberg 1995 | 多重校正 | 所有成组检验统一校正 |
| 适生性 | 有背景点：IRLS 逻辑回归 + AUC；无背景点：环境包络（5%–95%）+ 马氏距离 | 通用统计 | **明确不等同于 MaxEnt/BIOMOD** |
| EOO / AOO | 凸包面积（等距投影近似）/ 2×2 km 网格占用 × 4 km² | IUCN 准则 B | 平面近似，报告注明 |

---

## 4. 未接入但用户常问的

| 需求 | 现状 | 建议路径 |
| --- | --- | --- |
| MaxEnt / biomod2 适生区建模 | 未内置（重依赖、需 Java/R） | 用 flora 输出 `tables/` 的 presence/环境表，在 MaxEnt 里跑；或用 `presence` 列让 flora 跑逻辑回归做基线 |
| 系统发育树构建 | 未内置 | 用 MEGA/RAxML 建树，flora 只做多样性统计 |
| 代谢物注释（mzCloud 等） | 未内置 | 先用仪器厂商软件注释，flora 只做下游统计 |
| 品种审定 / 推广建议 | 明确不做 | 需田间区域试验与审定程序 |

---

## 5. 更新记录

| 日期 | 变更 |
| --- | --- |
| 2026-12-31 | 首版登记：内置物种表 78 条、12 类研究类型的计算口径、外部数据源许可证状态 |
