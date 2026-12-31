# flora：药用植物与中药资源研究

> 面向做**药材品质、栽培、种质、生态、代谢、微生物、保护、加工、组培、民族植物学**研究的同学和老师。
>
> 一句话：**把"一行一个样本"的表填好，一条命令得到统计结果、图、Word/HTML 报告与复现清单——每个数字都能回指某张表、某个检验，而不是模型编出来的。**

---

## 1. 它解决什么问题

中药资源方向的研究，卡点很少在"有没有数据"，而在**数据变成可发表结论的那一段**：

| 你可能正在这样做 | 问题 | flora 怎么做 |
| --- | --- | --- |
| Excel 里用 `T.TEST`、手点方差分析 | 检验选错、不做多重校正、效应量缺席，审稿人一问就崩 | 自动判正态/方差齐→选检验→给效应量与 95%CI→BH 校正 q 值 |
| 把 16S/代谢组数据丢给通用 AI 让它"分析一下" | 数字是生成的，来源不可查 | AI 只负责操作，统计全部由本地确定性代码算，输入表 SHA-256 写进清单 |
| 物种名各写各的（田七/三七/Panax notoginseng） | 汇总时对不上，专家一眼看出不严谨 | 统一正名归一，**低置信映射必须人工确认**，未收录就阻断，不猜物种 |
| 样品没有采集地坐标也写"产地适宜性" | 结论无法复现，属于硬伤 | 生态/栽培/保护类型**缺坐标直接阻断** |
| 环境图层不知道哪一版 | 别人重跑结果不同 | 强制记录图层来源、版本、分辨率 |
| 只在正文写"显著差异" | 说不清哪个指标、哪个检验、多大效应 | 报告里的每句话都能对上表名+检验名+统计量 |

---

## 2. 三个命令上手

```bash
# ① 建项目（目录 + 表格模板 + 使用说明）
lingshu flora init --project E:\Lingshu\我的药材研究 --type cultivation

# ② 填好表后先自检（不计算，只看能不能算）
lingshu flora check --samples 样本表_模板.xlsx --type cultivation

# ③ 正式运行（出表、图、Word、HTML、复现清单）
lingshu flora run --samples 样本表_模板.xlsx --type cultivation --project E:\Lingshu\我的药材研究
```

> **Windows 一律不要放 C 盘系统盘**。`--project` 指向 D:/E:/F: 盘；模板里的示例行（`synthetic=1`）请整行删除后再填自己的数据。

想看有哪些类型：

```bash
lingshu flora types
```

查物种名怎么归一：

```bash
lingshu flora species --query 田七
lingshu flora species --out 物种参考表.csv     # 导出内置参考表（78 条），可自行扩表
```

---

## 3. 12 个研究类型对照表

| 类型 | `--type` | 做什么 | 关键必填 | 主要输出 |
| --- | --- | --- | --- | --- |
| 分类与鉴定 | `taxonomy` | 条形码/形态鉴定结果的可靠性与物种归属 | `identification_method` | 条形码比对表、物种映射表 |
| 遗传多样性 | `genetics` | 居群 Na/Ne/Ho/He/PIC | 基因型表（个体×位点） | 遗传多样性表 |
| 生理与品质 | `physiology` | 处理/产地/时期对指标的影响 | `group` | 组间比较、相关、图 |
| 生态与适生区 | `ecology` | 环境—品质关系、适生性判定 | 坐标 + `env_source/version/resolution` | 适生模型系数、适生概率/包络评分、采样点图 |
| 栽培与种植 | `cultivation` | 施肥/密度/遮阴/灌溉/采收期效应 | `treatment` | 组间比较、相关、增长曲线 |
| 代谢与成分 | `metabolism` | 成分差异、基因—代谢物关联、通路富集 | — | 相关、富集表（需基因集） |
| 微生物组 | `microbiome` | α/β 多样性、群落结构差异 | 丰度表 | α 多样性、PERMANOVA、PCoA 图 |
| 育种与种质 | `breeding` | 种质/基因型间性状差异 | `genotype_group` | 组间比较、遗传多样性 |
| 保护与资源 | `conservation` | 分布现状与保护优先级**草案** | 坐标 | EOO/AOO 草案表 |
| 采收与加工 | `postharvest` | 干燥/炮制/贮藏对成分的影响 | `treatment` | 组间比较、相关 |
| 生物技术 | `biotech` | 组培/毛状根/悬浮细胞体系产量与成分 | `treatment` | 组间比较、增长曲线 |
| 民族植物学 | `ethnobotany` | 地方名—用途—基原的结构化整理 | `local_name` | 物种映射（三名锚定）、列联检验 |
| 通用 | `general` | 初步探索 | — | 描述统计、组间比较、相关 |

