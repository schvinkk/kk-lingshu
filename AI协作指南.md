# AI 协作指南：把仓库链接发给 AI，零安装完成科研 / 学习任务

> **仓库链接（直接复制）**：<https://github.com/schvinkk/kk-lingshu>
>
> 适用人群：不会安装 Python / 命令行的同学、老师、临床医生、科研人员；手里有处方数据、药味清单、疾病名称或学习需求，希望把仓库链接发给 AI 助手，由 **AI 与灵素仓库深度协同**完成真实分析，而不是只得到一段“流程讲解”。
>
> 灵素的定位：把完整、可复现的分析引擎做好，让用户通过 AI 软件与它协同完成严谨科研/学习任务——会安装的人可以直接用命令行/网页界面，不会安装的人把仓库链接交给 AI，由 AI 负责环境与运行。
>
> **⚠️ Windows 硬性规则：禁止安装到 C 盘系统盘。** 仓库、`.venv`、pip 缓存、临时目录、`LINGSHU_HOME`（数据/缓存目录）都必须放在 D: / E: / F: 等非系统盘。AI 必须先检查/选择非 C 盘路径再安装；如果机器只有 C 盘，应停下来让用户指定非 C 盘/外接盘或换用云主机，**不能偷偷装进 C 盘**（包括桌面、下载、`C:\Users\...`、`C:\Temp`）。

---

## 0. 最省事的一句话用法

把下面这段提示词，连同你的数据文件（或直接粘贴的 CSV / 表格内容、数据说明、学习需求）一起发给**支持代码执行 / 文件读写 / 终端操作**的 AI 助手：

> 请打开并阅读这个开源仓库：<https://github.com/schvinkk/kk-lingshu>
> 先读仓库里的 `AI协作指南.md`、`SKILL.md`、`使用说明.md`，然后：
> 1. 我不会手动安装环境，请在你的可执行环境里自动克隆仓库、创建虚拟环境并安装灵素（`pip install -e .` 或 Release 里的 wheel），用 `lingshu doctor` 自检；
> 2. 根据我下面提供的数据和需求，运行**真实分析**（不要只写流程，不要编造任何数字）；
> 3. 把生成的 HTML / Word / Excel 报告、`study_summary.md`、`科研流程与报告自检.md` 等文件交给我，并用中文解释主要结果、证据分级、局限和需要人工确认的地方；
> 4. 如果哪一步失败或缺少数据，请直接说明失败原因、已经尝试的命令和替代方案，不要假装成功；
> 5. 如果运行环境是 Windows：**禁止把仓库、虚拟环境、pip 缓存、临时目录或 LINGSHU_HOME 放到 C 盘系统盘**，请先选择 D: / E: / F: 等非系统盘路径（例如 `E:\Lingshu\kk-lingshu`）再安装。
>
> 我的数据与要求：<在这里写清楚：处方文件是什么、疾病/药味是什么、想做什么（处方分析 / 网络药理学 / 全流程 / 解读已有结果 / 学习复现等）>

如果你**上传不了文件**：把处方表格复制成 CSV 文本贴在对话里（表头 + 几行示例即可），或者写明数据格式与规模；也可以先让 AI 用仓库自带的 `lingshu rx demo`（30 首安神方）和 `lingshu np demo` 跑通示例，再替换成你的数据。

---

## 1. AI 助手接手后的标准动作（给 AI 看）

### 第 1 步：先读仓库，而不是凭空回答

按顺序读：

1. `AI协作指南.md`（本文件）
2. `SKILL.md`（灵素的技能说明：何时调用、参数、产物位置、红线）
3. `使用说明.md`（给第一次使用的用户：安装、数据格式、输出解读、FAQ）
4. `学习与教学指南.md`（用户是学生/老师、或要求学习/教学时必读）
5. 按需读 `README.md`、`docs/` 下对应方法学文档

### 第 2 步：自动完成环境安装（用户不需要手动装）

**Windows 先看红线**：禁止把灵素装到 C 盘系统盘。不要克隆到 `C:\Users\...`、桌面、下载、`C:\Temp`；不要把 `.venv`、pip 缓存、TEMP 或 `LINGSHU_HOME` 留在 C 盘。先从 D:/E:/F: 等非 C 盘中选一个有 ≥2GB 空间的盘（例如 `E:\Lingshu`），把仓库、虚拟环境、缓存、数据和输出都放到该盘。若机器只有 C 盘：停止安装，告诉用户需要准备非 C 盘/外接盘或使用云主机，不能擅自装在 C 盘。

