# 跨工具结果对照（benchmark）

> 版本：v0.17.0 起。对应代码：`lingshu/benchmark.py`、CLI `lingshu np benchmark`。相关：[复现与对照.md](复现与对照.md) · [证据分级与分层溯源.md](证据分级与分层溯源.md)

## 1. 能做什么

把灵素 `np` 的输出集合与其他平台/论文的参考结果做可复现的集合比较，回答「为什么我和 XX 平台结果不一样」「差在哪些基因上」这类审稿/答辩高频问题。

支持比较口径（`--kind`）：

| kind | 灵素取值 | 典型参考文件 |
| --- | --- | --- |
| `shared_targets`（默认） | `tables/shared_targets.csv` 的 `gene` | 其他平台/论文的共同靶点基因列表 |
| `disease_targets` | `tables/disease_targets.csv` 的 `gene` | GeneCards / OMIM / DisGeNET / Open Targets 导出的疾病基因 |
| `ppi_nodes` | `tables/ppi_nodes.csv` 的 `gene` | STRING 导出网络节点列表 |
| `hub_genes` | `tables/hub_genes.csv` 的 `gene` | 其他工具按相同/不同拓扑指标筛出的核心基因 |
| `compounds` | `tables/compounds.csv` 的 `name` | 其他平台筛出的活性成分名称（大小写不敏感） |

参考文件支持 `.csv` / `.xlsx` / `.txt`（单列基因列表或制表符表）。列名自动识别 `gene / Gene / gene_symbol / Gene.symbol / symbol / target / Target / gene_name` 等常见写法，也可 `--ref-col` 显式指定。

## 2. 用法

```bash
# 单个参考平台
lingshu np benchmark --run ./out \
  --ref "TCMNPAS=./ref_tcmnpas_shared_genes.csv" \
  --kind shared_targets --out ./benchmark

# 多个参考平台一次对比（--ref 可重复；名称可自定义）
lingshu np benchmark --run ./out \
  --ref "HerbiV=./herbiv_genes.xlsx" \
  --ref "BATMAN-TCM 2.0=./batman_genes.txt" \
  --kind shared_targets --out ./benchmark

# 比较疾病靶点（例如与 GeneCards 导出列表对比）
lingshu np benchmark --run ./out --ref "GeneCards=./genecards_genes.csv" \
  --kind disease_targets --out ./benchmark_disease

# 比较活性成分名单
lingshu np benchmark --run ./out --ref "TCMSP=./tcmsp_compounds.csv" \
  --kind compounds --out ./benchmark_compounds

# 机器可读 JSON
lingshu --json np benchmark --run ./out --ref "A=./a.csv" --out ./bench
```

## 3. 输出

| 文件 | 内容 |
| --- | --- |
| `benchmark_summary.csv` | 每个参考平台一行：`n_ours, n_ref, n_intersection, n_only_ours, n_only_ref, jaccard, overlap_coefficient, precision, recall, f1` |
| `benchmark_report.md` | 中文报告：汇总表、差异清单文件索引、结果解读提醒 |
| `交集_<平台>.txt` / `仅灵素_<平台>.txt` / `仅参考_<平台>.txt` | 差异基因/成分清单（每行一个） |
| `benchmark_manifest.json` | schema 1.1：我方输入表 / 每份参考文件 SHA-256、文件大小、规范化条目数、源研究运行参数/数据源摘要、参考集角色与指标解释边界 |

指标定义（集合 \(O\) 为灵素、\(R\) 为参考集）：

\[
\mathrm{Jaccard}=\frac{|O\cap R|}{|O\cup R|},\qquad
\text{重叠系数}=\frac{|O\cap R|}{\min(|O|,|R|)}
\]

\[
\text{Precision}=\frac{|O\cap R|}{|O|},\qquad
\text{Recall}=\frac{|O\cap R|}{|R|},\qquad
F_1=\frac{2PR}{P+R}
\]

**注意**：默认参考集只是对照集合，不自动视为金标准。Precision/Recall/F1 默认是集合一致性描述；只有参考集经独立专家、实验或公认标准验证并被明确指定为金标准时，才可解释为预测性能指标。多数平台互不隶属，Jaccard、重叠系数和差异清单通常更适合描述平台输出差异。

## 3.1 输入溯源与 Benchmark manifest（v0.60.1）

每次运行还会生成机器可读的 `benchmark_manifest.json`（schema 1.1），用于锁定本次比较实际使用的输入，而不是只保留一张相似度表：

| 字段 | 记录内容 |
| --- | --- |
| `ours_input` | 灵素结果表路径、SHA-256、规范化去重后的集合大小 |
| `source_run` | 原始 `run_manifest.json` 的 SHA-256、工具/版本、运行时间、参数、数据源和计数；缺少原始 manifest 时明确记录不可用 |
| `reference_inputs` | 每份参考文件的路径、SHA-256、字节大小、规范化后条目数及所选列口径 |
| `reference_role` | 默认固定为 `comparison_set_not_gold_standard` |
| `metric_interpretation` | 说明 Precision / Recall / F1 默认只是集合一致性描述 |

**重要解释边界：** 两个平台的结果集合重叠，不等于其中一个平台的预测准确率。只有参考集合由独立实验、专家共识或其他公认标准验证，并明确适合作为金标准时，Precision / Recall / F1 才能解释为预测性能指标。否则主要报告 Jaccard、重叠系数及具体差异清单。

## 4. 怎么和 TCMNPAS / HerbiV / BATMAN-TCM 2.0 对照

1. 在对方平台用**同一疾病名、同一药材/复方、同一阈值**（如 OB≥30%、DL≥0.18）跑一遍，导出共同靶点基因列表（CSV/Excel/TXT）；
2. 用 `lingshu np benchmark --ref "平台名=文件" --kind shared_targets` 对比；
3. 差异解读顺序：
   - **数据版本**：TCMSP 年份、SymMap 版本、疾病数据库抓取日期（灵素 `run_manifest.json` 已记录）；
   - **筛选口径**：OB/DL 阈值、是否做 DL 筛选（SymMap 自动包无 DL，Methods 会写明）、是否合并多药成分；
   - **靶点来源**：TCMSP 预测靶点 vs ChEMBL 实测活性 vs SymMap 关联；用 `tables/evidence_summary.csv` 看灵素证据等级；
   - **疾病靶点来源与数量**：Open Targets 评分前 N vs GeneCards 相关性分数阈值；
   - **基因名规范化**：HGNC symbol 大小写/别名（灵素已统一大写）。
4. 在论文中如实写：差异主要来自上述哪些口径，而不是简单声称「结果更好/更准」。

> 灵素**不内置、不抓取、不重新分发** TCMNPAS / HerbiV / BATMAN-TCM 2.0 的结果数据；参考文件由使用者按各自许可自行导出提供。此模块只做透明的集合比较。

## 5. 局限

1. 只做集合层面比较，不比较具体分数/排名/网络结构；需要逐项对照时可分别导出 `compounds`、`shared_targets`、`hub_genes` 多次比较。
2. 化合物名称匹配为大小写不敏感字符串匹配；不同平台对同物异名/盐型/苷元的命名差异会造成「不重叠」，需人工核对名称映射。
3. 参考文件为空、列名无法识别或只有一列时会退化取第一列；建议用 `--ref-col` 明确指定，避免误取。
4. Benchmark 不改变灵素自身结果，也不评价平台优劣。