> 每种类型在报告里都自带**该类型的 AI 边界与验收判据**，不需要另外找规范。

---

## 4. 表格怎么填

`flora init` 生成的 `样本表_模板.xlsx` 里有四个 sheet：`填表说明`、`样本表`、`字段清单`、`错误码`。

### 4.1 一行一个样本

| 列 | 说明 | 必填 |
| --- | --- | --- |
| `sample_id` | 唯一编号，不可重复 | ✅ |
| `project_id` | 项目/批次标识 | ✅ |
| `species_name` | 拉丁名（推荐）；写不出就留空 | ✅ |
| `species_name_raw` | 中文名/地方名/商品名，用于归一与回显 | 建议 |
| `sample_part` | 根/茎/叶/花/果实/全株 | ✅ |
| `locality` | 产地（市/县） | 生态类必填 |
| `latitude` `longitude` | 十进制度，WGS84 | 生态/栽培/保护必填 |
| `altitude` | 海拔（m） | 建议 |
| `env_source` `env_version` `env_resolution` | 环境图层来源/版本/分辨率 | 生态必填 |
| `identification_method` | 形态/显微/DNA 条形码（标记与参考库） | 分类必填 |
| `group` / `treatment` / `genotype_group` | 分组或处理名，同类要一致 | 按类型 |
| `presence` | 适生建模用：1=出现，0=背景 | 可选（有则跑逻辑回归） |
| `synthetic` | 示例/演示数据填 1；真实数据留空或 0 | ✅ |
| `method` | 测定方法（HPLC/UV/称重/测序等） | 建议 |
| 指标列 | 每个测定指标一列，列名即指标名（如 `多糖_mg_g`、`株高_cm`） | 建议 |

### 4.2 附带表（可选，按类型）

| 参数 | 用途 | 格式 |
| --- | --- | --- |
| `--abundance` | 微生物组/成分丰度 | 行=样本，列=ASV/物种；或长表 `sample_id,taxon,count` |
| `--genotype` | 遗传多样性 | 行=个体，列含 `population` + 各位点（值 `A/T`） |
| `--references` | 条形码参考库 | `ref_species,ref_sequence` |
| `--gene-sets` | 通路富集 | JSON：`{"通路名": ["GENE1","GENE2"]}` |
| `--genes` | 差异基因列表 | txt，一行一个 |
| `--species-ref` | 自己的物种参考表 | `species_cn,latin,aliases,family` |

---

## 5. 门禁与错误码

运行前会走一遍门禁，**能拦就拦**，因为放过去就是论文里的硬伤。

| 错误码 | 触发 | 级别 |
| --- | --- | --- |
| `SAMPLE_ID_MISSING` | 缺 sample_id 或重复 | 阻断 |
| `SPECIES_NAME_UNRESOLVED` | 物种名在参考表里查不到 | 阻断 |
| `SPECIES_NAME_UNCONFIRMED` | 自动归一（别名/尾部匹配）得出，需人工确认 | 提醒 |
| `SPATIAL_UNVERIFIED` | 生态/栽培/保护类型缺坐标 | 阻断 |
| `ENV_LAYER_PROVENANCE_REQUIRED` | 缺环境图层来源/版本/分辨率 | 阻断 |
| `GROUP_FIELD_MISSING` | 该类型要求分组字段但缺失 | 阻断 |
| `SYNTHETIC_ISOLATION_VIOLATION` | 样本表里有 `synthetic=1` 的数据 | 阻断（`--allow-synthetic` 可放行演示） |
| `UNDER_POWERED` | 某组重复数 < 3 | 提醒（不输出显著性结论） |
| `METHOD_UNRECORDED` | 未填测定方法 | 提醒 |
| `TAXON_ID_MISSING` | 缺 taxon_id | 提醒 |
| `REFERENCE_VERSION_REQUIRED` / `LOW_CONFIDENCE` / `PROVENANCE_LOST` | 参考库版本、置信度、溯源字段问题 | 提醒 |