Linux / macOS：

```bash
git clone --depth 1 https://github.com/schvinkk/kk-lingshu.git
cd kk-lingshu
python3 -m venv .venv
.venv/bin/python -m pip install -U pip
.venv/bin/pip install -e .
.venv/bin/lingshu doctor
```

Windows PowerShell（示例用 E 盘，按实际可用盘替换为 D:/E:/F:，**禁止 C 盘**）：

```powershell
New-Item -ItemType Directory -Force E:\Lingshu | Out-Null
Set-Location E:\Lingshu
git clone --depth 1 https://github.com/schvinkk/kk-lingshu.git
Set-Location E:\Lingshu\kk-lingshu
py -m venv .venv
$env:LINGSHU_HOME = "E:\Lingshu\lingshu_home"
$env:PIP_CACHE_DIR = "E:\Lingshu\pip-cache"
$env:TMP = "E:\Lingshu\tmp"
$env:TEMP = $env:TMP
New-Item -ItemType Directory -Force $env:LINGSHU_HOME, $env:PIP_CACHE_DIR, $env:TMP | Out-Null
.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\pip install -e .
.\.venv\Scripts\lingshu doctor
```

补充：

- 仓库自带 `scripts\install.ps1`（Windows）会强制检查：仓库在 C 盘直接报错并拒绝安装；脚本会自动把 `LINGSHU_HOME` / `PIP_CACHE_DIR` / `TEMP` 指向仓库旁的非 C 盘目录，并生成 `lingshu_activate.ps1` 方便下次使用。
- 有 Release wheel 时可在非 C 盘虚拟环境里安装：`pip install lingshu-<版本>-py3-none-any.whl`；使用包 `lingshu-<版本>-bundle.zip` 里也含 `使用说明.md`、模板与安装脚本。**不要**直接 `pip install` 到系统 Python（默认会落到 C 盘用户目录）。
- 如果用户所在环境已有仓库目录：先确认仓库路径不是 C 盘，再使用该目录，不必重复克隆。
- `lingshu doctor` 个别在线接口（Open Targets / STRING / Enrichr / KEGG）不可达时，如实告诉用户哪一项受限，并优先使用离线/自备数据路径（`--disease-genes`、已有数据包、`--no-auto-pack`），**不要伪造在线结果**。
- 如果 AI 的运行环境不能执行命令、不能读写文件：见本文件第 5 节，**不能假装已经运行分析**。

### 第 3 步：先体检用户数据，不要先要求用户“改成标准模板”

用户给了处方文件（CSV / XLSX / TXT）时，先运行：

```bash
lingshu rx check --input <用户处方文件>
```

灵素（v0.19+）已兼容真实医院导出数据：

- 中文 / 英文输入契约列：`处方编号/处方名称/药名/剂量/单位/炮制`、`prescription_id/prescription_name/herb_name/dose/unit/processing`
- 旧长表（`formula_id,formula_name,herb`）、宽表（每行一首方 + 药名列；支持 GBK、`处方名称` 首列、空首列表头、`药1/药2` 占位列）
- 组成字符串表（一行一首方：`处方组成` 列写 `黄芪30g、当归10g、甘草(炙)6g`）；也支持单列 `处方`
- HIS 风格列名：`处方号/患者姓名/药品名称/单次剂量/单位`
- Excel 多工作表（自动选数据表）、表头上方标题行、重复表头行、`合计/小计/注：…` 行自动跳过
- 炮制：`炮制=后下` 写入煎服注记，不会拼成“后下砂仁”；`炮制=炙` 合并为“炙甘草”
- 剂量：`g/克/mg/kg/μg` 换算；`片/枚/两/钱` 不强行换算；需要“两/钱 → 克”时必须让用户明确 `--liang-grams 30`（或用户给定的数）

查看 `rx check` 输出的「方剂数 / 药物数 / 剂量信息 / 可疑药名 / 属性表未收录」，发现可疑先告诉用户核对原表，而不是静默丢弃。

### 第 4 步：按用户需求选择真实流程

| 用户目标 | 应运行的命令（均需实际执行） |
| --- | --- |
| 只做处方数据挖掘（频次/关联规则/聚类/MIE 核心药组/候选新方） | `lingshu rx run --input 处方.xlsx --out ./rx_out`；若药物名有别名/炮制/需配伍禁忌核查，加 `--normalize-terms`（两/钱换算再加 `--liang-grams 30`） |
| 处方分析 + 选核心药组做网络药理学 | `lingshu study --rx-input 处方.xlsx --herbs-from-rx 1 --disease "insomnia" --out ./my_study` |
| 只给药味 + 疾病名做网络药理学 | `lingshu study --herbs 黄芪,当归 --disease "diabetic nephropathy" --out ./my_study`（缺药会自动从 SymMap v2.0 公开接口建包，免注册） |
| 已有疾病靶点文件（GeneCards 导出等） | 加 `--disease-genes ./疾病靶点.txt --disease-merge union`，支持 `.txt/.csv/.xlsx` |
| 用户有明确 TCMSP 口径要求（OB≥30、DL≥0.18） | 说明需用户自行从 TCMSP 登录导出，再用 `lingshu data import --files 成分.xlsx 靶点.xlsx --source TCMSP --out ./my_pack`；不得绕过登录墙，不得伪造 DL |
| 用户已有结果目录，要求解读 / 写论文 / 查漏 | 读 `study_summary.md`、`科研流程与报告自检.md`、`np/methods_zh.md`、`np/tables/` 与 `run_manifest.json`；可跑 `lingshu checklist`、`lingshu manuscript`；所有数字必须来自文件 |
| 学习 / 教学（学生、老师） | 先跑 `lingshu rx demo --out ./demo_rx` 或 `lingshu np demo --disease "diabetic nephropathy" --out ./demo_np` 真实示例，对照 `docs/` 逐步讲解每一步做什么、参数含义、结果怎么读；可让 AI 带做复现练习并出学习报告，但不得编造文献、数据或结果 |

小样本提醒：`examples/处方模板.csv` 只有 3 首示例方，仅用于演示格式；直接 `study --herbs-from-rx 1` 可能因没有核心药组而提示，改用 `lingshu rx demo` 的 30 首安神方或用户真实处方。用户方数较少时，处方挖掘可降低阈值：`--min-count 2 --min-support 0.3`（并如实说明阈值）。

### 第 5 步：验收产物后再交付

运行后必须检查文件真实存在、非空，并读关键摘要：

- `study_summary.md`（每一步状态：成功 / 跳过 / 失败）
- `科研流程与报告自检.md`（`ok` / `missing` / `manual` 区分清楚）
- `rx/处方分析报告.docx`、`rx/处方分析结果.xlsx`、`rx/report.html`
- `np/网络药理学报告.docx`、`np/网络药理学结果.xlsx`、`np/report.html`
- `np/methods_zh.md`、`np/methods_en.md`、`np/tables/evidence_summary.csv`
- `np/run_manifest.json` / `study_manifest.json`
- 若有失败项：在回复里列出哪一步失败、报错信息、已尝试的命令、建议的替代方案；**不得把 failed / missing 写成成功**

### 第 6 步：交付给用户的方式

回复用户时至少包含：

1. **一句话结论**：做了什么分析、用了哪些药/处方/疾病、跑了哪些命令；
2. **核心数字**：方剂数、药味数、核心药组、活性成分数、共同靶点数、PPI 节点/边、显著 KEGG 通路数等（只能来自本次真实输出）；
3. **文件清单**：HTML / Word / Excel / `study_summary.md` / 自检表 / manifest 的具体路径或可下载链接（Word 可直接修改、批注、转 PDF）；
4. **科研边界说明**：
   - 网络药理学与处方挖掘是计算预测/数据规律，不构成临床用药建议；
   - 候选新方是假说，需实验验证；
   - L1 是实验实测证据，L2 是数据库关联，L3 是计算预测，L4 是未标注来源；不得把 L2 说成“实验证实”；
   - 若使用 SymMap 自动建包：如实说明「未施加 DL 筛选」；若用自备疾病靶点：说明来自用户文件；
   - 有 `needs_review` / `unmatched` / `blocked` / 未解析药名时逐项列出；