完整清单在每个项目模板的 `错误码` sheet 里。

---

## 6. 结果怎么读

```
results/cultivation_20260101_120000/
├─ flora报告.docx        ← 可改、可批注、可转 PDF（导师要改的就是这份）
├─ flora报告.html        ← 双击用浏览器打开，图文一页看完
├─ flora结果.xlsx        ← 每张统计表一个 sheet
├─ flora_manifest.json   ← 复现清单：输入 SHA-256、参数、种子、跑过的块、跳过原因、限制
├─ figures/              ← 300dpi PNG + 可编辑 PDF/SVG
└─ tables/*.csv          ← 单表 CSV，方便二次作图
```

报告固定七节：**一页速览 → 数据与门禁 → 方法 → 结果 → 限制与 AI 边界 → 复现与溯源 → 本类型验收判据**。

读的时候盯三处：

1. **一页速览**只列达到 `q<0.05` 的结果，且明确写"无因果含义"；
2. **结果**里每张表都有检验方法、p、q、效应量与 n；
3. **限制**里会诚实写出没做的事（没背景点、没参考库、没基因集、样本量不足）。

---

## 7. 和 AI 助手一起用（推荐给不会装环境的同学）

**把仓库链接 + 数据 + 需求一起发给支持代码执行的 AI 助手**，用这段话开头：

```text
请按 https://github.com/schvinkk/kk-lingshu 的 docs/flora使用说明.md 帮我做药用植物数据分析：
1) 克隆并安装灵素（不要装到 C 盘，装到 E 盘）；
2) 用 lingshu flora init 建项目，按我提供的数据填样本表；
3) 先跑 lingshu flora check 把问题贴给我确认，再跑 flora run；
4) 把 flora_manifest.json 和报告里的数字逐条解释给我，不要自己编任何数字；
5) 如果门禁报错，告诉我该改哪一列、为什么。
我的数据：<附件>；研究类型：<cultivation/ecology/...>；我想回答的问题：<一句话>
```

AI 负责"操作 + 解释"，**数字由灵素算**。这样既能用上大模型的效率，又不会出现"AI 编了个 p 值"的事故。

---

## 8. 常见问题

**Q：我的物种参考表里没有这个药材怎么办？**
A：用 `--species-ref 我的.csv` 追加（列：`species_cn,latin,aliases,family`），或在 `species_name` 直接写拉丁名。工具不会猜。

**Q：只有 3 个重复，能算吗？**
A：能出描述统计，但会标 `UNDER_POWERED` 且不给显著性结论。这是为了保护你——审稿人一定会问重复数。

**Q：没有背景点，能出适生区吗？**
A：会退化为"环境包络 + 马氏距离"评分，并在报告里写明**不等同于 MaxEnt**。要真正的适生区模型，请提供 `presence=0` 的背景点。

**Q：没有参考序列库，能出物种鉴定吗？**
A：不能。条形码块会直接跳过并写"缺参考库，不得用最相似物种填补结论"。这是硬规则。

**Q：结果和 SPSS/R 对不上？**
A：先核对检验选择（正态性/方差齐性）与校正方法。灵素把检验方法写在表里；把 `flora_manifest.json` 和对应 CSV 发出来即可定位。

**Q：能直接写进论文吗？**
A：报告的方法段与结果表可直接改用；但**限制段必须保留**，且 `lingshu np audit` 那套"数字对回台账"的思路同样适用于 flora——所有数字都在 `tables/` 与 `flora_manifest.json` 里可核。

---

## 9. 明确不做的事

- 不做 AI 自动"判定"：不替你决定哪个产地更好、哪个处理更优、物种是什么。
- 不做没有输入的计算：没有参考库就不做鉴定，没有基因集就不做富集，没有背景点就不假装跑了 MaxEnt。
- 不替代正式评估：保护评估只出**草案**，不替代 IUCN 评估与专家评议。
- 不追求"覆盖多少研究方向"的标签，只看**每条结论能否追溯到物种鉴定依据、数据来源版本、样本溯源、统计方法与多重校正结果**。

---

## 10. 数据源与核实状态

见 [`docs/flora数据源登记.md`](flora数据源登记.md)。原则：**每个数据源登记名称、获取方式、许可证、版本/日期、字段映射、已知缺陷、核实状态；未核实的标准号与数据规模不写进代码与文档。**