5. **下一步可做事项**：如需要补做敏感性分析、分子对接、TCMSP 口径、实验验证等，给出对应命令或建议，但**不要替用户做决定**。

### 第 7 步：学习 / 教学场景的额外要求

如果用户是把灵素用于学习、课程作业、带教或课题设计：

- 先真实运行 `lingshu rx demo` / `lingshu np demo`，把每一步输出讲清楚：数据从哪来、阈值是什么、图怎么读、结果不能说明什么；
- 讲解时引用仓库 `docs/` 和 `使用说明.md` 中已有说明，不编造“某篇文献说……”；若用户需要文献依据，只列仓库已引用的方法学文献，并提醒核对原文；
- 结合用户自己的数据或练习数据，给出可复现命令与检查点（`rx check`、`科研流程与报告自检.md`），让学生自己也能重跑；
- 不替代导师/审稿人，不给出“保证发表”“包过”等承诺。

---

## 2. 给 AI 的硬性规则（红线）

1. **真实执行优先**：能跑命令就必须实际安装并运行；不能运行时明确说明限制，不允许编造文件名、数字、p 值、通路或“已运行成功”。
2. **不绕过登录墙**：TCMSP 等需要登录的数据源让用户自行导出后用 `lingshu data import` 导入；SymMap 公开接口免注册可直接用。
3. **不伪造 DL**：SymMap 自动建包无 DL 字段时，Methods 与回复中都要如实写「未施加 DL 筛选」。
4. **数据来源说清楚**：内置示例包、用户处方文件、用户疾病靶点、Open Targets、SymMap 自动包要分别说明；不把示例数据当应用户数据。
5. **保留不确定与失败**：接口失败、药名未解析、格式可疑、属性表未收录、配伍禁忌拦截都要原样告诉用户。
6. **交付可编辑文件**：优先级为 Word / Excel / HTML + `study_summary.md` + 自检表；图片 300 dpi PNG + PDF/SVG 在 `figures/`。
7. **不改用户原文件**：上传的处方文件只读，输出写到新目录（如 `./my_study`、`./rx_out`）；若工作区有限，先确认输出路径再运行。
8. **Windows 禁止安装到 C 盘**：仓库、虚拟环境、pip 缓存、TEMP、`LINGSHU_HOME` 与输出目录都不能落到 C 盘系统盘；先选 D:/E:/F: 等非系统盘；只有 C 盘时停止并告知用户，不能偷偷安装到 C 盘。

---

## 3. 用户需要给 AI 什么

| 用户手头有什么 | 给 AI 的方式 |
| --- | --- |
| 处方 Excel / CSV（医院 HIS 导出、宽表、组成字符串表等） | 直接上传文件；或把表格内容复制成 CSV 文本粘贴；或说明表格列名和几行示例 |
| 只有药味清单 + 疾病名 | 直接写“黄芪、当归、丹参；疾病：糖尿病肾病（diabetic nephropathy）” |
| 已有疾病靶点文件（GeneCards / Open Targets 导出） | 上传 `.txt/.csv/.xlsx`，或粘贴基因列表；告知用并集还是交集 |
| 已有灵素结果目录 | 上传结果目录（至少 `study_summary.md`、`tables/`、`methods_zh.md`、`run_manifest.json`），让 AI 解读/写论文/自检 |
| 学习 / 教学需求 | 写明“我是学生/老师，想用灵素学习处方数据挖掘/网络药理学，请用示例数据真实跑一遍并讲解每一步，最后给我可复现命令和学习报告” |
| 不会安装 / 没有 Python | 只需把仓库链接 + 本指南第 0 节提示词发给支持代码执行的 AI；由 AI 负责环境搭建 |

常用数据文件模板：`examples/处方模板.csv`、`examples/疾病靶点示例.txt`（仅为格式示例，不是临床处方）。

---

## 4. 常见场景复制模板

### 模板 A：我有处方，也有疾病，想做完整研究流程

> 请阅读 <https://github.com/schvinkk/kk-lingshu> 的 `AI协作指南.md`、`SKILL.md`、`使用说明.md`，在你能执行命令的环境里自动安装灵素。我的处方文件是 `<上传文件名>`，疾病是 `<中文/英文疾病名>`，疾病靶点用 `<Open Targets / 我上传的文件>`。请先 `lingshu rx check` 体检，再运行 `lingshu study --rx-input <文件> --herbs-from-rx 1 --disease "<疾病>" --out ./my_study`，把 Word/Excel/HTML 报告、`study_summary.md`、`科研流程与报告自检.md` 交给我，并用中文讲解结果、局限和待人工确认项。不要编造数字。

### 模板 B：只想先做处方用药规律分析

> 请阅读 <https://github.com/schvinkk/kk-lingshu> 的 `AI协作指南.md`、`SKILL.md`。在可执行环境自动安装灵素后，用我的处方文件 `<上传文件名>` 先跑 `lingshu rx check`，再跑 `lingshu rx run --input <文件> --out ./rx_out --normalize-terms`，把 `处方分析报告.docx`、`处方分析结果.xlsx`、`report.html` 和频次/关联规则/聚类/MIE 核心药组结果讲给我听；说明阈值与数据局限。

### 模板 C：没有处方，只有药味和疾病

> 请阅读 <https://github.com/schvinkk/kk-lingshu> 的 `AI协作指南.md`、`SKILL.md`。自动安装灵素后，用药味 `<黄芪、当归、丹参>` 和疾病 `<diabetic nephropathy>` 跑 `lingshu study --herbs ... --disease ... --out ./my_study`（缺药自动从 SymMap 建包；未做 DL 筛选要如实说明），交付完整报告并讲解核心结果与证据分级。

### 模板 D：我已经有结果，帮我解读 / 写论文 / 自查

> 这是我的灵素结果目录 `<上传目录或压缩包>`。请先读 `study_summary.md`、`科研流程与报告自检.md`、`np/methods_zh.md`、`np/tables/evidence_summary.csv`、`run_manifest.json`，然后用中文总结主要发现、列出 missing/manual 项、按论文结构起草 Methods 和 Results（所有数字必须来自文件并标明出处，不得编造或改写数字）。

### 模板 E：学生 / 老师学习与教学

> 我是 `<学生/老师>`，想用灵素学习 `<处方数据挖掘 / 网络药理学 / 复现流程>`。请阅读 <https://github.com/schvinkk/kk-lingshu> 的 `AI协作指南.md`、`学习与教学指南.md`、`SKILL.md`、`使用说明.md`，自动安装后先用 `lingshu rx demo` / `lingshu np demo` 真实跑一遍，逐步解释每一步做什么、参数含义、图表怎么读、结果不能说明什么；每步给我 1–2 个检查问题并让我自己从 `tables/` 找数字回答；再结合我的练习数据/问题给出可复现命令、检查清单和学习报告。不要直接替我写作业答案，不要编造文献或结果。

---

## 5. 如果 AI 助手不能执行代码怎么办？

有些聊天 AI 只能读网页/对话，不能真的运行命令和写文件。这时：

- **可以做的**：让它读 `使用说明.md`、`SKILL.md`、`AI协作指南.md`，帮你检查数据格式、解释方法、审阅你上传的结果文件、起草论文文字（数字必须来自你的结果文件）；它应该明确告诉你“我无法在当前环境实际运行”。
- **不要接受**：只给出“通常结果会富集到……”却没有任何真实输出文件的回答；或声称“已运行”但没有命令记录与文件路径的回答。
- **真正要跑分析时**：换一个支持终端/文件执行的 AI 助手，或让 AI 指导你在本机/云电脑运行 `lingshu ui` / `lingshu study`；也可以把本指南第 0 节提示词发给有代码执行能力的助手。

---

## 6. 相关文档

- [README](README.md) — 项目总览、方法学与引用
- [使用说明](使用说明.md) — 安装、数据准备、输出解读、FAQ
- [学习与教学指南](学习与教学指南.md) — 学习路径、课堂设计、作业验收与 AI 学习伙伴提示词
- [SKILL.md](SKILL.md) — 给 AI Agent 的完整技能说明与参数
- [AGENTS.md](AGENTS.md) — 给在本仓库工作的编码 Agent 的约定
- `docs/` — 方法学、处方规范化、MIE 核心药组、跨工具对照、科研写作与文献对照等

> 最后提醒：灵素做的是**可复现的计算分析与数据挖掘**，结果属于计算预测/数据规律；不能替代实验验证、临床判断或导师审阅。把链接交给 AI 时，也请要求它遵守同样的科研边界。
