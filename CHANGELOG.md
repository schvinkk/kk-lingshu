# 更新日志

本文件记录灵素每个公开版本的变化。版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## 开发中（v0.60.1）

### 工程稳定性、证据来源与科研归属
- 新增逐条科研证据记录模型 `lingshu/evidence_records.py`：独立保存来源记录 ID、文献记录、assay、实验终点、测量值/单位、物种、来源版本与稳定 `LER-...` ID；NP 运行导出 `evidence_records.csv`、汇总/质量问题表，并将摘要写入 `run_manifest.json`。图计算仍按成分—靶点关系去重，原始测量记录不再丢失。
- ChEMBL 同一靶点的不同 activity / assay / 文献记录全部保留；原始证据数与去重网络关系数分开统计。
- Benchmark manifest 升级为 schema 1.1：记录我方输入表和每份参考文件的 SHA-256、字节大小、规范化条目数、源研究运行参数/数据源上下文；明确默认参考集不是金标准，Precision / Recall / F1 默认只表示集合一致性。
- 修复测试目录缺少显式包标识导致的 `ModuleNotFoundError: No module named 'tests'`；新增离线 ChEMBL 来源字段回归测试。
- 采用 PEP 639 SPDX 许可元数据格式，并在 wheel / sdist 中声明包含 `LICENSE` 与 `THIRD_PARTY_NOTICES.md`；更新源分发文件清单。
- DOCX 来源标识不再覆盖研究者的 `core_properties.author`，软件生成信息改写入 `last_modified_by`、comments 和 keywords。
- 网络药理学证据 L1 分级要求明确的 pChEMBL / IC50 / Ki / Kd / 实验字段；单独出现数据库名称不再视为实验实测。
- ChEMBL 适配器保留 activity、assay、document、测量类型、数值、单位及质量标记等可用来源字段。
- 补充安全模型说明，明确公开源码中 v1 HMAC 材料可复算的限制；从公开文档移除作者设备的本地私有生成器路径，并记录 Ed25519 v2 迁移方向。
- CI 增加 Python 3.13 测试环境；当前分支变更仍需等待 GitHub Actions 验证，不代表已通过。


## v0.60.0

### 圆桌复审后的修复（学术规范 · 文档口径 · 方法学易用性）
- **报告规范名称纠错**：`clinic` 域原文写「STRIDE（中医复方干预报告条目草案）」有误（STRIDE 是安全威胁建模术语）。改为经核实的
  **CONSORT–CHM Formulas 2017**（中药复方临床随机对照试验报告规范，Ann Intern Med 2017;167:112-121，doi:10.7326/M16-2977），
  并按设计补充 **STRICTA 2010**（针刺）、**STARD 2015**、**STROBE**、**CONSORT 2010**。
- `lingshu/methods.py`：新增**可选字段**（`optional`）机制——未填只进「待补·可选」清单（`gaps_optional`），不混入必填缺口；
  临床域的试验注册号、药用植物域的分子标记/化学成分方法改为可选。
- 网络药理学域**未声明做对接**（未加 `--claim-dock`）时，不再把对接字段算作缺口，也不渲染对接占位符，改为如实输出
  「本研究未进行分子对接验证，未报告任何结合能数值。」/ 对应英文句。
- 修复待补清单中英重复（此前同一字段会同时出现中文名与英文名两行）。
- **许可名称口径**：`lingshu/provenance.py` 文档字符串原写「PolyForm Noncommercial 1.0.0」，与实际自拟《灵素 Lingshu 非商业使用许可 1.0》不一致，已改为正确名称。
- **过时数字清理**：中文反向核查规则数已在 v0.48 扩至 17 类，但 `docs/投稿前总检.md`、`docs/论文反向核查.md`、`lingshu/cli.py` 帮助文本仍写「14 类」、`report_standards.py` 写「16 类」，统一改为 17 类（+ 英文 9 类 E1–E9）。
- **界面页签数**：`README.md`（12 → 14）、`SKILL.md`（「三个页签」→ 14 个页签说明）、`docs/批量与界面.md`（11 → 14，并加页签总览）。
- `AGENTS.md`：修正协作流程编号重复（1–8），补充 `lingshu ethnic methods` / `lingshu methods` 两条必读规则与命令示例，模块清单与目录约定加入 `methods.py`、`ethnic_medicine/methods.py`；`README.md` 模块表补两篇新文档链接。
- 新增 `tests/test_v60_audit_fixes.py`（10 项回归）。

## v0.59.0

### 中医药主流研究类型的投稿级方法学与报告规范章节
- 新增 `lingshu/methods.py` 与命令 `lingshu methods --domain np|rx|clinic|flora|dock|wet`：
  **网络药理学 / 处方数据挖掘 / 中医临床 / 药用植物与资源 / 分子对接 / 湿实验验证** 六类研究，一次生成
  **中文版 + English version** 的方法学章节 + 报告规范（按类型匹配 PRISMA 2020 / CONSORT 2010 / STRIDE / STROBE / STARD / ARRIVE 2.0 / TRIPOD+AI）+ 数据与代码可用性 + AI 使用声明。
- 字段由 `--set key=value` 填入；未填一律渲染 `【待填：…】` 并汇总「待补清单」，**不代填任何数据库版本、阈值、检索词、批号、PDB ID**。
- 四条**阻断**规则（退出码 2）：声称做了对接却无受体 PDB/分辨率、或是对接有受体但无重对接 RMSD；涉人/涉动物却无伦理批号；声称做了湿实验却无方法学验证（线性/LOD/LOQ/精密度/加样回收率）。
- 新增 `--schema` 打印字段定义；本地界面新增第 ⑭ 页签「方法学（中医药）」（`GET /api/methods-schema` + `POST /api/methods`）；
- 新增 `docs/方法学与报告规范章节.md`、`tests/test_v59_methods.py`（15 项）。

## v0.58.0

### 民族药投稿级方法学与伦理合规章节
- 新增 `lingshu/ethnic_medicine/methods.py`：`lingshu ethnic methods` 一次生成**中文版 + English version** 五段式章节——
  研究设计与体系归属、数据来源与可复核性、术语/转写/三名锚定、统计分析、报告规范（按研究类型自动匹配 CONSORT 2010 / STROBE / STARD / PRISMA 2020 / ARRIVE 2.0）、
  伦理审查与知情同意、传统知识 PIC 与惠益分享（CBD / 名古屋议定书原则 + 《中医药法》传统知识保护口径）、数据与代码可用性、AI 使用声明。
- 内置四条硬规则：标准号/批件号/典籍卷章页码未提供即渲染 `【待填：…】` 并汇总待补清单；民族医术语不得直接等同中医术语；
  传统知识持有人未填即**阻断**；涉及人类受试者/人源样本而无伦理批号即**阻断**（返回码 2）。
- 覆盖藏 / 蒙 / 维 / 傣四大民族药及苗、壮、瑶、朝、哈萨克、彝、土家、侗、畲、回、黎等体系（转写建议、来源机构、须核实项）。
- 导出 `.md` 自动加盖三层原创水印；新增 `docs/民族药投稿方法学规范.md`、`tests/test_v58_ethnic_methods.py`（10 项）。

## v0.57.0

### 兑换码申请渠道改为作者主页邮箱
- `lingshu/licensing.py`：新增 `CONTACT_EMAIL = "schvinkk@qq.com"`、`PROFILE_URL = "https://github.com/schvinkk"`；门禁提示改为「【如何获取兑换码】请通过作者主页公布的邮箱联系作者免费申请：schvinkk@qq.com（主页 https://github.com/schvinkk ，邮件中请说明用途：个人学习 / 教学 / 科研，并承诺不商用、不收费）」；`lingshu status --json` 与未激活 JSON 输出新增 `contact_email` / `profile` 字段。
- `lingshu/provenance.py` 页脚补充「联系作者/申请授权：schvinkk@qq.com（主页）」。
- `LICENSE` 商业授权条款与兑换码申请条款改为邮箱联系方式；`README.md`、`SKILL.md`、`AGENTS.md`、`使用说明.md`、`docs/兑换码与激活.md` 同步改为「发邮件到 schvinkk@qq.com 免费申请」，不再引导到 Issues。
- `tests/test_v56_activation.py` 补充邮箱与主页断言。

## v0.56.0

### 新增：兑换码激活门禁（Schvinkk · ZFluentK）
- 新增 `lingshu/licensing.py`：`SF-XXXX-XXXX-XXXX-XXXX` 16 位 Base32 兑换码（版本+到期日+序列号+HMAC-SHA256 截断），`verify_code / activate / is_activated / activation_status / activation_report / gate`；激活文件 `~/.lingshu/activation.json`（或 `$LINGSHU_HOME/activation.json`）。
- CLI：新增 `lingshu activate --code <码>`、`lingshu status`（别名 `lingshu license`，支持 `--json`）；`main()` 门禁拦截未激活时的所有业务命令（退出码 3，提示向 Schvinkk · ZFluentK 获取兑换码、禁止商用/绕过）；`--help/--version/activate/status/provenance/doctor` 无需激活。
- AI 使用规则写入 README、SKILL.md、AGENTS.md、使用说明：任何 AI 根据仓库链接帮助用户前必须先索取兑换码，无码则引导去 Issues 申请，禁止绕过/删改门禁或收费代写。
- 新增 `docs/兑换码与激活.md`；`tests/conftest.py` 在测试环境设置 `LINGSHU_TEST_MODE=1`（仅测试豁免）；新增 `tests/test_v56_activation.py`（4 项）。
- 作者私有生成器与兑换码台账保存在仓库之外（`灵素授权管理/gen_code.py`、`兑换码清单.csv`），不入仓库；如实说明：离线校验为轻量门禁+君子协定，非不可绕过加密狗。

## v0.55.0

### 许可改为非商业 + 全作品原创防伪水印（Schvinkk · ZFluentK）
- **许可**：`LICENSE` 从 MIT 改为《灵素 Lingshu 非商业使用许可 1.0》（Lingshu Non-Commercial License 1.0）：允许个人学习/教学/科研/公益/修改/非商业分享及**免费**帮他人分析审核修改；**禁止**出售、出租、收费许可、订阅/会员费、以灵素或其生成物收取代写/代做/分析/指导费、删除或伪造标识；商业使用需 Schvinkk · ZFluentK 书面授权。新增 `THIRD_PARTY_NOTICES.md` 说明依赖/数据库/借鉴来源的各自许可；`pyproject.toml`、`CITATION.cff`、README 徽章与文案同步。
- **新增 `lingshu/provenance.py`**：三层标识——可见页脚（作者 `Schvinkk · ZFluentK`、仓库、版本、非商业声明）、不可见零宽水印（U+200B/U+200C 编码 `LINGSHU|Schvinkk+ZFluentK|schvinkk/kk-lingshu|vX|NONCOMMERCIAL`，U+2063 帧界，可逆解码）、文件元数据（HTML meta/注释/footer；DOCX core properties + 文末声明段）。`stamp_text/stamp_html/stamp_docx/stamp_file/detect_provenance/provenance_report` 幂等。
- **覆盖全部导出报告**：网络药理学报告与 DOCX、论文素材包/投稿稿骨架/工作包/参考文献多格式、总检、民族医药、开放获取、文献核验、论文反向核查、原创性自查与修订稿、flora、中医临床、文化资源保护；`report.py` 页脚文案改为非商业 + 双名作者；论文投稿稿骨架 Code availability 改为非商业许可。
- **新增 CLI**：`lingshu provenance --file <文件> [--json]`（退出码 0=检出，2=未检出），可校验任意 md/html/docx 是否为正版灵素生成物或水印被清除。
- 文档：`docs/非商业许可与防伪标识.md`、`使用说明.md`；新增 `tests/test_v55_provenance.py`。

## v0.54.0

### 新增：参考文献多格式导出（GB/T 7714 / Vancouver / APA 7 / AMA 11）
- 新增 `lingshu/citestyles.py`：`parse_bib(text)`（支持花括号嵌套/双引号/裸值的极简 BibTeX 解析）、`fmt_gbt` / `fmt_vancouver` / `fmt_apa` / `fmt_ama`、`styles_to_markdown(bib_text)`。
- `lingshu manuscript` 在写 `references.bib` 后同步生成 `参考文献_多格式.md`（四条格式分节、顺序编号），并在 `manifest.json` 输出项与返回值记录 `refs_styles_md`；CLI 文本输出与 JSON 输出同步。
- 规则：只做字段重排、不补写缺失字段；页码 `--`/`–` 统一为连字符；GB/T 与 Vancouver 超 3/6 位作者用 et al；APA 7 保留前 19 位 + et al.；会议文献按 `booktitle` 以 `In:` / APA 题名后直接页码处理，缺失期刊不出现 `None`。
- `lingshu/study.py` 产物清单补充；`使用说明.md` 新增「参考文献多格式导出（v0.54.0）」；`tests/test_v08_features.py` 增补断言；新增 `tests/test_v54_citestyles.py`（4 项）。

## v0.53.0

### 新增：论文素材包「投稿稿骨架」（SCI / 中文核心投稿用）
- `lingshu/manuscript.py` 新增 `build_submission_skeleton(...)`：`build_manuscript` 结束后同步生成 `投稿稿骨架.md` 与 `投稿稿骨架.docx`，并在 `manifest.json` 与返回值记录 `submission_skeleton_md/docx`。
- 内容：题名页（中英文题名、作者/单位/通讯作者/ORCID/短标题/图表数占位）；Highlights（3–5 条英文 ≤85 字符 + 中文要点，数字全部来自本次 `run_manifest.json`，未计算步骤不出现数值）；英文 Structured Abstract（Background/Objective/Methods/Results/Conclusions，Methods 写明数据源、OB/DL（无 DL 字段时明确写 no DL filter was applied）、STRING 置信度、hub 指标与 FDR；Conclusion 限定为计算预测、需实验验证）；中文结构式摘要；中英文关键词建议（未运行网络药理学时不出现网络药理学/network pharmacology）；Declarations 模板（伦理/数据可用性/代码可用性含版本与仓库/基金/利益冲突/CRediT/致谢/AI 使用声明/SCM 0061—2021 指引）；Cover letter 要点。
- 所有作者、单位、基金、伦理号等未知信息一律以【作者补全】占位，绝不编造。
- `lingshu/cli.py` 打印投稿稿骨架路径并加入 JSON 输出；`lingshu/study.py` 产物清单同步补充；`使用说明.md` 新增「投稿稿骨架（v0.53.0）」说明。
- 新增 `tests/test_v53_submission_skeleton.py`（4 项）。

## v0.52.0

### 补齐剩余模块报告的规范三件套
- **总检 `checkup`**：MD/HTML/DOCX 新增 English Summary（结论/等级/五类计数/数字溯源/反向核查摘要）与「与裸 AI 的对比」表（`report_standards` 新增 checkup 域）；圆桌评审/边界声明顺延编号。
- **民族医药 `ethnic_medicine`**：MD/DOCX 新增第 9 节 English Summary（体系、子图谱节点/边、门禁阻断与警告、三名锚定条数、跨体系映射与未映射项；明确不做诊断/疗效判断、跨体系对比仅显式请求并标注非体系内分析）。
- **开放获取 `oa`**：MD/HTML 新增第六节 English Summary（OA/闭源/未匹配/失败计数；只走合法 OA、不绕过付费墙）。
- **文献核验 `refs`**：MD/HTML/DOCX 新增第 8 节 English Summary（verified/probable/mismatch/not_found/network_error 计数与文内引用核对；不补写不编造、未检索到≠不存在）。
- **论文反向核查 `papercheck`**：MD/HTML/DOCX 新增 English Summary；修正残留文案「14 条确定性规则」→「17 类中文 + 9 类英文确定性规则」。
- **原创性 `orig`**：MD/HTML 新增第九/十/十一节：English Summary（风格风险分/查重自查/文内重复/改写守恒，明确不是官方 AIGC 检测率）、圆桌评审、与裸 AI 的对比（`report_standards` 新增 orig 域）。
- 新增 `tests/test_v52_all_reports_english.py`（4 项）。

## v0.51.0

### 新增：全模块报告规范三件套（English Summary / 圆桌评审 / 与裸 AI 的对比）
- 新增 `lingshu/report_standards.py`：集中维护 网络药理学 / 处方分析 / 药用植物 / 中医临床 四个领域的圆桌评审角色表与“只用裸 AI 风险 vs 灵素做法”对比条目，以及 HTML/Markdown 表格渲染。
- 网络药理学主报告（`report.html` + `网络药理学报告.docx`）：新增英文摘要（成分/靶点/共同靶点/PPI/模块/GO/KEGG 数值来自本次真实结果）、圆桌评审、与裸 AI 的对比；副标题疾病名改为“中文全称（English full name，缩写）”。
- 处方分析报告（`report.html` + `处方分析报告.docx`）：`html_simple` / `_write_docx_report` 支持三件套；pipeline 生成含方剂数/药味数/规则数/社团/模块度/MIE 核心药组/候选新方/类方簇计数的英文摘要。
- 药用植物 `flora` 报告：新增第八节 English Summary（记录数/物种数/门禁结果/BH 显著结果数/未执行块数）、第九节圆桌评审、第十节与裸 AI 的对比。
- 中医临床 `tcm_clinic` 报告（HTML/MD/DOCX）：新增英文摘要（病例数/进入分析数/阻断数/证候审计计数/方证匹配均分/关联检验/疗效指标数，明确不输出诊断或疗效结论）、圆桌评审、与裸 AI 的对比。
- 新增文档 `docs/报告规范三件套.md`；测试 `tests/test_v51_report_standards.py`（5 项）。

## v0.50.0

### 新增：共晶配体重对接（re-docking）阳性对照验证
- `lingshu np dock` / `study --dock` 准备阶段自动从受体 PDB 提取共晶配体（多拷贝取离盒子中心最近），生成 `redock/<GENE>_native.pdb`、`configs/redock_<GENE>.txt` 并追加到 `run_dock.sh`；`redock/redock_setup.csv` 记录清单。
- 新增 `lingshu np redock --dir <对接目录>`：解析重对接输出，按元素匹配（匈牙利最优指派、同一受体坐标系不叠合）计算重原子 RMSD，RMSD ≤ 2.0 Å 判 pass；输出 `analysis/redock_validation.csv/.md`；未实际运行时明确写“尚未实际运行重对接，不得声称已完成验证”。
- `np dock-analyze` 自动附带「六、重对接（阳性对照）验证」章节；`manuscript` 方法学自动写入重对接通过/未通过/未运行的规范表述。
- 文档：新增 `docs/分子对接与重对接验证.md`（口径、判定、写作边界、学位层次关系）。
- 测试：新增 `tests/test_v50_redock.py`（4 项），全量 pytest 通过。

## v0.49.0

### 新增
- **疾病名规范层** `lingshu/disease_names.py` + `lingshu/data/disease_abbr.csv`（31 条疾病缩写：MAFLD、NAFLD、MASH、NASH、T2DM、T1DM、DPN、DKD、DN、RA、OA、COPD、CHD、CAD、CHB、HCC、UC、CD、IBD、IBS、FD、CAG、PCOS、HUA、SLE、CKD、AKI、ARDS、CRC、NSCLC、COVID-19）：`full_display()` 统一输出「中文全称（English full name，ABBR）」，`abbrev_issues()` 检查缩写首现是否给出全称。
- **论文反向核查新增第 17 类中文规则「缩写首现未定义」**：裸缩写首现或定义晚于首次使用 → 中；只给「中文名（MAFLD）」缺英文全称 → 低（写作建议）；标准写法或英文 `disease (ABBR)` 不报。中文规则 17 类 + 英文 9 类。
- **`lingshu study --level bachelor|master|phd` 学位层次档位**：本科=仅主流程；硕士=+敏感性+网络邻近度+分子对接并尝试实际运行 Vina；博士=同硕士且核心基因/成分默认 8、置换 2000。未显式传入的步骤开关按档位补齐；汇总报告新增「学位层次覆盖」表与达标结论（对接未实际运行会明确标为未满足，不允许声称有结合能）。

### 修复 / 改进
- `report.py::methods_zh` 与 `manuscript.py::_np_section` 的方法学/结果首次出现疾病名改为规范全称（如「代谢相关脂肪性肝病（metabolic dysfunction-associated fatty liver disease，MAFLD）」），不再写数据库英文条目名或孤立缩写；别名映射句改为「匹配到别名「…」，对应 Open Targets 条目 EFO_xxx（保留数据库英文条目名）」。
- 论文素材包方法学不再硬编码「OB ≥ x%、DL ≥ y%」：数据源无 DL 字段时写「按 OB 筛选（数据源未提供 DL 字段，未施加 DL 筛选，结果解读须说明该局限）」，与 pipeline 报告口径一致。
- 分子对接方法学不再写死盒子尺寸 18×18×18 Å：按 `docking_setup.csv` 实际 `size_x/y/z` 写出范围；结合能阈值表述补上 ≤ −7.0 kcal/mol 较强结合与“需实验验证”。
- 分子对接报告新增「论文用方法学与结果段落（中/英文草稿）」：PDB ID、实际盒子范围、exhaustiveness、对数/成功数/≤−5、≤−7 计数、最优组合与接触残基全部取自本次真实输出；未实际运行时明确不出现结合能。
- CLI/UI/README/报告文案同步为「17 类中文 + 9 类英文」。

### 测试
- 新增 `tests/test_v49_disease_levels.py`；`tests/test_v47_papercheck_cn2.py` 断言改为 17 类；全量 pytest 通过。

## v0.48.0

### 修复 / 对齐
- `heritage` 的 DOCX 报告补齐此前只在 MD/HTML 出现的三段内容：English Summary（含 Top gaps 与 Boundary）、与裸 AI 的对比、国际公约与国内法规参考。

### 测试
- 新增 `tests/test_v48_heritage_docx_parity.py`（1 项，校验 DOCX 段与英文摘要字段）；全量 pytest 通过。

## v0.47.0

### 新增
- `papercheck` 中文规则扩至 16 类：**P 值方向说反**（P<0.05 写成“无统计学意义”、P>0.05 写成“有统计学意义”，仅紧邻匹配不跨分句）、**性别例数合计**（同句“N 例，男 x 例，女 y 例”需 x+y=N，男女顺序不限）。
- CLI/UI/报告/README/docs 文案同步为「16 类中文 + 9 类英文」；docs/论文反向核查.md 规则表增补 #15/#16 与 v0.47.0 说明。

### 测试
- 新增 `tests/test_v47_papercheck_cn2.py`（3 项）；全量 pytest 通过。

## v0.46.0

### 新增 / 改进
- `checkup` 提供 `--paper` 草稿时默认自动做论文反向核查（不再必须加 `--papercheck`）；新增 `--no-papercheck` 显式关闭；UI ⑨ 勾选框语义同步（已填草稿默认自动开启）。
- 新增 `lingshu heritage lib [--json]`：输出文化资源登记参考词表（15 个民族医药体系、类别建议、保护级别/授权状态/传承状态、法规与公约参考）。
- 修正 CLI checkup `--papercheck` 帮助文案为「14 类中文 + 9 类英文」。

### 测试
- 新增 `tests/test_v46_checkup_auto_lib.py`（4 项）；更新 v33 对 CLI 标志的源码断言；全量 pytest 通过。

## v0.45.0

### 新增
- `heritage` 的 MD/HTML 报告在 English Summary 后新增「国际公约与国内法规参考（信息提示，非法律意见）」附录：UNESCO《保护非物质文化遗产公约》及中医针灸/藏医药浴法/太极拳/中国传统制茶技艺、CBD、《名古屋议定书》（中国 2016-06-08 加入、2016-09-06 生效）、《中医药法》《非物质文化遗产法》。

### 测试
- 新增 `tests/test_v45_heritage_legal.py`（2 项）；全量 pytest 通过。

## v0.44.0

### 新增
- `papercheck` 英文规则扩至 9 类：E8 统计报告规范（`P = 0.000`/`P < 0.000` 提示改为 `P < 0.001`，不误伤 `P < 0.0001`）、E9 置信区间自洽（`95% CI` 下限大于上限时报告，正常负值区间不误报）。
- UI/CLI/报告/README/docs 文案同步为「14 类中文 + 9 类英文」。

### 测试
- 新增 `tests/test_v44_en_rules3.py`（3 项）；更新 v39 UI 提示断言；全量 pytest 通过。

## v0.43.0

### 新增
- 民族医药体系扩至 15 个（+ other），新增：**回医**（真一/元气/七行四元三子/四性四液；中国民族文化资源网、《上海中医药杂志》、中华医史杂志资料）、**黎医**（风/毒/火/淤/沙/麦滋囵/骨伤疗法；维普骨伤用药数据挖掘论文、海南省旅文厅省级非遗条目）。
- 网页 UI ⑦ 下拉新增回医、黎医；`heritage` 体系识别与 docs/民族医药术语标准登记.md、README、文化资源保护文档同步。

### 测试
- 新增 `tests/test_v43_ethnic_15.py`（3 项）；`test_v41_ethnic_13.py` 数量断言改为 ≥13；全量 pytest 通过。

## v0.42.0

### 新增
- `heritage` 审计新增「取值规范」提示：保护级别 / 授权状态 / 传承状态不在建议词表内时提示（不阻断）。
- `heritage` 审计新增「名录编号」联动提示：已填级别但无名录批次/编号 → 提示补编号；级别“未列入”却填编号 → 提示矛盾。

### 测试
- 新增 `tests/test_v42_heritage_domain.py`（5 项，含齐全条目零提示用例）；全量 pytest 通过。

## v0.41.0

### 新增
- 民族医药体系扩至 13 个（+ other），新增：**彝医**（一元/二气/五行/六路/毒邪，T/CMAM Y3—2021 定义）、**土家医**（三元学说/气血精/毒气/冷热失衡，T/CMAM T19-2018 术语摘录）、**侗医**（五位一体/气水/六性六味/冷病热病）、**畲医**（六神/疳积/痧症，《中国畲族医药学》2007）。每个体系带英文名、来源与【待核实】标注。
- 网页 UI ⑦ 民族医药下拉新增彝医/土家医/侗医/畲医；`heritage` 体系名称标准化提示自动跟随 13 体系。
- docs/民族医药术语标准登记.md 增补 4 个体系行与来源；docs/文化资源保护与传承.md 增补 v0.41.0 小节；README 体系列表同步。

### 测试
- 新增 `tests/test_v41_ethnic_13.py`（4 项）；同步修正 v40 测试的未收录示例名（改用哈尼医）；全量 pytest 通过。

## v0.40.0

### 新增
- `heritage` 审计新增「体系名称标准化」提示：所属体系或民族无法识别为内置 9 个民族医药体系或中医/汉族时提示改用标准名称；与 `--from-ethnic` 转换自动联动（藏医/壮医等可直接通过）。
- `oa` 的 HTML 报告补齐「圆桌评审（分角色自审）」与「与裸 AI 的对比」两节，与 Markdown 报告信息对齐。

### 同步
- docs/文化资源保护与传承.md、docs/开放获取全文定位.md、CHANGELOG 更新；新增 `tests/test_v40_heritage_oa_link.py`（3 项）。

## v0.39.0

### 新增
- `papercheck` 英文规则扩至 7 类：新增 E6 英文样本量口径矛盾（区分亚组语境，避免误报）与 E7 ANOVA 报 P 值但缺 F 值/自由度。`run_checks` 自动并入。
- `heritage` 报告新增 English Summary：MD 第六节 + HTML 卡片，与中文结论同源（等级/计数/条目、三项覆盖率、濒危与保护措施、Top gaps、边界声明）。

### 同步
- 网页 UI 论文反向核查面板提示更新为「14 类中文 + 7 类英文论文专项规则」并列出英文规则名。
- README、使用说明、docs/论文反向核查.md、docs/文化资源保护与传承.md、CLI help、报告对比表文案同步；新增 `tests/test_v39_en_rules2_heritage_en.py`（5 项）。

## v0.38.0（2026-12-31）

**papercheck 英文论文专项规则（走向国际/SCI 稿件）**
- 新增 `lingshu/papercheck/checks_en.py`，5 类英文确定性规则：PPI 平均度=2E/V、阈值前后矛盾（probability/confidence/matching score/degree）、
  增长率复算（increased/decreased from X to Y by Z%）、关联规则支持度对称相等、表格 Total 行合计。
- `run_checks` 自动附加英文规则；中文 14 类规则与 A/B/C/D 评分口径不变；报告/README/使用说明同步“14 类中文 + 5 类英文”。
- 回归测试 `tests/test_v38_papercheck_en.py` 6 项（含真实 md 文件端到端与零误报用例）。

## v0.37.0（2026-12-31）

**民族医药英文名 + heritage/ethnic 联动 + OA 正规获取途径**
- 民族医药 9 个体系全部补充英文名（Tibetan / Mongolian / Uyghur / Dai / Miao / Zhuang / Yao /
  Chao (Chinese Korean, Sasang constitutional medicine) / Kazakh medicine），`lingshu ethnic lib` 与 `--json` 输出。
- `lingshu heritage run --from-ethnic 民族医记录.xlsx`：把 lingshu ethnic 的民族医记录一键转为文化资源登记草稿
  （类别=民族医药传统知识，体系用中文名，来源取 source_text，授权默认待确认、传承默认待核实、级别留空），
  再由 heritage 审计提示补齐；不做任何推断或编造。
- `lingshu oa` 报告在存在闭源/未匹配条目时新增「正规获取途径」表：机构订阅、NSTL、国家哲学社会科学文献中心、
  CALIS/CASHL 馆际互借、ChinaXiv、联系通讯作者；`open_access_manifest.json` 增加 `retrieval_guides`。
- 回归测试 `tests/test_v37_global_link.py` 5 项。

## v0.36.0（2026-12-31）

**民族医药体系扩展 + 新增「文化资源保护」模块（lingshu heritage）**
- 民族医药体系从 4 个扩展到 9 个：新增 苗医（两纲五经·冷病/热病）、壮医（阴阳为本/三气同步/三道两路/毒虚致病）、
  瑶医（盈亏平衡/三元和谐/症同疾异）、朝医（四象人）、哈萨克医（六元）；来源逐条登记在 `docs/民族医药术语标准登记.md`（仍标【待核实】）。
- UI 民族医药页签下拉同步支持新体系；后端不再硬编码体系白名单。
- 新模块 `lingshu heritage`（中医药/民族医药文化资源保护档案）：
  - `heritage init`：生成登记模板（xlsx/csv + 填写说明），示例行全部标注“示例占位”。
  - `heritage run`：确定性审计——必填缺失、来源出处、授权/惠益分享状态、保护级别、濒危/失传是否登记保护措施、
    重复登记、示例占位行；输出等级 A/B/C、覆盖率统计、缺口清单、圆桌评审、与裸 AI 对比；
    写 `文化资源保护报告.md/.html/.docx`、`文化资源清单.csv`、`文化资源结果.xlsx`、`heritage_manifest.json`。
  - 边界：不认定非遗/地理标志/道地药材等法定身份，不编造名录条目；未授权/待确认内容提示不要公开发布或商用。
- UI 新增 ⑫ 文化资源保护页签（上传登记表即出报告 + KPI）。
- 新增 `docs/文化资源保护与传承.md`；README/使用说明同步 12 页签、9 体系。

## v0.35.0（2026-12-31）

**新用户实测发现的真实问题 + 开放获取（oa）加固**
- 修复：纯 DOI 清单（每行一个 DOI）被误解析为“第 10 条编号文献”（`lingshu oa dois.txt` 曾把 10.1038/... 截成 "10"），
  现支持 `doi:` 前缀与 `https://doi.org/...` 链接；编号参考文献列表不受影响。
- 开放获取新增第三兜底源 Semantic Scholar（openAccessPdf），声明与局限说明同步更新。
- `lingshu oa` 改为 4 路并发（`--workers`，默认 4；1 为串行），结果顺序与输入一致。
- 新增 7 天本地缓存（`~/.lingshu/cache/oa`），重复查询不再请求网络，报告标注“来自本地缓存”。
- 回归测试 `tests/test_v35_oa_hardening.py` 6 项；`tests/test_v31_oa.py` 仍全部通过。

## v0.34.0（2026-12-31）

**圆桌评审升级为数据驱动（分角色自审）**
- `papercheck` 报告的“圆桌评审”由固定模板改为按本次实际检出问题生成：
  统计审稿人、科研诚信审查员、期刊编辑、作者/导师（用户视角）、共同边界五个角色各自发声，
  每条附问题等级、规则、位置与修改建议（MD/HTML/DOCX 三种报告同步）。
- 无问题时作者视角给出“自查通过”结论，可用于答辩/投稿存档。
- 新增 `docs/圆桌评审方法.md`（开发者视角 + 用户视角 + 审稿人/编辑/诚信视角的迭代闭环）。

## v0.33.0（2026-12-31）

**总检联动论文反向核查（`checkup --papercheck`）**
- `lingshu checkup` 新增 `--papercheck`：与 `--paper` 一起用时，把 papercheck 的 14 类内部一致性规则纳入总检清单——
  高级矛盾逐条列为「不通过」、中级列为「警告」、低级列为「提示」，总检等级随之联动（有高级 → C，不通过）。
- 总检报告（MD/HTML/DOCX/XLSX）新增「论文内部一致性（papercheck）」小节，边界声明写明只做内部一致性复核、不直接定性造假。
- 本地网页「⑨ 投稿前总检」新增勾选框「同时做论文反向核查」，KPI 卡显示反向核查等级与高级问题数。
- 不勾选时保持原行为，只多一条「未做（SKIP）」提示，不改变旧用户结果。

**PDF 表格抽取消误报加固**
- PDF 表格抽取加「严格准入」（表头命中 ≥2 个统计关键词 + 行宽一致 + 数值列占比高），不合格的表一律丢弃；
  样张A（PDF）复跑仍为 0 张表，未引入任何误报。PDF 原生排版差异大，表级规则仍建议提供 .docx 原件。

**文档**
- 修正 `docs/批量与界面.md`、README 中“只有两个页签”的过时表述。

## v0.32.0 — 2026-12-31

**主题：项目自检加固——把上两个新模块接进本地界面（⑩ 论文反向核查、⑪ 开放获取），补齐可选依赖声明与体检提示。**

### 自检发现并已修复

- **UI 缺入口**：`lingshu ui` 仍是 9 页签，`papercheck` / `oa` 只能敲命令 → 新增
  - **⑩ 论文反向核查**（`tabPAPERCHECK` / `panelPAPERCHECK` / `runPapercheck()`）：选论文文件（.docx/.pdf/.md/.txt）→ `/api/papercheck`（`_handle_papercheck`）→ 内嵌 HTML 报告、评分/等级/高中低 KPI，可下载 Word 报告与明细 CSV；文件写 `<OUT_ROOT>/papercheck_<时间戳>/论文<ext>`
  - **⑪ 开放获取**（`tabOA` / `panelOA` / `runOa()`）：参考文献文件或每行一个 DOI → `/api/oa`（`_handle_oa`）→ 内嵌 OA 报告，KPI 显示文献数/合法免费全文/未发现/未匹配与失败，可下载清单 CSV
  - `showTab` 映射与高亮、顶部副标题、README「11 个页签」、使用说明同步
- **依赖声明缺口**：`papercheck` 读 PDF 需要 `pdfplumber` 但 pyproject 未声明 → 新增可选依赖 `lingshu[pdf] = ["pdfplumber>=0.9"]`
- **体检未提示可选依赖**：`lingshu doctor` 新增 `python-docx`、`pdfplumber` 两行（缺失记 WARN 并给安装命令；退出码仍只在网络/环境 FAIL 时为 2）
- **文案同步**：`lingshu --help` 描述加入「论文反向核查 · 开放获取」；CITATION/CHANGELOG/版本号 0.32.0

### 测试

- `tests/test_v32_ui_selfcheck.py` 4 项（两页签源码断言、`_handle_papercheck` 正常/缺文件/坏扩展名、`_handle_oa` 正常/缺输入/坏扩展名、doctor 可选依赖）
- 自检脚本：CLI 17 个子命令、README 提到的命令全部存在、文档内链 0 失效、真实姓名/单位隐私扫描 0 命中

## v0.31.0 — 2026-12-31

**主题：新增 `lingshu oa` 开放获取（OA）全文定位——OpenAlex + Europe PMC 双公开源，直接告诉研究者哪篇文献有合法免费全文、在哪里。**

### 新增

- **`lingshu oa [参考文献文件] [--doi 10.xxxx/yyyy ...] [--mailto 邮箱] [--out 目录] [--json]`**（`lingshu/oa/`）
  - 输入复用 `lingshu refs` 的解析器（.bib/.ris/.md/.txt/.csv），也可直接 `--doi` 多次
  - **OpenAlex** 为主：读取 `open_access.oa_status`（gold/green/hybrid/bronze/diamond/closed）、`best_oa_location`（PDF/落地页/许可/版本）、多 location 兜底；无 DOI 时按标题检索且相似度 ≥0.85 才采信
  - **Europe PMC** 兜底：OpenAlex 未给免费全文时，再查 PMC 免费全文（生物医学/中医药英文文献）
  - 输出：`开放获取报告.html`（第一屏绿色卡片 + “打开免费全文/PDF/DOI”按钮）、`.md`、`开放获取清单.csv`、`open_access_manifest.json`
  - 合规边界：只输出公开接口实际返回的合法链接，不绕过付费墙、不下载/托管论文全文；查不到写「未发现免费全文」并给正规渠道建议；网络失败记为 `error` 不当成闭源
- **文档**：新增 `docs/开放获取全文定位.md`（判定口径、实测、圆桌评审、与裸 AI 对比、局限）；README、使用说明、CHANGELOG、CITATION 同步
- **测试**：`tests/test_v31_oa.py` 5 项（OpenAlex 金色 OA、闭源→Europe PMC 兜底、未匹配、网络错误、run_oa 产物与圆桌章节、CLI 参数注册）

### 实测

- `lingshu oa --doi 10.1038/nature12373` → 绿色 OA，返回 PMC 免费 PDF 链接
- `lingshu oa --doi 10.1016/j.phymed.2017.08.012` → 未发现免费全文，给出 DOI 与正规获取建议

## v0.30.0 — 2026-12-31

**主题：新增 `lingshu papercheck` 论文反向核查——14 类确定性内部一致性规则，逐条给出算式与原文证据（A/B/C/D 等级）。**

### 新增

- **`lingshu papercheck <论文.docx|pdf|md|txt> [--out DIR] [--json] [--no-docx]`**（`lingshu/papercheck/`）
  - 读取层 `reader.py`：`.docx` 按正文顺序读段落+表格并自动识别表标题；`.md/.txt` 支持管道表与本项目提取文本的 `===== TABLES =====` 区块；`.pdf` 只用文本级规则（PDF 表格抽取不稳定，刻意不参与表级规则以防误报）
  - 规则引擎 `checks.py` 共 14 类：① 网络拓扑自洽（平均度=2E/V、密度）② 阈值前后矛盾 ③ 度值数列过于规律（≥6 个公差 ±1）④ 样本量口径矛盾（同数量级聚类 + 总株数 vs 梯度合计，自动跳过“剔除/排除/全部/各”）⑤ 增长率/改善率复算（前后 / 差值两种模式）⑥ 配对 t 复算（含 SD 末位舍入区间）⑦ 关联规则自洽（对称支持度相等、支持度≤前项频率、置信度=支持度/前项频率、提升度=置信度/后项频率）⑧ 表格合计行自洽（跳过率/占比/平均列）⑨ 频数×百分比与总有效率复算 ⑩ 高频药累计频次下界 ⑪ 方差分析缺 F 值/自由度 ⑫ 研究时间线 vs 封面起止日期（兼容 `2025.12.1—2026.3.6`） ⑬ 中药名/术语错别字（当日→当归、止座→止痉…） ⑭ 成分数多口径
  - 计分与等级：`100 − 20×高 − 8×中 − 2×低`；A（高=0 且 ≥90）/ B（高≤1 且 ≥75）/ C（高≤2 且 ≥55）/ D（其余）
  - 报告 `report.py`：`反向核查报告.html/.md/.docx`（怎么读、逐条问题附算式+证据+位置+建议、圆桌评审分角色自审、与裸 AI 的对比、边界声明）、`反向核查明细.csv`、`papercheck_manifest.json`
  - 隐私：纯本机运行，不上传论文；公开文档/测试只用合成样本，不含真实作者与单位信息
- **文档**：新增 `docs/论文反向核查.md`（含 5 篇真实样张实测：3 篇导师反馈代写的样张 D 级 24/24/0 分共检出 3/3/12 条高，2 篇真实论文 A 级 100 零误报；以及 `orig` 风格分与知网 AIGC/查重报告口径不同的校准说明）；README、使用说明、CITATION、CHANGELOG 同步
- **测试**：`tests/test_v30_papercheck.py` 5 项（拓扑/阈值/度值数列/成分数、关联规则/表格合计/总有效率、docx 增长率/样本量/时间线/F 值/错别字、干净论文 A 级与产物齐全、CLI `--json`）

### 实测（2026-12-31，5 篇真实上传样张，原文与作者信息不进入仓库）

| 样张 | 性质 | 等级 | 高/中/低 |
|---|---|---|---|
| 网络药理学类样张 | 导师反馈代写 | D（24） | 3/2/0 |
| 田间试验类样张 | 导师反馈代写 | D（24） | 3/2/0 |
| 处方分析类样张 | 导师反馈代写 | D（0） | 12/2/0 |
| 真实处方分析论文 | 真实 | **A（100）** | 0/0/0 |
| 真实生药学论文（附知网报告 13.28%/15.95%） | 真实 | **A（100）** | 0/0/0 |

## v0.29.0 — 2026-12-31

**主题：本地界面 `lingshu ui` 新增「⑨ 投稿前总检」页签（`/api/checkup`），填素材包目录即可出 A/B/C 终检报告。**

### 新增

- **UI 页签 ⑨ 投稿前总检**（`tabCHECKUP` / `panelCHECKUP` / `runCheckup()`）：
  - 填本机「论文素材包目录」，可选填「网络药理学结果目录」与「待投稿草稿文件」路径
  - KPI：总检结论 / 等级 / 通过·警告·不通过计数（有数字溯源时显示溯源等级与可溯源率）；HTML 报告内嵌预览，Word 报告与终检清单 Excel 可下载；结果写到 `<输出根>/checkup_<时间戳>/`
  - 目录或文件不存在时直接报错，不产生半成品
- **后端 `/api/checkup`**（`_handle_checkup`）：复用 `lingshu.checkup.run_checkup`，输出到 `OUT_ROOT` 下供 `/files/` 访问
- **测试**：`tests/test_v29_checkup_ui.py` 3 项（页签/路由源码断言、A 级正常路径出 HTML/Word/Excel、目录与 np 路径不存在报错）
- **文档**：README 界面描述改为 9 个页签；使用说明、`docs/投稿前总检.md` 新增「本地界面页签」；CHANGELOG

### 实测

- 真实启动 `lingshu ui --port 8767 --no-browser`，POST `/api/checkup`（素材包 `/tmp/ck28/out`）：`不通过（存在硬性阻断项） C`，通过/警告/不通过 6/3/1；报告页面 HTTP 200；Excel 与 Word 链接齐全；不存在目录 → `论文素材包目录不存在：/tmp/不存在目录`

## v0.28.0 — 2026-12-31

**主题：新增 `lingshu checkup` 投稿前总检——把论文素材包完整性、参考文献核验、可选数字溯源汇成一张 A/B/C 终检清单。**

### 新增

- **`lingshu checkup --manuscript <素材包目录> [--np <np结果目录> --paper <草稿>] [--refs <refs目录>] [--out 目录] [--json]`**
  - 论文素材包完整性：`manifest.json`、`论文素材包.md/.docx`、`写作工作包.md`、`事实台账.csv`、`用户材料登记.csv`、`事实引文对照表模板.csv`（未填或未标已核对 → 警告）、图表副本数量
  - 参考文献核验：读 `refs/refs_manifest.json` → `mismatch/doi_not_found/not_found/missing_title` 记为 **FAIL**，`probable/network_error/not_checked_offline` 记为 **WARN**；文内引用 `cited_not_listed` → **FAIL**、`listed_not_cited` → **WARN**；`文献核验清单.csv` U 行非全 verified → **WARN**，R 行内置方法学引用 → **INFO**
  - 数字与表述溯源（可选）：提供 `--np` + `--paper` 时调用 `lingshu np audit`，红线 → **FAIL**，待核或可溯源率 < 95% → **WARN**
  - 结论：A 通过 / B 有条件通过 / C 不通过；退出码 0（A/B）/ 2（有阻断项），可接脚本或 CI 门禁
  - 产物：`终检报告.html/.md/.docx`（结论、必改项、逐项清单、圆桌评审分角色自审、边界声明）、`终检清单.xlsx`（总览/检查项/判定口径）、`checkup_manifest.json`
- **`refs_manifest.json` 增记 `citation_check`**（向后兼容；旧报告缺该字段时总检标 INFO 提示）
- **文档**：新增 `docs/投稿前总检.md`；README 模块表与 bullet、使用说明、AGENTS 常用命令、AI 协作指南第 11 节、CITATION 摘要、CLI 描述同步
- **测试**：`tests/test_v28_checkup.py` 5 项（全绿 A 级、阻断项 C 级并列 `[9]`、缺 refs/对照表空 B 级、`--np/--paper` 接入 np audit、CLI `--json` 与退出码）

### 实测

- `lingshu manuscript --rx rx_demo --refs 示例_参考文献.bib --refs-text 示例_正文.md --refs-offline` 后 `lingshu checkup --manuscript ... --json`：通过 6 / 警告 3 / 不通过 1 / 提示 2 / 未做 1，等级 C，退出码 2；FAIL 为「正文引用了但文献表中没有的编号：[9]」；WARN 为对照表未填、4 条文献离线未核验、U 行 0 条已核实；报告三件套与 xlsx 齐全；`refs_manifest.json` 已含 `citation_check`

## v0.27.0 — 2026-12-31

**主题：本地界面 `lingshu ui` 新增「⑧ 参考文献核验」页签（`/api/refs`），不敲命令也能核验参考文献与正文 `[n]` 引用编号。**

### 新增

- **UI 页签 ⑧ 参考文献核验**（`tabREFS` / `panelREFS` / `runRefsCheck()` / `readRefsFile`）：
  - 选参考文献文件（`.bib/.ris/.md/.txt/.docx/.csv/.xlsx`）或直接粘贴编号式列表（每行一条）
  - 可选粘贴正文文本核对 `[n]`/`[n,m]`/`[n-m]` 引用编号；勾选「离线模式」只做结构检查
  - KPI：总条数 / 已核实 / 疑似吻合 / 需作者处理 / 结构问题 / 文内引用差集；HTML 报告内嵌预览，Word 报告与结果 Excel 可下载；结果写到 `<输出根>/refs_<时间戳>/`
- **后端 `/api/refs`**（`_handle_refs`）：空提交明确报错；不支持的扩展名给出支持列表；`OUT_ROOT` 沿用 `resolve_out_root()`
- **测试**：`tests/test_v27_refs_ui.py` 3 项（页签/路由源码断言、离线粘贴走 `_handle_refs` 出三件套报告并核对 KPI、空提交报错）
- **文档**：README 界面描述由 7 个页签改为 8 个；使用说明、`docs/参考文献核验.md` 新增「本地界面页签」；CHANGELOG

### 实测

- 真实启动 `lingshu ui --port 8767 --no-browser`：
  - 离线 3 条 + 正文 `[1-2]`、`[9]` → `总条数 3 / 已核实 0 / 结构问题 1 / 引而未列 1、列而未引 1`
  - 联网 2 条（1 条真实、1 条虚构 DOI）→ `总条数 2 / 已核实 1 / 需作者处理 1 / 引而未列 1、列而未引 0`，`/files/.../refs报告.html` HTTP 200
  - 空提交 → `请选择参考文献文件，或粘贴参考文献列表`

## v0.26.0 — 2026-12-31

**主题：把 `refs` 参考文献核验接入 `manuscript` 论文素材包与 `study` 一键工作流，形成「数据 + 大纲/思路 + 参考文献 → 可复核产出」的完整链路。**

### 新增

- **`lingshu manuscript` 新增 `--refs` / `--refs-text` / `--refs-offline`**：在生成论文素材包的同时对作者提供的参考文献做 Crossref 核验与文内 `[n]` 引用编号核对；产物写到 `<素材包>/refs/`（`refs报告.html/.md/.docx`、`refs结果.xlsx`、`refs_manifest.json`）；素材包与写作工作包新增「8 参考文献核验（作者提供的参考文献）」章节：总条数、各判定计数、文内引用差集、需作者处理条目、局限提示；`文献核验清单.csv` 在内置方法学引用 R01… 之后追加用户文献行 U01…（状态列 `status_cn [status]`，备注列含结构问题与 Crossref 命中 DOI）；`manifest.json` 与 `--json` 输出新增 `refs_summary` / `refs_dir`
- **`lingshu study` 新增 `--refs` / `--refs-text` / `--refs-offline`**（`run_study` 签名增加 `refs` / `refs_text` / `refs_offline` 并透传给 `build_manuscript`；`ms_info` 增加 `refs_summary` / `refs_dir`；结果 manifest 记录 `refs`）
- **文档**：`docs/参考文献核验.md` 新增「接入论文素材包与一键工作流」；README、使用说明、AI 协作指南同步
- **测试**：`tests/test_v26_manuscript_refs.py` 3 项（离线集成：第 8 章/产物齐全/U01…U04 追加/manifest 记录；未提供 refs 时不产生 refs 章节与目录；study 签名与 CLI 参数暴露）

### 实测

- 联网 `lingshu manuscript --rx rx_demo --refs examples/refs/示例_参考文献.bib --refs-text examples/refs/示例_正文.md --json`：`verified 2 / doi_not_found 1 / not_found 1`；素材包第 8 章列出「文内引用编号：正文引用 4 处；引用了但文献表里没有：[9]；表中有但正文未引：[3]」与「需作者处理：[3] DOI 查无此号（疑似写错）；[4] 未检索到」；docx/html/xlsx 报告齐全
- 离线模式：4 条全部 `not_checked_offline`，素材包写「未核验 4」

## v0.25.0 — 2026-12-31

**主题：新增 `refs` 参考文献核验模块——解析 BibTeX / RIS / 编号文本 / Word / 表格参考文献，逐条对 Crossref 与 DOI 核验并核对正文 `[n]` 引用编号。只核验、不补写、不生成文献。**

回答的是："投稿前怎么确认参考文献真实存在、DOI 没写错、正文引用编号对得上，而不是让 AI 编？"
答案：每条都对 Crossref 公开记录查一遍（有 DOI 先按 DOI 查，无 DOI 用 `query.bibliographic` 每次只取 5 条候选），把判定、相似度、命中记录写成可复核的表格。

### 新增

- **`lingshu refs` 模块**（`lingshu/refs/`：`parse.py` / `verify.py` / `pipeline.py` / `report.py` / `cli.py`）
  - **解析**：`.bib` / `.ris` / `.md` / `.txt`（`[1]`、`1.`、`1、` 等编号行，GB/T 7714 风格拆出作者—标题—期刊—年）/ `.docx` / `.csv` / `.xlsx`；DOI 抽取允许括号（`10.1016/S1875-5364(13)60037-0`）并去掉尾部标点与不配对括号
  - **核验判定**（`VERIFY_RULES`）：`verified`（标题相似度 ≥ 0.85 且年份一致）、`probable`（0.70–0.85 或年份差 > 1 年）、`mismatch`（DOI 指向的标题不符）、`doi_not_found`（DOI 404；标题命中时提示正确 DOI「疑似写错」）、`not_found`、`missing_title`、`network_error`、`not_checked_offline`；无 DOI 但命中时记录 Crossref 的 DOI 建议补上
  - **结构检查**（不联网也做）：`MISSING_TITLE`、`MISSING_YEAR`、`MISSING_DOI`、`MISSING_FIELD`、`DUPLICATE_DOI`、`DUPLICATE_TITLE`、`CJK_REF`（中文文献提示去 CNKI/万方/维普核对）
  - **文内引用核对**（`--text`）：抽取 `[n]`、`[n,m]`、`[n-m]`，输出 `cited_not_listed`（引了但表里没有）与 `listed_not_cited`
  - **CLI**：`lingshu refs check --refs 文件 [--text 正文] [--offline] [--mailto 邮箱] [--rows 5] [--pause 0.4] [--limit N] [--out 目录] [--json]`；`lingshu refs export-bib --refs 文件 --out x.bib`（只转录已有字段）
  - **产物**：`refs报告.html/.md/.docx`（7 节含圆桌评审）、`refs结果.xlsx`（总览/逐条核验/结构问题/文内引用核对/判定口径）、`refs_manifest.json`
- **示例**：`examples/refs/示例_参考文献.bib`（4 条：2 条真实可核验、1 条 DOI 写错、1 条虚构）、`示例_参考文献_编号.md`（5 条编号式）、`示例_正文.md`（含 `[1-2]`、`[4]`、越界 `[9]`）
- **文档**：`docs/参考文献核验.md`（格式、判定口径、命令、局限、实测、圆桌评审、AI 红线）
- **测试**：`tests/test_refs.py` 26 项（解析各格式、DOI 括号、mock 联网判定全覆盖、离线零网络调用、结构检查、文内引用、报告文件与 5 个工作表、CLI）

### 自测中发现并修复

- 编号文本参考文献此前只存整行原文、未拆字段，导致全部判 `missing_title` → 新增 GB/T 7714 风格字段解析（作者—标题[J]—期刊—年份）
- DOI 正则把 `10.1016/S1875-5364(13)60037-0` 在 `)` 处截断，合法 DOI 被判「查无此号」→ 允许括号并只去除不配对的尾部闭括号
- 无逗号年份的条目把「2014. doi:…」误当期刊名 → 期刊字段以年份或 doi 开头时置空

## v0.24.1 — 2026-12-31

**主题：清理残留的旧版单模块简介，统一为多模块表述。**

- `lingshu --help` 描述、`lingshu/__init__.py` 模块文档、README banner alt、SECURITY.md 首段由「网络药理学与处方分析引擎」更新为「开源中药科研引擎（网络药理学 · 处方分析 · 药用植物 · 原创性自检 · 中医诊疗逻辑 · 民族医药）」

## v0.24.0 — 2026-12-31

**主题：本地网页界面（`lingshu ui`）补全 ⑥ 中医诊疗审计、⑦ 民族医药两个页签；修正各处简介与文档中过时的界面描述。**

### 新增 / 改进

- **`lingshu ui` 新页签**（`lingshu/ui.py`）
  - 「⑥ 中医诊疗审计」：上传病例表（xlsx/csv/json）→ 可选填 MCID → 调 `tcm_clinic` 四条链路并内嵌 HTML 报告，KPI 显示病例数 / 门禁阻断 / 证候 full_match / 方证均分 / 疗效显著指标 / 临床意义（无 MCID 显示「未评（无 MCID）」），可下载 Word 报告与结果 Excel
  - 「⑦ 民族医药」：上传民族医数据表 → 选体系（藏/蒙/维/傣/其他）+ 可选 `--cross-system` / `--tcm-comparison` → 调 `ethnic_medicine` 并内嵌 HTML 报告，KPI 显示记录数 / 门禁阻断 / 子图谱节点与边 / 可用于下游映射 / 未映射术语 / 方剂分析（阻断数），可下载 Word 报告与结果 Excel
  - 新增 `/api/clinic`、`/api/ethnic` 路由与 `_handle_clinic`、`_handle_ethnic`；界面副标题改为多模块表述
- **文档同步**：README「本地网页界面」段由过时的「三个页签」改为当前 7 个页签；`tests/test_ethnic.py` 增补 UI 页签与路由回归测试
- **实测**：8767 端口起服务后 POST 示例病例表 → 病例 120 / 阻断 0 / 证候 full_match 120/120 / 方证均分 0.88；MCID=2.0 → 临床意义变为「见报告」；POST 示例民族医表（藏医、`--tcm-comparison`）→ 记录 6 / 阻断 0 / 子图谱 17 节点 14 边 / 可用于下游映射 2/6 / 方剂 3 条（阻断 2）
- **修正**：GitHub Release v0.23.0 标题中的拼写错误（linghsu → lingshu）

## v0.23.0 — 2026-12-31

**主题：新增 `ethnic_medicine` 民族医药模块——藏医 / 蒙医 / 维医 / 傣医数据契约门禁、体系内子图谱、三名锚定、跨体系映射（带依据与置信度）、体系内方剂分析。映射不等于等价，低置信度不入下游。**

回答的是："民族医药数据怎么在不被『顺手翻译成中医』的前提下做结构化、出图谱、做有依据的对比？"
答案：**先保住每个体系自己的概念**——默认只返回本体系的子图谱与组成分析；跨体系映射是显式、可选、必须带依据的对比层；没有典籍章节定位的边不能进入下游。

### 新增

- **`lingshu ethnic` 模块**（`lingshu/ethnic_medicine/`：`vocab.py` / `contract.py` / `subgraph.py` / `mapping.py` / `formula.py` / `guard.py` / `pipeline.py` / `report.py` / `cli.py`）
  - **数据契约**：Excel 三表（记录表 / 药味表 / 映射表）或 CSV / JSON；阻断 `SYSTEM_REQUIRED`、`CONTROLLED_VOCAB_VIOLATION`（把中医寒热虚实填进民族医理论框架直接判违规）、`TERM_UNANCHORED`、`TERM_STANDARD_VERSION_REQUIRED`、`MAPPING_BASIS_REQUIRED`、`EQUIVALENCE_BASIS_REQUIRED`、`PARTIAL_DIFFERENCES_REQUIRED`、`MAPPING_TYPE_INVALID`、`DUPLICATE_RECORD_ID`；警告 `SOURCE_UNVERIFIED`（缺典籍章节定位）
  - **体系内子图谱**：只返回 `--system` 指定体系（其他体系需显式 `--cross-system`）；节点 disease/syndrome/formula/herb/text，边 治疗/主治/组成/记载于，每条边带 `source_ref`、`source_unverified`、`usable_for_downstream`；`subgraph_version` 用内容哈希保证复现
  - **三名锚定**：`ethnic_name`（保留原生书写）— `tcm_name`（+状态/依据）— `botanical_name`（复用 `flora.species.normalize_species` 归一为标准拉丁名 + 依据 + 置信度）+ `taxon_id`；逐条输出不合并
  - **跨体系映射**：`mapping_type ∈ equivalent / partial / analogous / unmapped`；`usable_for_downstream` 由规则推导（不采信输入列）——only equivalent/partial + high/medium + 有依据才可为下游使用；analogous/low/unmapped 一律否；`unmapped_terms` 单列；`downstream_gate` 拦截低置信度映射进入下游
  - **体系内方剂分析**：默认 `analysis_scope=in_system`，**不输出中医式君臣佐使**，无民族医功用词库时不做自动打分；治则填了却没出处 → `TREATMENT_PRINCIPLE_SOURCE_REQUIRED`；仅显式 `--tcm-comparison` 才调用 `tcm_clinic.formula_syndrome_match` 对比并标注「跨体系对比，非体系内分析」
  - **AI 边界守卫**：`lingshu ethnic guard` 5 条错误码 `AI_TERM_INFERENCE_FORBIDDEN` / `AI_UNSUPPORTED_EQUIVALENCE_FORBIDDEN` / `AI_MAPPING_WITHOUT_BASIS_FORBIDDEN` / `AI_CROSS_SYSTEM_LOGIC_FORBIDDEN` / `AI_LOW_CONFIDENCE_MAPPING_FORBIDDEN`，可写 JSONL 审计日志
  - **报告**：`ethnic_medicine报告.html/.md/.docx`（8 节含圆桌评审）、`ethnic_medicine结果.xlsx`（7 个工作表）、`ethnic_medicine_manifest.json`
- **示例**：`examples/ethnic/示例_民族医记录.xlsx`（6 条记录覆盖藏/蒙/维/傣四个体系、9 味药、6 条映射；全部为演示占位，非真实文献）
- **文档**：`docs/民族医药模块.md`（字段、门禁、五条链路、E1–E12 对照、圆桌评审、局限）、`docs/民族医药术语标准登记.md`、`docs/民族医药数据源登记.md`（全部标准号/典籍页码/术语规模标【待核实】，零内置映射，不联网）
- **测试**：`tests/test_ethnic.py` 43 项——E1–E12 逐一覆盖 + 契约/映射/三名锚定/方剂分析/guard/CLI/报告

### 打磨（本轮自审中发现）

- 报告生成时方剂分析章节标题丢失 → 修正 md/docx 章节编号并改用 `match_score` 实际字段
- `formula_in_system` 的局限说明原含「君臣佐使」字样，会让「默认输出不含配伍角色」的验收被字面误判 → 改为「方剂配伍角色判定」，并补 `source_unverified` 字段
- 三名锚定中未映射药味不再被跳过：逐条输出 + `merge_guard` 提示同名未映射条目需人工确认

## v0.22.0 — 2026-12-31

**主题：新增 `tcm_clinic` 中医诊疗逻辑分析模块——证候判定依据审计、方证术语匹配、体质—证候统计关联、疗效评价统计审计；确定性计算，无 AI 辨证。**

回答的是："中医病案研究能不能不靠『AI 辨证』，而把每一步依据做成可复核的审计？"
答案：能——**证候只比对标准条目的匹配程度、方证只比术语、体质证候只给统计关联、疗效只给配对检验与 MCID 分区**；越界的话由 `clinic guard` 拒绝并记审计日志。

### 新增

- **`lingshu clinic` 模块**（`lingshu/tcm_clinic/`：`contract.py` / `vocab.py` / `libraries.py` / `analyses.py` / `guard.py` / `pipeline.py` / `report.py` / `cli.py`）
  - **数据契约 tcm_case**：Excel 四表（病例表 / 症状表 / 疗效表 / 体质得分表）或 CSV / JSON；硬阻断 `DEIDENTIFICATION_REQUIRED`、`ETHICS_APPROVAL_REQUIRED`、`SYNDROME_TERM_UNANCHORED`、`CONTROLLED_VOCAB_VIOLATION`、`TERM_LIBRARY_VERSION_REQUIRED`、`DUPLICATE_CASE_ID`；`PATHOGENESIS_CHAIN_MISSING` 只阻断方证匹配；`DEVICE_UNRECORDED` 等为警告
  - **证候判定依据审计**：病例字段 vs 标准条目（症状/舌/脉）逐条比对 → matched/unmatched/extra、coverage_ratio、extra_ratio、match_level（full/partial/insufficient，阈值可配置并记录依据），不出现「确诊」措辞
  - **方证术语匹配**：药物功用标签（逐条记录 source）vs 证候标准治则治法 → direct/partial/none + 依据，`match_score`（unweighted_count 口径写明），未收录药味单列；固定 limitations「术语匹配不等于疗效判定」
  - **体质—证候统计关联**：列联表、卡方（期望频数<5 且 2×2 → Fisher）、Cramér's V、逐对 OR + Woolf 95%CI（Haldane 校正）+ BH q；n<30 或期望频数<5 标 underpowered；`--correction` 非 bh/fdr → `MULTIPLE_TESTING_CORRECTION_REQUIRED`
  - **疗效评价统计审计**：Shapiro-Wilk → 配对 t / Wilcoxon；Cohen's d_z 或 r + 95%CI；MCID 缺失 → `not_assessable`，有 → `mcid_reached`/`mcid_not_reached`；n<10 标 underpowered；**统计检验（7.1）与临床意义（7.2）在 HTML/MD/DOCX 中物理分区**
  - **AI 边界守卫**：`lingshu clinic guard` 扫描 5 类越界措辞 → `AI_SYNDROME_DIAGNOSIS_FORBIDDEN` / `AI_EFFICACY_CLAIM_FORBIDDEN` / `AI_DATA_FABRICATION_FORBIDDEN` / `AI_CAUSAL_OVERREACH_FORBIDDEN` / `AI_MCID_REQUIRED`，可写 JSONL 审计日志
  - **报告**：`tcm_clinic报告.html/.md/.docx`、`tcm_clinic结果.xlsx`（8 个工作表）、`tcm_clinic_manifest.json`（输入 SHA-256、库版本、阈值及依据、校正方法、MCID、全量结果）
- **内置起步术语库**（全部 `source_status=待核实`，报告顶部回显版本号）：`tcm_syndrome_starter.csv`（11 证候）、`tcm_herb_functions_starter.csv`（61 味药）；`docs/中医术语标准登记.md` 逐条登记标准与核实状态
- **示例**：`examples/clinic/示例_病例.xlsx`（120 例合成演示数据，`make_example.py` 可复现）；实测 full_match 120/120、方证均分 0.88、体质证候 p=2.1e-47 V=0.82、VAS d_z=−2.14、MCID 缺失 not_assessable（`--mcid 2.0` → mcid_reached）
- **文档**：`docs/中医诊疗逻辑.md`（字段字典、门禁、四条链路、阈值依据、guard、T1–T12 对照、圆桌评审、局限）、`docs/中医术语标准登记.md`
- **测试**：`tests/test_tcm_clinic.py` 36 项——覆盖 T1–T12 与手算已知答案（BH、2×2 卡方 25.6、Cramér's V、d_z、OR）

### 修复 / 打磨（本轮自审中发现）

- 脉位/脉率/脉势（中/平/实）曾被计入「额外项」导致示例全员 partial_match → 额外项只计脉形，结构字段仍可参与匹配
- `python -m lingshu` 不传递退出码（`clinic check` 的 2、`guard` 的 1 都变成 0）→ `__main__.py` 改为 `raise SystemExit(main())`
- 包 `__init__` 导出 `guard` 函数遮蔽同名子模块，`cli.py` 里 `G.require_clean` 报错 → 改显式导入，导出名改 `guard_text`
- 极小 p 值被四舍五入为 0.0 → 改为三位有效数字科学计数
- docx 表格列数与数据列数不一致 → 补齐

### 兼容性

- 既有 `np` / `rx` / `wet` / `study` / `ui` / `manuscript` / `flora` / `orig` 行为不变；`lingshu clinic` 为新增子命令；全量测试通过（255 项）

## v0.21.0 — 2026-12-31

**主题：新增 `orig` 原创性自检模块——论文初稿的「AI 味」与「撞车」自查，以及不改数字的句法级改写。**

回答的是试用同学提出的问题：产出的论文能不能**自查 AI 写作风格、查重情况，并把明显模板腔降下来**。灵素的做法是：**可解释的风格学自检 + 本地 n-gram 查重自查 + 守恒校验的改写**；报告第一行就写明「不是官方检测器，分数不能对外声称为官方 AI 率/查重率」。

### 新增

- **`lingshu orig` 模块**（`lingshu/orig/`：`text.py` / `ai_style.py` / `similarity.py` / `rewrite.py` / `report.py` / `cli.py`）
  - **风格风险分（0–100）**：8 个可解释写作特征加权——模板化连接词密度、句长波动 burstiness、段落长度变异系数、句首重复率、4-gram 重复率、二元组 TTR、具体信息密度（数字/拉丁词/引文/计量词）、空泛修饰密度；每个特征列出当前值/权重/风险/两端参考端点，总分公式公开、可改
  - **高风险段落定位**：≥60 字且段落风险 ≥55 的段落按风险排序，写明命中的模板词、句长均匀度、重复 4-gram 与原文预览
  - **本地查重自查**：归一化（去标点空白、英文小写）后按连续 N 字（默认 13，`--shingle` 可调）n-gram 比对用户提供的语料（`--corpus`，可多次或目录），给出重复率、最长连续重合、片段起止位置与原文摘录、按来源拆分；未给语料则只做文内重复检测
  - **文内自我重复**：归一化 ≥12 字的重复句清单与近似占比
  - **修改清单**：把特征风险、高风险段落、查重片段、重复句转成逐条可执行的改法
  - **句法级改写（`--rewrite`）**：删/换模板词、删空泛修饰、拆长句（≥45 字，最多 2 处）；**每句改写前后对「数字 + 英文词 + 引文标记」做多重集守恒校验，不通过即回滚并记录于 `reverted`**；输出 `修订稿.md` 与 `修订稿.docx`
  - **报告**：`原创性自查报告.html`（自包含、KPI 卡片、可打印）、`原创性自查报告.md`、`orig_report.json`（含特征明细、片段、改写变更表、文档哈希、复现命令）
  - **样本不足保护**：单段不判段落均匀度、不足 3 句不判句长波动；Markdown 标题/表格分隔线不进统计（避免 `##` 污染句首统计）
- **CLI**：`lingshu orig check | rewrite`，支持 `.md/.txt/.docx`、目录批量、`--json` 机器可读摘要
- **UI**：`lingshu ui` 新增「⑤ 原创性自查」页签，上传文稿 + 多选语料 + 勾选「同时生成修订稿」，结果页出 KPI、内嵌报告与下载链接；接口 `/api/orig`
- **示例**：`examples/orig/示例_初稿_模板风.md`、`examples/orig/比对语料/往届论文_摘录.md`
- **文档**：`docs/原创性自检.md`（口径公式、端点来源、能力边界、圆桌评审记录、已知局限、FAQ、与直接问 AI 的区别）
- **测试**：`tests/test_orig.py` 25 项——AI 腔文本显著高于手写文本（82.7 vs 11.2）、单段/单句不误判、公式可复算、逐字照搬被判重、无关文本 0 命中、shingle 越严命中越少、改写数字/英文/引文守恒（并用「人为塞坏规则」验证回滚）、长句拆分、报告落盘、目录模式、真正的 `lingshu.cli.main(["orig", ...])` 入口

### 修复 / 打磨（本轮自审中发现）

- `read_doc_text` 对不存在的文件抛 `FileNotFoundError` → 改为返回空串 + 备注
- 替换词「随着研究的不断深入 → 近年来」造成时态冲突（「近年来…将会」）→ 改为删除；`综上所述`/`总的来说` 均换成「总的来看」导致新稿开头雷同 → 换成三个不同词
- 统计前剔除 Markdown 标题行、表格分隔线（此前 `##` 会被当成句首，污染「句首重复率」与分数）

### 兼容性

- 既有 `np` / `rx` / `wet` / `study` / `ui` / `manuscript` / `flora` 行为不变；`lingshu ui` 增加一个页签；全量测试通过

## v0.20.0 — 2026-12-31

**主题：新增 `flora` 模块——药用植物与中药资源研究（12 个研究类型），把"数据 → 可发表结论"这一段做成一键可复现的流程。**

回答的是另一个问题："通用大模型也能帮你分析植物数据，那这个项目还有什么用？"
答案同样只有一句话：**报告里的每个数字都能回指一张表、一个检验、一个数据来源版本；没有输入的，它不会编。**

### 新增

- **`lingshu flora` 模块**（`lingshu/flora/`：`contract.py` / `species.py` / `types.py` / `stats.py` / `analyses.py` / `report.py` / `cli.py`）
  - **12 个研究类型**：`taxonomy` 分类鉴定、`genetics` 遗传多样性、`physiology` 生理品质、`ecology` 生态适生、`cultivation` 栽培种植、`metabolism` 代谢成分、`microbiome` 微生物组、`breeding` 育种种质、`conservation` 保护评估、`postharvest` 采收加工、`biotech` 生物技术、`ethnobotany` 民族植物学（外加 `general` 通用）
  - **数据契约 `flora_sample`**：共有必填 + 按类型追加；重复 sample_id、物种不可归一、坐标缺失、图层版本缺失、合成数据混入均为**阻断**，每组重复数 < 3 标 `UNDER_POWERED` 且不给显著性结论
  - **物种正名归一**：内置 78 条常用药用植物（中文正名/别名/拉丁名/科），支持 `--species-ref` 覆盖；别名→medium、尾部匹配→low，**均要求人工确认**；查不到就阻断，不猜物种
  - **确定性统计内核**（`stats.py`，不依赖 sklearn/statsmodels）：Welch t / Mann-Whitney / ANOVA / Kruskal-Wallis + Cohen's d（含 95%CI）/ η² / ε²；Spearman 为主 + Fisher z 置信区间；卡方/Fisher + Cramér's V；α 多样性（Observed/Shannon/Simpson/Chao1）；Bray-Curtis + PCoA + PERMANOVA（含 `min_achievable_p` 提示）；Na/Ne/Ho/He/PIC；IRLS 逻辑回归 + AUC；环境包络 + 马氏距离；k-mer Jaccard 条形码比对；超几何富集；EOO/AOO 草案
  - **报告**：`flora报告.docx`（可改可批注）、`flora报告.html`（自包含图文）、`flora结果.xlsx`（每表一 sheet）、`tables/*.csv`、`figures/`（300dpi PNG + 可编辑 PDF/SVG）、`flora_manifest.json`（输入 SHA-256、参数、种子、跑过的块、跳过原因、限制、AI 边界）
  - **报告固定七节**：一页速览（只列 q<0.05 且声明无因果）→ 数据与门禁 → 方法 → 结果 → 限制与 AI 边界 → 复现与溯源 → 本类型验收判据
  - **诚实跳过**：没有参考序列库不做物种鉴定、没有基因集不做通路富集、没有背景点不假装跑 MaxEnt（退化为包络法并写明）、分布点 < 5 不给 EOO/AOO
- **CLI**：`lingshu flora types | init | check | run | species`
  - `init` 生成项目目录 + 四 sheet 模板（填表说明 / 样本表 / 字段清单 / 错误码）+ 该项目专用的 `使用说明.md`
  - `check` 只做门禁自检，返回码 2 表示有阻断项
  - `run` 支持 `--json` 输出机器可读摘要（供 AI 助手读取，避免 AI 自己编数字）
- **文档**：`docs/flora使用说明.md`（12 类型对照、字段详解、门禁错误码、结果解读、与 AI 协作提示词、FAQ）、`docs/flora数据源登记.md`（数据源许可证与计算口径登记，未核实条目显式标【待核实】）
- **测试**：`tests/test_flora.py` 26 项——用**已知答案**验证统计量（BH 手算、Shannon=ln4、He/Ho/PIC 手算、AUC=1、BC 距离完全分离、超几何富集），并覆盖门禁阻断、诚实跳过、报告落盘、CLI 返回码

### 修复

- Excel 样本表自动挑「样本表」sheet（避免误读说明页导致"缺 sample_id"）
- 相关分析跳过零方差变量，避免 `ConstantInputWarning`
- 坐标不再被误当作品质指标进入相关矩阵
- 门禁未通过时仍产出 HTML/manifest 说明阻断原因（xlsx 写占位表，不再因空表崩溃）

### 兼容性

- 既有 `np` / `rx` / `wet` / `study` / `ui` / `manuscript` 行为不变；全量测试 194 项通过

## v0.19.9 — 2026-12-31

**主题：论文核验（`np audit`）——把论文里的每个数字对回真实台账；结果指纹（`np fingerprint`）——一页纸交给导师复核。**

回答的问题是："通用大模型也能写出一篇网络药理学论文，那这个项目还有什么用？"
答案落在一件事上：**论文里的数是不是从这批数据里算出来的，只有台账能回答。**

### 新增

- **`lingshu np audit`（论文核验）**（`lingshu/np/audit.py`）
  - 输入论文（docx/md/txt）+ 结果目录，逐条核验四类内容：数值、基因、通路、成分
  - **语义量词绑定**：中文量词决定数字该对哪个计数——"132 个活性成分"直接比 `n_compounds`，
    不等即判 🔴 红线并写出"论文写 132，本次结果 78"，而不是随便撞上某张表里的一个 132
  - **局部计数保护**：模块内节点数、通路内基因数、括号里的靶点数不会误判成全局计数
  - **红线扫描 7 项**：实验性表述（上调/下调/WB/qPCR/免疫组化）、对接声称无产物、验证声称、
    DL 筛选声称（数据源无 DL 字段）、口径混用、无来源数字占比过高、药味数不符；
    已如实声明的局限（"本文未做实验验证""今后需动物实验"）自动降为豁免，不冤判
  - **降噪**：参考文献区整体剔除（卷期页码不核验）、年份/图表编号/章节号/文献引用号/派生近似值豁免、
    四舍五入容差匹配（96.2543 写成 96.25 视为可溯源）、整数只对计数类数值匹配
  - 产物：`论文核验报告.md`（A/B/C 分级 + 红线清单 + 查无来源的数字表 + 不在结果集的基因 + 不存在的通路名）、
    `论文核验明细.csv`
  - `--extra` 可并入敏感性分析、严格口径等目录的台账
- **`lingshu np fingerprint`（结果指纹）**（`lingshu/np/fingerprint.py`）
  - 一页纸：工具与版本、生成时间、复现命令、关键数字表、参数表、数据源（URL + 抓取时间）、
    全部文件 sha256（前 16 位）、以及"怎么验证这份结果"三步
- **文档**：`docs/论文核验.md`（判定分级、实测对照、使用顺序）

### 实测对照（七参片 × MAFLD，同一份结果目录）

| 论文 | 结论 | 关键 |
| --- | --- | --- |
| 基于台账写出的初稿 | **A 级** 98.7%，红线 0 | 每个数字都能回到 counts 或某张表 |
| 模拟"裸 AI 凭印象"写的稿 | **C 级** 64.7%，红线 10 | 132≠78、486≠1787、1863≠1200、287≠339、6942≠8336 + 5 处未做实验却写实验 |

### 测试

新增 `tests/test_v19_9_paper_audit.py`（5 项）：台账收集、干净论文判 A、"幻觉论文"被抓（红线 ≥2、假基因/假通路判待核）、
参考文献区剔除、四舍五入容差（且整数不做容差）。全量 168 项通过。

---

## v0.19.8 — 2026-12-30

**主题：双口径对照一条命令搞定（`--compare-review`）、敏感性分析内置「剔除复核成分」场景、Release 资产一键构建。**

### 新增

- **`lingshu np run --compare-review`（双口径对照）**（`lingshu/pipeline.py`、`lingshu/viz/plots.py`）
  - 主口径跑完后自动以「剔除全部复核标记成分」的严格口径**完整重跑一遍**（写到 `结果目录/review_strict/`），
    无需手动跑两次、也不会忘掉其中一次
  - 结果目录新增：`review_compare.md`（对比表 + 一句话结论 + 重合通路）、`tables/review_compare.csv`
    （进 Excel 与 report.html）、`figures/10_review_compare.png/pdf/svg`（7 个核心指标并排柱状图）；
    `methods_zh.md` 自动补一句结论、`run_manifest.json` 记录 `params.compare_review` 与 `review_compare` 摘要
  - 实测（七参片 × MAFLD）：活性成分 78→49、共同靶点 339→101、PPI 边 8336→1564、显著 KEGG 121→105，
    枢纽基因前 10 位重合 7/10、KEGG 前 20 条通路重合 13/20，全程约 69 秒
- **`lingshu np sensitivity` 新增标准场景「剔除复核成分（成分可信度口径）」**（`build_scenarios`）
  - 排在基线之后第 2 位，结果表新增 `n_review_dropped` 列；场景说明写明"这是成分口径变更而非阈值扰动，
    Top 名单重合度下降属预期，重点看核心通路是否仍居前列"
  - 实测该场景与独立 `--drop-review` 运行完全一致（49 成分 / 101 共同靶点 / 1564 边 / 105 显著 KEGG）
- **合规自检 +2 项**（`lingshu/compliance.py`）：「成分可信度复核（review_flag）」与「双口径对照（全量 vs 剔除复核成分）」
- **本地 Web UI**（`lingshu ui`）：高级参数区新增「剔除复核标记成分（严格口径）」与「双口径对照」两个勾选框，后端 `NPOptions` 已接通
- **`scripts/build_release.py`**：一条命令构建 wheel + sdist + bundle（使用包）并可 `--upload` 到对应 GitHub Release；
  补上 v0.19.6/v0.19.7 两次 Release 漏传安装包资产的口子

### 文档

- `SKILL.md`：参数表补 `--drop-review` / `--compare-review` / `--verify-enrichr`，新增「成分可信度复核」一节（含对用户怎么回答）
- `docs/成分可信度复核.md`：补第 5–7 条（`--compare-review` 产物清单、敏感性场景、合规自检）
- `使用说明.md` / `README.md` / `CITATION.cff` / `pyproject.toml` / `lingshu/config.py` 版本同步到 0.19.8

### 测试

- 新增 `tests/test_v19_8_compare_review.py`（6 项）：场景表顺序与唯一性、`NPOptions.compare_review` 默认值、
  合规自检两项（有/无 `review_compare.md` 两种状态）、对比图三格式输出、`np sensitivity` 的复核场景被正确识别、
  `np check` 复核计数（`n_review_flagged`）

---

## v0.19.7 — 2026-12-30

**主题：成分可信度复核层（初级代谢物/溶剂/跨药材错配拦截）与"剔除后结论是否稳定"的实证。**

### 背景（为什么必须加这一层）

在七参片 × MAFLD 实测中，SymMap 聚合的成分-药材表把大量初级代谢物与错配条目带进了"活性成分"名单：
`Alanine`、`Glycine`、`1,3-Propanediol`、`Citric Acid`、`5-Hydroxymethylfurfural`（加工产物）、
`p-Cresol`（肠菌代谢物，靶点 1150 个）、`Benzoic acid`（663 个），甚至出现**氯霉素**（抗生素）、
阿托品、青蒿素被记在丹参名下。若照原样写进论文，"活性成分表"会被审稿人一票否决，
且这些泛靶点条目会把网络规模与富集结果整体抬高。

### 新增

- **成分复核标记 `lingshu/np/review.py` + `lingshu/data/compound_review_cn.csv`（54 条，人工维护）**
  - categories：初级代谢物 / 溶剂与简单化合物 / 简单芳香化合物 / 糖类 / 脂肪酸 / 内源性物质 / 加工产物 / 微生物代谢物 / 疑似跨药材错配 / 已知非植物成分
  - 匹配用词边界正则（`\bpattern\b`），避免 `Ethanol` 误伤 `2-Phenylethanol`、`Benzoic acid` 误伤 `2,6-Dihydroxybenzoic acid`
  - 跨药材规则带"合法药材"白名单：`Baicalin` 记在黄芩名下不标记，记在丹参名下才标记
  - **只标记不删除**：筛选表新增 `review_flag` / `review_reason` 两列，原始数据一字不动，保证可追溯
- **`tables/compound_review.csv`**：单独一张复核清单（名称/药材/OB/靶点数/原因），答辩或投稿时可逐条核对
- **CLI `--drop-review`**：需要"严格口径"复跑时一键剔除被标记成分；`run_manifest.json` 记录 `n_review_flagged` 与是否启用
- **方法学自动声明**：`methods_zh.md` 写明"共 N 个成分中 M 个被标记为需人工复核……删除后结论是否稳定见敏感性分析"，避免论文里出现"未加说明的成分表"

### 实测（七参片 × MAFLD，同一数据包）

| 口径 | 活性成分 | 共同靶点 | PPI 节点/边 | 显著 KEGG | 枢纽基因 Top10 重合 |
| --- | --- | --- | --- | --- | --- |
| 基线（保留并标记） | 78 | 339 | 339 / 8336 | 121 | — |
| 剔除 29 个复核成分 | 49 | 101 | 101 / 1564 | 105 | 7/10 |

两套口径下 `Lipid and atherosclerosis`、`AGE-RAGE signaling pathway`、`PI3K-Akt signaling pathway`、
`Non-alcoholic fatty liver disease` 始终位居前列，说明"七参片经炎症-脂代谢网络作用于 MAFLD"的核心结论
不依赖那些可疑成分——这正是论文里该写的话，而不是把 78 个成分全部当作药效物质。

### 测试

- 新增 `tests/test_v19_7_compound_review.py`（4 项）：标记命中、跨药材白名单、原因可读、词边界不误伤

---

## v0.19.6 — 2026-12-30

**主题：中文疾病名/缩写解析、STRING 基因名歧义拦截、KEGG 通路分类与跨平台交叉验证（七参片 MAFLD 网络药理学实测驱动）。**

### 新增

- **疾病名别名层（中文病名 / 缩写 / 旧称 → EFO·MONDO）**（`lingshu/sources/disease_alias.py` + `lingshu/data/disease_aliases_cn.csv`）
  - 收录 80+ 条逐条核对过条目 ID 的映射：`MAFLD`/`脂肪肝`/`代谢相关脂肪性肝病` → `EFO_1001248`，`T2DM`/`2型糖尿病` → `MONDO_0005148`，`痛风` → `MONDO_0005393` 等；每条带 `note` 说明映射口径
  - `resolve_disease()` 改为「别名表 → Open Targets 全文检索 → 归一化长名重试」，`MAFLD`、`脂肪肝`、带连字符的长英文名都能解析
  - 解析来源写入 `run_manifest.json` 的 `disease_resolution`，并自动写进 `methods_zh.md`（可直接粘进论文方法学）
  - 无法解析时给出候选病名与三条退路（英文正式名 / 中文病名 / `--disease-genes` 自备基因列表），不再只抛一句"无法解析"
- **STRING 基因名歧义拦截 + 名称核对表**（`lingshu/sources/string.py` 新增 `mapping()`、`filter_to()`）
  - 实测踩到 STRING 把 `VDR` 解析成 `CYP27B1`、`VEGFA` 解析成 `COL18A1`：旧版会把这两个外来蛋白混进 PPI 网络，同时丢掉原本的靶点，且不留痕迹
  - 现在 PPI 边一律裁剪到"共同靶点"集合内，并输出 `tables/string_symbol_check.csv` 逐条核对；方法学段落自动写明哪些基因因此度为 0
  - 主流程与参数敏感性分析共用同一裁剪函数，避免同一篇论文里两张表口径不一致
- **KEGG 通路分类与"谨慎解读"标记**（`lingshu/sources/genesets.py`）
  - 用 KEGG 官方 BRITE（`br08901`）补 `pathway_class` / `pathway_class_cn` / `pathway_subclass` / `interpret_caution` 四列
  - 感染性疾病、肿瘤、物质依赖类通路自动标记，方法学段落给出条数与解读提示；`Lipid and atherosclerosis`、`Non-alcoholic fatty liver disease` 等与研究适应症直接相关的通路不会被误标
- **Enrichr 交叉验证修复**（`lingshu/cache.py` 支持 multipart 表单、`genesets.enrichr_live`）
  - 旧版 `addList` 用 urlencoded 提交会被 Enrichr 返回 400，`--verify-enrichr` 一直静默失败；现在用 multipart 提交，并输出 `tables/enrichr_check.csv`（含与本地超几何结果前 30 条的重合标记）
  - 实测：七参片 MAFLD 数据本地前 30 条通路有 27 条与 Enrichr 前 30 条重合
- **`python -m lingshu` 入口**（`lingshu/__main__.py`）：仓库根目录直接跑最新源码，不必重装

### 修复

- `data auto` 生成的药材表拉丁名含换行（`Salviae Miltiorrhizae\nRadix Et Rhizoma`），Excel 里同一味药被拆成两行、按药材分组统计失真；现在解析与写包两处都做空白归一
- 敏感性分析表新增 `note` 列：数据包构建时已按 OB 过滤的情况会明确写出"本场景实际与基线相同"，不再让人误以为放宽 OB 有效
- 证据分级句子重复括注（`L2_数据库关联（数据库关联）`）改为 `L2 数据库关联`
- `run_manifest.json` 的 `command` 字段在使用 `python -m lingshu` 时记录为 `lingshu …`，不再是 `__main__.py` 路径

### 测试

- 新增 `tests/test_v19_6_disease_alias_and_ppi.py`（7 项，全部离线）：别名解析、归一化、未收录病名不给错误候选、STRING 名称核对、PPI 裁剪、KEGG 分类、multipart 缓存键

---

## v0.19.5 — 2026-12-30

**主题：真实医院点评处方表兼容 + 药名/性味归经表扩充 + 核心药组支持率约束（临沧痛风处方实测驱动）。**

### 修复与增强

- **修复医院「点评工作表」类处方表解析**（`lingshu/rx/io.py`）
  - 处方组成别名新增 `处方药品使用情况`、`药品使用情况`、`处方用药情况` 等；点评/管理列（问题分析、点评、药师、金额、味数等）列入元数据词，不再被误判为组成列
  - 解析处方组成时自动剥离 `配方颗粒`、`免煎颗粒`、`中药饮片` 等剂型后缀，保留 `甘草片`、`麸炒苍术`、`燀桃仁` 等炮制信息
  - 过滤括号用法说明拆出的「炒」「研磨分次服」等碎片；跳过表尾「合计/平均/统计范围」等脚注行
  - 用临沧市中医医院 349 首痛风处方实测：正确识别 349 首方、4777 条药味记录（与表脚注 A=4777 一致）、4773 条克剂量；`问题分析` 列不再进入药物统计
- **中药别名与性味归经表扩充**
  - `herb_aliases_cn.csv` 新增 58 条常见医院饮片/炮制品/别名归并（粉萆薢、绵萆薢→萆薢，党参片→党参，盐车前子/包煮车前子→车前子，酒萸肉→山茱萸等）
  - `herb_properties_cn.csv` 新增约 100 味临床常用药的性味、归经、功效分类（土茯苓、萆薢、威灵仙、川牛膝、防己、独活、石韦、车前草、秦艽、丝瓜络等），内置表由 190 味扩至 290 味
- **MIE 核心药组新增最小支持率约束**
  - `lingshu rx run --core-min-support`（默认 0.05，0–1）：核心药组需同时满足支持方剂数 ≥ max(惩罚度, ⌈支持率×方剂数⌉)，避免个别医师高度重复的固定方（如 30 首近同方）垄断「高 MIE 核心药组」
  - `run_manifest.json` 与 `methods_zh.md` 同步记录该参数；核心药组/候选新方仍明确标注为数据挖掘假设、需临床与实验验证
- 新增回归测试：`test_hospital_review_sheet_composition_column_and_suffix`、`test_core_combinations_min_support_freq`

---

## v0.19.4 — 2026-12-30

**主题：论文写作工作包——真实结果 + 作者大纲 + 参考例文 + 文献核验，杜绝“写论文靠编”。**

### 新增

- **`lingshu manuscript` / `lingshu study` 支持作者大纲与参考例文**
  - `--outline 我的大纲.md`：保留作者大纲/思路原文，写作时按其分节与核心观点组织（支持 md/txt/docx/pdf）
  - `--examples 例文1.pdf 例文2.docx`：只抽取例文的标题层级、章节结构、篇幅与哈希，**不复制原文**，也不搬运例文数据
  - `--target-journal "目标期刊/要求"`：写入写作工作包，提醒按目标期刊调整格式/图表
- **新增 `lingshu/writing.py`，每次生成论文素材包时同步输出写作工作包**
  - `写作工作包.md/.docx`：写作红线（不得编造数字/文献、例文只学结构、作者大纲优先）、作者大纲原文、例文结构摘要、事实简介、写作骨架、待补证据清单、给 AI 的写作提示词
  - `事实台账.csv`：从真实 `run_manifest.json` / `tables/*.csv` 抽取的每条事实（`fact_id`、模块、指标、数值、单位、来源文件、来源字段、备注）
  - `用户材料登记.csv`：大纲/例文文件名、字数、识别到的章节标题、SHA-256 摘要与备注
  - `文献核验清单.csv`：内置方法学引用逐条列出，标注「请作者核对原文与目标期刊格式后引用」
  - `事实引文对照表模板.csv`：写作时逐句填写句子/论点 → fact_id → ref_id → 是否核对原文
- `manuscript/manifest.json` 记录 `outline` / `examples` / `target_journal` 输入与写作工作包输出

### 文档与 AI 协同

- **`AI协作指南.md` 新增第 1 节第 8 步「论文写作专项」**：材料收集、硬性写作规则（数字只用事实台账、文献必须可核验、例文只学结构、作者大纲优先、区分结果/文献/推测、不覆盖用户原稿）、交付物与回复结构；新增红线 9–11；新增模板 F（只有大纲/例文尚未分析）与模板 G（修改/润色草稿），模板 D 升级为大纲+例文+事实台账流程
- `使用说明.md` 新增 3.4 节「论文写作工作包」、study/manuscript 参数、输出文件说明与 FAQ Q5.1；`README.md`、`SKILL.md`、`AGENTS.md`、`学习与教学指南.md`（新增路径 D）同步
- 使用说明版本号更新到 0.19.4

### 测试

- 新增 `tests/test_v21_writing_pack.py`：事实台账数值/来源校验、无大纲时默认提示、有大纲+例文时工作包生成、例文只登记结构不复制原文、文献核验清单、事实引文对照表模板、缺失大纲报错、文档入口与版本号检查

---

## v0.19.3 — 2026-12-30

**主题：学习与教学 + 零安装协同细节打磨（让更多学生/老师能用灵素学做科研）。**

### 新增

- **`学习与教学指南.md`（根目录）**
  - 3 条学习路径：A 处方数据分析入门（60–90 分钟）、B 网络药理学入门（2–3 小时）、C 完整科研流程 `study`（半天），每步给命令、要看哪些文件、要回答的检查问题与小作业
  - 「用 AI 软件当学习伙伴」提示词：要求 AI 真实运行 demo、逐步讲解、出检查问题，不直接代写作业、不编造数字
  - 给老师的 2 小时实验课教案、提交/验收建议、防代写办法、评分参考与 4 个课程大作业题目
  - 学习常见问题（不会安装、没有数据、Windows 禁装 C 盘、在线接口失败等）
- **`lingshu rx demo` 自动导出 `demo_input.csv`**：`rx demo --out ./demo_rx` 会把内置 30 首安神方复制到输出目录，可直接用于 `lingshu study --rx-input ./demo_rx/demo_input.csv --herbs-from-rx 1 ...`，学习完整流程不再需要手找内置文件
- README、使用说明、AI 协作指南、SKILL.md 同步加入《学习与教学指南》入口与模板 E 指引
- `MANIFEST.in` 纳入 `学习与教学指南.md`

### 安装与自检加固

- **`scripts/install.sh`**：新增 Git Bash / MSYS / Cygwin / WSL 的 C 盘守卫（路径 `/c/...`、`/mnt/c/...` 直接拒绝），并把 `LINGSHU_HOME` / `PIP_CACHE_DIR` / `TMPDIR` 指到仓库旁非 C 盘目录
- **`scripts/install.ps1`**：改为 UTF-8 BOM，Windows PowerShell 5.1 下中文提示不再乱码
- **`lingshu doctor`**：额外打印安装位置与当前目录，方便 AI 协作与排查「仓库是否在 C 盘」

### 测试与文档

- 测试补充：学习与教学指南存在与链接、`install.sh` C 盘守卫、`install.ps1` BOM、`rx demo` 导出 `demo_input.csv` 逻辑
- 版本号与使用说明下载文件名更新到 0.19.3

---

## v0.19.2 — 2026-12-30

**主题：零安装 AI 协同——不会安装的用户可以把仓库链接直接发给 AI 助手，由 AI 与灵素仓库协同完成真实科研 / 学习任务。**

### 新增

- **`AI协作指南.md`（根目录）**
  - 第 0 节「最省事的一句话用法」：可直接复制的提示词，连同数据/要求发给支持代码执行的 AI 助手
  - 给 AI 的标准接手流程：读仓库文档 → 自动克隆/创建虚拟环境/`pip install -e .`/`lingshu doctor` → `rx check` 体检用户数据 → 按需求跑 `rx run` / `study` / `np run` → 验收产物 → 交付解读
  - 5 类场景复制模板（处方+疾病全流程 / 只做处方挖掘 / 只有药味+疾病 / 解读已有结果与写论文 / 学生老师学习教学）
  - 用户数据怎么给 AI（Excel/CSV、粘贴 CSV、药味清单、疾病靶点、已有结果目录）
  - 红线规则：不编造数字、不假装运行、不绕过 TCMSP 登录墙、不伪造 DL、药物关联不能写成实验证实、候选新方只是假说
  - 「如果 AI 助手不能执行代码怎么办」的明确处理方式
- README 顶部、`使用说明.md` 第 0/5 节与 FAQ Q0 增加「不会安装？把仓库链接发给 AI 助手」入口与复制话术
- `SKILL.md` 顶部新增「零安装协同（用户只给仓库链接 / 本机未安装时）」：指示 Agent 自动克隆、安装、自检并继续跑分析；更新网页界面与处方输入格式说明（v0.19 能力）
- `AGENTS.md` 新增「当用户把仓库链接 + 数据/要求发给你时」协同约定（只分析不改代码、不编造、交付真实文件）
- `MANIFEST.in` 纳入 `AI协作指南.md`、`SKILL.md`、`AGENTS.md`，源码包/使用包随仓库一起分发

### Windows 禁装 C 盘（硬性规则）

- **`scripts/install.ps1` 强制保护**
  - 检测到仓库位于 C 盘（`C:\...`，含桌面/下载）直接报错拒绝安装，并提示移动到 D:/E:/F: 等非系统盘（如 `E:\Lingshu\kk-lingshu`）
  - 自动把 `LINGSHU_HOME`（数据/缓存）、`PIP_CACHE_DIR`（pip 缓存）、`TMP`/`TEMP`（临时目录）指到仓库旁的非 C 盘目录 `.lingshu_home` / `.pip-cache` / `.tmp`；若用户显式指向 C 盘则报错退出
  - 生成 `lingshu_activate.ps1`：以后一条命令即可激活 `.venv` 并保持非 C 盘环境变量
- **`lingshu/config.py` 运行时保护**
  - 新增 `is_c_drive()` / `assert_not_c_drive()`；Windows 下 `LINGSHU_HOME` 显式指到 C 盘直接抛清晰错误
  - Windows 未设置 `LINGSHU_HOME` 时，`home()` 自动选择 D:/E:/F: 等第一个可用非 C 盘（≥200MB 空闲）的 `LingshuHome`；机器只有 C 盘时拒绝写入并提示使用外接盘/云主机
  - Linux/macOS 行为保持不变（仍为 `~/.lingshu`，可用 `LINGSHU_HOME` 覆盖）
- **`lingshu ui` 与 `lingshu doctor` 的非 C 盘保护**
  - `ui.resolve_out_root()`：Windows 当前目录在 C 盘时，UI 产物自动改写到非 C 盘数据目录 `home()/ui_runs`；`LINGSHU_UI_RUNS` 显式指到 C 盘会被拒绝
  - `lingshu doctor` 在 Windows 增加「Windows 非 C 盘保护」检查项（当前目录与缓存目录都不在 C 盘才为 OK）
- **文档与 AI 协同同步写入规则**
  - `AI协作指南.md`：提示词第 5 条、Windows 安装命令示例（E 盘）、红线第 8 条
  - `SKILL.md` / `AGENTS.md`：零安装协同中 Windows 强制选非 C 盘、禁止装进桌面/下载/`C:\Users`/`C:\Temp`；只有 C 盘时停下来告知用户
  - `README.md` / `使用说明.md`：安装章节改为非 C 盘虚拟环境命令，FAQ 新增 Q0.1「提示不能安装到 C 盘怎么办」
  - `.gitignore` 忽略 `lingshu_activate.ps1`、`.lingshu_home/`、`.pip-cache/`、`.tmp/`

### 测试与文档

- 新增 `tests/test_v20_ai_collaboration.py`：校验 AI 协作指南、README/使用说明入口与链接、SKILL/AGENTS 零安装与非 C 盘规则、`install.ps1` 的 C 盘守卫、`config.is_c_drive/assert_not_c_drive`、MANIFEST 纳入
- `使用说明.md` 重写第 5 节（零安装协同 + 5 类场景 + 给 AI 的硬性要求），版本号与下载文件名更新到 0.19.2

---

## v0.19.1 — 2026-12-30

**主题：网页界面与命令行能力对齐——术语规范化、两/钱换算与 Word/Excel 一键下载。**

### 新增

- `lingshu ui` 处方分析「高级参数」新增：
  - **术语规范化** 勾选框（别名/炮制归并 + 剂量换算 + 十八反十九畏/马兜铃酸核查，输出规范化审计表）
  - **1 两 = 多少克** 输入框（不填不换算；与命令行 `--liang-grams` 一致）
- 处方分析结果页新增 **下载 Word 报告**（`处方分析报告.docx`）与 **下载 Excel 表格**（`处方分析结果.xlsx`）按钮；服务端补 `.docx` MIME 类型
- UI 上传提示更新：明确支持中文契约列、旧长表、宽表、组成字符串表、Excel 多工作表/标题行/GBK

### 测试与文档

- 新增 UI 回归测试：页面包含 `rxNormTerms` / `rxLiang` / Word/Excel 下载入口，`.docx` 文件服务 MIME 正确
- `使用说明.md` 补充 UI 与命令行同口径说明

---

## v0.19.0 — 2026-12-30

**主题：面向真实医院导出数据的处方读取加固（多格式、多工作表、标题行、GBK、HIS 列名、组成字符串、单列处方、炮制括号与单位），确保今晚真实处方试用不卡在“文件读不进来”。**

### 新增

- **`lingshu/rx/io.py`：处方文件鲁棒读取层**
  - 自动编码（UTF-8-BOM / GBK / GB18030 / UTF-8）与分隔符（逗号/制表符/分号）探测
  - Excel 多工作表自动挑选最佳数据表；表头前标题行、空行、重复表头、「合计/小计/注：…」行自动跳过
  - 列名别名统一：中文输入契约列 `处方编号/处方名称/药名/剂量/单位/炮制/君臣佐使/出处/版本/备注`、HIS 导出列 `处方号/患者姓名/药品名称/单次剂量`、宽表 `处方名称` 首列、空首列表头、占位药列 `药1/药2`
  - **组成字符串表**（一行一首方，一列为 `处方组成/药物组成/组成/中药处方` 等）：拆分 `黄芪30g、当归10g`、`黄芪30g当归10g`、`甘草(炙)6g`、`黄芪(30)`、`生姜3片` 等，去掉 `（后下）/（先煎）` 等煎服注记并写入备注
  - **单列「处方」** 或「方名 + 处方」内容像多味药组成时自动改判为组成列
  - 剂量单位安全换算：`g/克/mg/kg/μg` 换算；`片/枚/条/粒/钱/两/袋/包/丸…` 不强行换算；区间剂量不取中值
- **`parse_herb_cell` 增强**：支持 `甘草(炙)6g → 炙甘草 6g`、`炙甘草（先煎）6g → 炙甘草 6g`、`黄 芪 30g → 黄芪 30g`；非克单位（片/枚/两/钱等）不再误记为克剂量

### 修复

- **炮制列与煎服注记混淆**：`炮制=后下` 不再拼成「后下砂仁」，只作为煎服注记写入 `notes`/`decoction_note`；`炮制=炙` 仍正确合并为「炙甘草」
- **炮制品属性表误报“未收录”**：`炙甘草/炒白术/炙黄芪/法半夏/醋柴胡/炒酸枣仁` 等经别名/炮制前缀回退匹配属性表；`rx check` 的属性匹配数恢复准确
- **`rx run` / `np run` 命令行输出**：除 HTML 报告外补打 Excel 与 Word 报告路径，方便直接打开可编辑 Word
- **`rx normalize` 与 `rx run` / `rx check` 读取口径统一**：两条入口共用同一套读取与列识别逻辑，避免同一文件两个命令读出不同方剂数

### 测试与文档

- 新增 `tests/test_v19_robust_input.py`（11 条）：组成字符串括号/单位/间距、单列「处方」、GBK 宽表、重复表头与合计行、Excel 标题行与多工作表、炮制不污染药名、括号炮制与非克单位、HIS 列名、炮制品属性回退、空首列表头与药1/药2占位列、中文契约 XLSX 双入口一致
- `使用说明.md` 更新：支持格式清单、`rx check`/`rx run`/`study` 实操建议（模板仅 3 首方，全流程试用请用 `rx demo` 30 首方或真实处方；小样本可调低 `--min-count` / `--min-support`）、FAQs 与版本号

---

## v0.18.0 — 2026-12-30

**主题：面向普通用户的使用说明与可分发包（wheel / sdist / 使用包 zip / 一键安装脚本），并修复输入契约在 `rx check` 与普通 `rx run` 中的解析缺口。**

### 新增

- **`使用说明.md`（根目录，给第一次使用的用户）**
  - 三种入口怎么选（`lingshu ui` / `lingshu study` / 交给 AI 用 `SKILL.md`）
  - 安装三条路：Release wheel、源码 `pip install -e .`、`scripts/install.sh` / `scripts/install.ps1` 一键虚拟环境
  - 5 分钟跑通示例与输出打开方式
  - 自己的处方（输入契约列说明、模板、`rx check` 体检、`rx run` / `rx normalize` / `study --rx-input --herbs-from-rx`）与自己的药味（自动建包 / 自备疾病靶点 / TCMSP 导入）
  - `study` 输出目录逐项解读（哪个文件给导师、哪个给论文 Methods、哪个给审稿/复现），以及科研解读边界
  - 把项目交给 AI 时的三套指令模板（直接分析 / 解读已有结果 / 写 Methods Results）+ 给 AI 的硬性要求
  - FAQ（找不到命令、安装慢、药名未解析、TCMSP/SymMap DL 口径、在线接口不可达、可疑药名、宽表/带剂量、Word 转 PDF、跨平台对照、更新/卸载）与命令速查表
- **`examples/处方模板.csv`**：输入契约格式模板（3 首示例方、17 条用药、含炮制/君臣佐使/出处/片剂单位演示）
- **`examples/疾病靶点示例.txt`**：自备疾病靶点文件格式示例（每行一个基因，`#` 注释）
- **一键安装脚本 `scripts/install.sh` / `scripts/install.ps1`**：在仓库目录创建 `.venv`、安装依赖与灵素、运行 `lingshu doctor`；不修改系统 Python；支持 `LINGSHU_WHEEL` 指定离线 wheel 与 `PIP_INDEX_URL` 镜像
- **可分发包**：GitHub Release 附件提供 `lingshu-0.18.0-py3-none-any.whl`、`lingshu-0.18.0.tar.gz` 与 `lingshu-0.18.0-bundle.zip`（使用包：wheel + 使用说明 + 示例模板 + 安装脚本）
- `README.md` 顶部新增《使用说明》显著入口

### 修复

- **输入契约在 `rx check`与普通 `rx run` 中解析错误**：`lingshu/rx/core.py::load_formulas` 之前只认旧长表 `formula_id/formula_name/herb` 与宽表，遇到 `prescription_id/prescription_name/herb_name/dose/unit/processing` 契约列会把表头当药名（17 首方、30 味“药”、DEMO01/佐/使 等全部误识）。现统一识别中英文契约列名：
  - 支持 `prescription_id` / `formula_id` / `方剂编号`，`prescription_name` / `formula_name` / `方名`，`herb_name` / `herb` / `药名/药物/药味`、`dose/剂量/用量`、`unit/单位`、`processing/炮制`
  - 无编号列时按方名聚合自动编号（之前逐行编号会把同一首方拆成多首）；`dose` 与 `unit` 自动合并，`mg/kg` 换算为克，片/枚/两/钱等非克单位不强行换算（保留缺失）、`processing` 与药名联合（甘草+炙 → 炙甘草）
  - `check_formulas` 的 `has_dose` 改为「确有剂量值」判断（之前恒为 True）
- 新增测试 `tests/test_v18_packaging.py`：契约模板可被 `rx check` 正常解析（3 首方 / 17 条 / 剂量 16 条 / 无 DEMO 可疑药名）、方名聚合、剂量与单位换算、`使用说明` 关键章节与 README 入口存在

---

## v0.17.0 — 2026-12-30

**主题：跨工具结果对照 `lingshu np benchmark`（与 TCMNPAS / HerbiV / BATMAN-TCM 2.0 / 论文附表做可复现的集合比较）。**

### 新增

- **`lingshu/benchmark.py`**
  - `ours_values(run_dir, kind)`：从灵素 `np` 输出读取比较集合，支持 `shared_targets`（默认）/ `disease_targets` / `ppi_nodes` / `hub_genes` / `compounds`
  - `extract_values(path, kind, explicit_col)`：读取参考文件（csv/xlsx/txt 单列或制表符表），自动识别 `gene / Gene / gene_symbol / Gene.symbol / symbol / target / Target / gene_name` 等列名；`compounds` 大小写不敏感；可 `--ref-col` 指定列
  - `compare_sets(ours, ref)`：输出 `n_ours, n_ref, n_intersection, n_only_ours, n_only_ref, jaccard, overlap_coefficient, precision, recall, f1` 与 `only_ours/only_ref/intersection` 清单
  - `run_benchmark(run_dir, refs, out, kind, ref_col)`：支持多个 `名称=文件` 参考集；写出 `benchmark_summary.csv`、`benchmark_report.md`（汇总表 + 解读提醒）、`交集_<平台>.txt` / `仅灵素_<平台>.txt` / `仅参考_<平台>.txt`、`benchmark_manifest.json`
- **CLI `lingshu np benchmark --run DIR --ref 名称=文件 [--ref ...] [--kind ...] [--ref-col ...] --out DIR [--json]`**
- **文档 `docs/跨工具对照与Benchmark.md`**：支持口径、命令、指标公式、与 TCMNPAS / HerbiV / BATMAN-TCM 2.0 对照步骤、差异解读顺序、局限（只做集合层面、不内置/不抓取第三方结果、不评价优劣）
- 测试 `tests/test_v17_benchmark.py` 4 条：集合指标与空集安全、参考文件列名自动识别（csv/txt/compounds/显式列）、多参考集输出文件与各口径、CLI JSON 接口

---

## v0.16.0 — 2026-12-30

**主题：证据分级与分层溯源（成分-靶点关系按来源性质分级，贯穿表、Methods、报告、manifest 与自检）。**

### 新增

- **`lingshu/evidence.py`**
  - `classify_pair(source, evidence)`：按数据包 `source/evidence` 文本四级判定 `L1_实验实测`（ChEMBL pChEMBL/IC50/Ki/EC50/Kd、PubChem BioAssay、BindingDB 等）→ `L3_计算预测`（SwissTargetPrediction/STITCH/相似性推断等）→ `L2_数据库关联`（SymMap/TCMSP/HERB/ETCM/BATMAN 等）→ `L4_未标注来源`（先强后弱；数据库名与 predicted 同时出现时按更保守的 L3）
  - `annotate_targets(ct)`（不改原表，增 `evidence_level`、`evidence_level_cn` 列）、`summarize(ct)`（每级 `n_pairs/pct_pairs/n_genes/n_compounds/sources`）、`note_zh/note_en`（可直接写进 Methods 的中英文句子）、`citation_block(ctx, summary)`（分层溯源 Markdown）
- **`np run` 全链路落盘**：`tables/evidence_summary.csv`；`tables/compound_targets.csv` 增证据列；`tables/shared_targets.csv` 增 `n_measured`（L1 实测关系数）与 `evidence_levels`；`证据分级与分层溯源.md`（数据包/来源/文献/URL/检索时间/命令/参数 + 分级汇总表）；`run_manifest.json` 增 `evidence_summary` 与 `counts.evidence_by_level`
- **Methods 与报告**：`methods_zh.md` / `methods_en.md` 第 2 节自动追加证据分级说明；`report.html` 与 `网络药理学报告.docx` 新增「证据分级汇总」表
- **`lingshu/checklist.py`**：新增「证据分级与分层溯源」核对项（有 `evidence_summary.csv` / manifest 记录且 `证据分级与分层溯源.md` 存在 → ✅；否则 ⬜ 并提示重跑 v0.16+ `np run`）
- **文档 `docs/证据分级与分层溯源.md`**：四级定义、透明规则、输出位置、论文写法（L1 与 L2 分开报告）、局限（规则仅依据数据包声明文本）
- 测试 `tests/test_v16_evidence.py` 5 条（分类规则、标注与汇总、Methods 句子与溯源块、Methods 段落接入、manifest 记录）

---

## v0.15.0 — 2026-12-30

**主题：处方 MIE 核心药组 → 网络药理学自动联动（选组、匹配、自动建包、批量任务）。**

### 新增

- **`lingshu/rx/bridge.py`**
  - `build_rx_np_jobs(..., top_mie_core=5, top_new_formulas=0)`：任务优先级改为 **核心药对 → MIE 核心药组（`core_combinations.csv` 按 mean_mie 降序）→ 候选新方（`new_formulas.csv`，可选，标注"数据挖掘假设，需验证"）→ Louvain 核心药组（仅当 MIE 一个都没生成时回退）→ 高频药 TopN**；任务 `source` 写明组号、mean_mie、支持方剂数
  - 药名匹配：直接匹配优先，其次经 `lingshu/rx/normalize.py` 别名/炮制归正（炙甘草→甘草、云苓→茯苓）兜底，数据包中保留原药名
  - `select_rx_core_herbs(rx_run, rank=1)`：选第 N 组核心药组，返回 `herbs/name/source/evidence/path/kind`；无 MIE 时回退 Louvain，均无则报错并给出补做建议
  - `candidate_herbs_for_rx_np(...)`：收集联动候选药味（高频前 N、MIE 核心药组、候选新方、药对、Louvain 社团），用于控制自动建包范围
- **CLI `rx to-np`**：新增 `--top-mie-core`（默认 5）、`--top-new-formulas`（默认 0）；`--pack` 默认 `demo_huangqi_danshen`；默认只为候选药味自动建 SymMap 包（`--no-auto-pack` 关闭，`--ob --dl --workers` 可调），生成的批量任务用自动包路径运行
- **CLI `study --herbs-from-rx [auto|N]`**：做完处方分析后自动选取第 N 组 MIE 核心药组作为网络药理学药材（无 MIE 回退 Louvain 并记录），选中步骤写入 `study_summary.md`、`study_manifest.json`（`params.herbs_from_rx` / `params.rx_selected_core`）；随后的缺药仍自动走 SymMap 建包
- **文档 `docs/处方核心药组与网络药理学联动.md`**：选组规则、任务优先级表、判读与写作提醒、实测记录
- 测试 `tests/test_v15_rx_np_link.py` 4 条：MIE 优先与别名映射、Louvain 回退与 rank 越界、`select_rx_core_herbs` 排序与候选药收集、`study --herbs-from-rx` 传参（假 run_rx/run_np，不联网）

---

## v0.14.0 — 2026-12-30

**主题：免注册也能直接开跑（SymMap v2.0 自动建包）；方法学与溯源如实记录数据源；报告同步导出可编辑 Word。**

### 新增

- **`lingshu/sources/symmap.py`**：SymMap v2.0 公开接口客户端与自动建包
  - `search_herb`（中文名 → `SMHB` 药材 ID，按别名表归正）、`herb_ingredients`（成分表，含 `OB_score`、`PubChem_CID`、`TCMSP_id`）、`ingredient_targets`（基因靶点，去重）；磁盘 JSON 缓存 + 429/5xx 退避重试
  - `build_pack(herbs, out, ob=30, ...)`：写标准数据包（`herbs.csv`、`compounds.csv`、`compound_targets.csv`、`herb_compounds.csv`、`disease_targets.csv`、`pack.json`）；**仅保留 OB 为数值且 ≥ 阈值者**（OB 缺失默认不纳入；某药全部不过阈值时退而保留缺失者并标注）；`pack.json` 如实记录 `source/url/retrieved_at/license_note/citation/resolved/unresolved_herbs/filters.dl_available=false` 与「未执行 DL 筛选」规则
  - `missing_herbs` 与 `ensure_pack_for_herbs`：数据包药味齐全则直接使用；缺药且允许自动建包时构建到 `<out>/data_pack_symmap/`；`--no-auto-pack` 时抛出带操作建议的 `PackError`
- **CLI**：`lingshu data auto --herbs 黄芪,当归 --out ./my_pack`（`--ob --dl --include-ob-missing --max-ingredients --workers`）；`np run` / `np demo` / `study` 新增 `--auto-pack`（默认开启）与 `--no-auto-pack`，自动建包后继续分析并把数据包路径写入 `study_manifest.json`
- **诚实的方法学与溯源**：`pipeline.py` 在数据源无 DL（`filters.dl_available=false` 或 DL 列全空）时，`methods_zh.md` / `methods_en.md` 改写为「按 OB≥阈值筛选……该数据源不提供类药性 DL 字段，未施加 DL 筛选」，不再无条件声称做过 DL≥0.18；`run_manifest.json` 的 `data_sources` 增补数据包来源、URL、检索/构建时间与许可说明，方法学段落写入数据来源文献引用（SymMap: Xu HY et al. NAR 2019）
- **`docs/免注册数据源与自动建包.md`**：接口、用法、OB/DL 规则、数据来源与引用、实测规模、诚实的局限
- **`lingshu/checklist.py`**：新增「DL 筛选表述与数据源一致」核对项（数据源无 DL 且 Methods 已如实说明时标 ✅ 并提醒在讨论/局限中说明）

### 修复

- `lingshu/data check`（`np check`）对无 DL 数据源的误判：全空 DL 列不再被当成"DL 筛选通过 0 → 后续会中止"，改为按 OB-only 口径报告并提示「未做 DL 筛选」；`herb_compounds` 同时按中文名与拉丁名统计覆盖，SymMap 自动包不再误报"无成分药材"
- Methods/Manifest 与数据源实际筛选规则一致（见上）；`study_summary.md` 导航增补 Word 报告

### Word 报告导出（v0.14）

- `lingshu/report.py` 新增 `_write_docx_report`：`np run` 同步生成 **`网络药理学报告.docx`**，`rx run` 同步生成 **`处方分析报告.docx`**（标题、KPI 表、全部图与图注、核心结果表、方法学、数据来源/抓取时间、页脚），与 `report.html` 同源数据；未安装 python-docx 时静默跳过，不影响其他产物
- `python-docx>=1.0` 提升为核心依赖（`pip install -e .` 即带 Word 导出）；用户可在 Word/WPS 中直接修改、批注、检查、转 PDF

### README 与文档

- README 重做：顶部横幅 `docs/assets/banner.svg`、徽章行、重写简介与核心能力要点、工作流图 `docs/assets/workflow.svg`（三模块 → 数据源 → 可审计产物）
- `docs/数据源.md` 增补 SymMap 行与 TCMSP 段说明；`SKILL.md` 增加免注册自动建包与 Word 报告回答口径；`CITATION.cff` 摘要与版本更新

### 测试

- `tests/test_v14_symmap.py` 6 条（全部用假接口，不联网）：SymMap 建包 OB 筛选/去重/多药归属/`herb_compounds` 子包保留；OB 缺失纳入与未知药名；`ensure_pack_for_herbs` 自动重建、`--no-auto-pack` 报错与包齐全不重建；无 DL 时中英文 Methods 不声称做过 DL 筛选；数据体检对无 DL 包的 OB-only 口径；`html_simple` 同步导出可编辑 docx

---

## v0.13.0 — 2026-12-30

**主题：把"文献里的研究步骤与报告规范"变成可逐项核对的科研流程自检（`lingshu checklist`）。**

### 新增

- **`lingshu/checklist.py` + CLI `lingshu checklist`**：给定 `--study` 输出目录（自动发现 `rx/np/sensitivity/proximity/dock/wet/manuscript`）或显式各模块目录，按论文/指南步骤逐项检查，输出 `科研流程与报告自检.md`
  - 状态四类：✅ `ok` 有证据（附文件与数字）/ ⬜ `missing` 缺证据（附补做建议）/ ⚠️ `manual` 需人工确认 / — `na` 不适用；报告含"接下来要补或要确认的"清单
  - **处方数据与清洗**：规范化逐条留痕、待复核条数、剂量换算口径（不静默换算）、十八反/十九畏/马兜铃酸整方拦截审计、规范化报告、关联规则阈值、类方聚类、性味归经标准来源、MIE/核心药组/候选新方与"假说非临床推荐"声明；未启用 `--normalize-terms` 时明确标缺并给出命令
  - **网络药理学**：OB/DL/PPI/FDR 参数快照、数据源 URL+检索日期、KEGG 背景集+多重校正列、cytoHubba 12 项拓扑指标+method、CTP 节点/边表、Cytoscape 导出、SCM 0061—2021 合规自检表
  - **预测层**：敏感性分析（SCM 0061—2021 B3.4.2）、网络邻近度、对接（提醒"预测≠实验验证"）
  - **湿实验**：原始文件 SHA-256 只读留痕+审计日志、方法学验证报告、Grubbs 候选异常值是否逐条 `wet review`（未审核列出编号）
  - **论文素材与可复现**：论文素材包、study/run manifest（参数/命令/输出哈希/版本）、局限段与结论措辞（人工确认项）
  - 支持 `lingshu --json checklist ...` 输出结构化结果
- **`study` 自动新增"科研流程自检"步骤**：全流程结束后写出 `study/科研流程与报告自检.md`，明细写入 `study_summary.md`（步骤状态 + 导航）与 `study_manifest.json`
- **`normalization_summary.json`**：`rx normalize` / `rx run --normalize-terms` 额外落盘规范化计数 JSON，供自检与复现清单读取
- 测试 `tests/test_v13_checklist.py` 4 条（rx 规范化全链路通过、未规范化标缺、湿实验异常值审核前后状态切换、合成 np 目录字段检查）；与 v0.12 测试合计 13 条全部通过

### 文档

- README、SKILL.md 新增 v0.13 用法与回答口径（自检表只核对证据，不评价研究本身、不替代导师/审稿人）

---

## v0.12.0 — 2026-12-30

**主题：处方输入与术语标准化（可审计地清洗真实处方）+ 湿实验数据管理（只管理不生成、统计口径透明、异常值人工确认留痕）。**

### 新增 · 处方规范化

- **`lingshu/data/herb_aliases_cn.csv`**（358 条）：炮制名→基原正名（保留炮制标签）、处方异名/地区名、异体俗写；对照内置 190 味药性表，歧义（芍药/术/沙参/二地/二冬/花粉/姜）不自动选择
- **`lingshu/rx/normalize.py`**：四层归一（字符清洗+`raw_span` 原位置、别名并查集归并、炮制前缀/别名抽取、禁忌拦截）；支持契约输入（`prescription_id/name/herb_name/dose/unit/processing/role/source_book/source_edition/notes`）、旧长表、宽表
- **剂量解析**：`g/mg/kg/μg` 换算，`ml/L` 不折质量；`两/钱/分` 需显式 `--liang-grams`；非计量单位（枚/片/条/…）与区间剂量保留原文；无单位数字记 `assumed_g`；所有换算写 `dose_note`，绝不静默换算
- **整方拦截 `ROUTE_BLOCKED_CONTRAINDICATION`**：十八反（乌头类反半夏/瓜蒌/贝母/白蔹/白及；甘草反海藻/京大戟/芫花/甘遂；藜芦反诸参/细辛/赤白芍）、十九畏（9 组）、马兜铃酸风险药材（关木通/广防己/青木香等 13 种）；命中即整方阻断并写 `contraindication_audit.csv`；细辛/朱砂/雄黄/附子/半夏只警告（`safety_warnings.csv`）
- **CLI**：新增 `lingshu rx normalize`（`--liang-grams --herb-aliases --overrides --fail-on-block`）；`rx run` 与 `study` 新增 `--normalize-terms --liang-grams --herb-aliases --overrides`；`summary.json` 增 `n_blocked_formulas/n_needs_review/term_match_rate`，`methods.md` 自动写规范化方法段
- **文档 `docs/处方规范化.md`**：输入契约、四层规则、剂量表、十八反十九畏/马兜铃酸来源、输出文件、局限与"不替代执业药师审方"
- 测试 `tests/test_v12_features.py` 5 条全过；合成契约数据 5 方实测：放行 2、阻断 3（甘草+海藻、附子+半夏、关木通），匹配率 90%

### 新增 · 湿实验数据管理

- **`lingshu/wet.py`** + CLI `lingshu wet validate|review|import|log`：
  - 项目目录 `raw/`（SHA-256 命名只读副本，同哈希幂等）、`derived/`、`figures/`、`audit_log.jsonl`（追加式事件：`register_raw`/`validate`/`outlier_review`）
  - **标准曲线**：OLS，`R²`、残差标准差 `s(y/x)=sqrt(SS_res/(n−2))`、`LOD=3.3σ/S`、`LOQ=10σ/S`、残差游程数、残差明细表、标准曲线+残差图；水平 <5、R²<0.99 复核提示
  - **精密度**：按浓度 n/均值/SD/RSD%；重复性 = 日内自由度加权 pooled SD / 总均值；中间精密度 = 各日日均值 SD / 总均值；>2% 提示
  - **加样回收率**：可扣样品本底；按水平汇总；均值超出 80–120% 提示
  - **Grubbs 双侧检验**（n 3–30，α 可调）：只写入 `derived/outliers.csv` 作候选提示，**不自动剔除**（统计表按全部数据计算）；`wet review --outlier --decision keep|exclude --reason` 理由必填，追加 `outlier_reviews.jsonl` 与审计日志；再次 validate 报告保留人工审核记录
  - **报告 `derived/validation_report.md`**：方法、表、复核提示、人工审核、边界声明（参考阈值非法规判定；不生成/补造实验数据）
- **文档 `docs/方法学验证.md`**（ICH Q2(R2) 公式、列名、口径、局限）；测试 `tests/test_v12_wet.py` 4 条全过（合成数据，仅测试用）

---

## v0.11.0 — 2026-12-30

**主题：处方数据挖掘补齐"改进互信息（MIE）→ 核心药组 → 候选新方"链条。**

### 新增

- **改进互信息 `lingshu/rx/mie.py`**
  - 二元变量信息熵 `H(X)`、联合熵 `H(X,Y)`、互信息 `I = H(X)+H(Y)−H(X,Y)`、归一化 `NMI = I / min(H(X),H(Y))`
  - 惩罚度 δ（默认 2）：共现 < δ 时联合熵按 2 倍惩罚 `I_pen = max(0, H(X)+H(Y)−2·H(X,Y))`；`MIE = I_pen / min(H(X),H(Y)) ∈ [0,1]`
  - 输出 `tables/herb_mie.csv`（全部药对的 cooccur/support/h_a/h_b/h_joint/mi/nmi/mie/meets_penalty）
- **核心药组 `core_combinations`**：按"相关度"（每味药保留最强 `相关度−1` 个伙伴）与惩罚度剪枝 MIE 图，枚举 3–5 味两两相连的团，按平均 MIE 排序、要求支持方剂数 ≥ 惩罚度；输出 `tables/core_combinations.csv`（group_id/n_herbs/herbs/support_formulas/support_freq/mean_mie/min_mie/sum_mie）
- **候选新方 `candidate_new_formulas`**：核心药组两两配对（互不重叠、合并方内所有药对 MIE>0、不与任何原方完全相同、按药集去重、每个核心药组最多用一次），输出 `tables/new_formulas.csv`（含最相似原方与 Jaccard）；**报告中明确标注为数据挖掘假设、须经临床/药理/实验验证，不能直接作为临床处方**
- **MIE 药对关联网络图** `figures/09_mie_network.png|pdf|svg`（边宽=MIE，节点大小=度）
- **参数与 CLI**：`rx run` / `rx demo` 新增 `--corr-degree`（默认 6）、`--penalty-degree`（默认 2）、`--no-mie`；`methods_zh.md`、HTML 报告、Excel、`counts`（n_mie_pairs/n_core_groups/n_new_formulas）同步写入
- **方法学诚实边界**：本实现为对称 `min`-熵归一化，闭源中医传承辅助平台的具体算法未公开，**不承诺数值逐条一致**；核心药组是"复杂系统熵聚类核心组合"的可解释近似；文档 `docs/改进互信息与核心药组.md` 写清公式、判读、实测与局限
- **实测（内置 30 首安神方）**：MIE 336 对；核心药组 30 个（首位 桃仁、红花、赤芍 支持 2 首 平均 MIE 1.00）；严格约束候选新方 1 首（半夏、大枣、枳实、生姜、竹茹、陈皮，最相似原方温胆汤 Jaccard 0.75）；`figures/09_mie_network` 正常输出
- 新增 `tests/test_v11_features.py` 3 条（熵/互信息数值、核心药组与候选新方约束、rx 流程含 `--no-mie` 与 CLI JSON）

### 修复

- `report.write_tables` 列宽统计在新版 pandas 下 `astype(str)` 保留 NaN 导致 `map(len)` 报 `TypeError`（CI Python 3.12 暴露），改为先 `fillna("")` 再取长度

---

## v0.10.0 — 2026-12-30

**主题：一键全流程、网络邻近度、药性组合（PCCMM），以及两个数据正确性修复。**

### 新增

- **一键全流程 `lingshu study`**（`lingshu/study.py`）
  - 一条命令依次执行：处方分析（给了 `--rx-input`）→ 网络药理学 → 参数敏感性（`--skip-sensitivity` 可关）→ 网络邻近度（`--proximity`）→ 分子对接准备（`--dock`，加 `--run-vina` 时真实执行并解析）→ 论文素材包（`--no-manuscript` 可关）
  - 输出 `study_summary.md`（步骤状态表、核心数字、交付文件导航、下一步建议）与 `study_manifest.json`（全部参数、步骤、输出）
  - 新增 `--disease-targets`（透传 `np run` 的疾病靶点数）等参数；单步失败写入汇总但不中断其余步骤（网络药理学失败除外）
  - 实测（/tmp 联网跑 demo 包 + 30 首安神方 + dock）：处方 30 首/规则 207 条 → 网络药理学 11 成分/50 共同靶点/50 节点 414 边/GO 500 条/KEGG 107 条 → 敏感性 7 档 → 对接 25 对（TP53-6GGC、AKT1-1UNQ、NFKB1-8TQD、STAT3-6NJS、HIF1A-6GMR）→ 论文素材 15 图 15 表，全程约 1 分 20 秒
- **网络邻近度 `lingshu np proximity`**（`lingshu/np/proximity.py`）
  - 依据 Guney et al., *Nat Commun* 2016：STRING PPI（无向无权）上计算平均最近距离 `d(A,B)`、集合内间距 `d(A,A)/d(B,B)`、分离度 `s = d(A,B) − [d(A,A)+d(B,B)]/2`，随机置换默认 1000 次（种子 42）给出 z 分数与经验 p 值（显著邻近 z≤−1.645 且 p≤0.05；显著分离 z≥1.645 且 p≤0.05）
  - 同时给重合靶点超几何检验（默认背景 20000 基因，可 `--universe-size`）与富集倍数
  - **方法学保护**：当疾病靶点占诱导网络节点 > 50% 时，置换零分布会被疾病集合主导（z 虚高成假性分离），自动标记 `design_limited=true`，结论写为“方法学受限”，不输出显著邻近/分离，并在报告顶部给出重要提示；用户可用 `--ppi-edges` 传完整 PPI 边表，或缩小疾病靶点集合后重跑
  - 输入支持 `--run <np输出>` 或 `--herb-targets` + `--disease-genes`；产出 `proximity.csv`、`proximity_null.csv`、`proximity_ppi_edges.csv`、`network_proximity.md`、`proximity_manifest.json`、`figures/proximity_null_d_ab.*`、`figures/proximity_null_separation.*`（png/pdf/svg）
  - 实测（demo 输出）：A=173、B=1200、重合 50、网络 1331 节点/39076 边；超几何富集 4.82 倍；由于疾病靶点占 90.2% 正确触发“方法学受限”而非误报“显著分离”
- **处方药性组合（PCCMM）统计**（`rx/core.py::attribute_combos` + `plots.rx_combo_bar`）
  - 拆分药性/药味（`split_property_tokens`），统计 `性-味` 与 `性-味-归经` 两类组合的**方剂层面覆盖率**，输出 `tables/herb_attr_combos.csv` 与 `figures/08_attr_combos.png|pdf|svg`，并写入报告、方法学段落与 Excel
  - 实测 30 首安神方共 70 个组合：辛-温 26/30（86.7%）、甘-平 25/30（83.3%）、甘-温 23/30（76.7%）；甘-平-心 25/30、甘-平-脾 23/30
- **文档**：新增 `docs/一键工作流与网络邻近度.md`（用法、公式、实测数字、方法学限制）；更新 `README.md`、`SKILL.md`、`docs/处方分析.md`

### 修复（数据正确性与健壮性）

- **STRING PPI 抓取漏掉跨批互作边**：`string.network` 原先按 90 个基因一批分别 GET `/tsv/network`，批与批之间的边全部丢失（真实复方共同靶点 >90 时 PPI 不完整）。现优先**单次 POST** 提交全部基因（≤2000 个标识符；实测 1331 个基因一次返回 39076 条边），仅超限或 POST 失败时回退分批 GET
- **STRING 置信度归一错 1000 倍**：`/tsv/network` 的 `score` 本身为 0–1（如 0.746），旧代码 `score_norm = score / 1000` 得到 0.000746；现 0–1 直接使用、仅 >1 时除以 1000；`np/core.py::build_ppi` 缺失 `score_norm` 时同样按此规则处理
- **STRING 版本解析**：`string.version()` 改为返回版本号（`12.5`）而不是 `stable_address` URL
- **全孤立节点网络图除零**：`plots.network` 在 `dmax=0`（无任何边）时 `ZeroDivisionError`，现兜底为 1，可正常输出孤立节点网络图（使用 `--disease-genes` 小列表时曾触发）
- 新增 `tests/test_v10_features.py` 5 条（STRING 单次 POST 与 score_norm、合成网络邻近度+CLI、设计受限标记、PCCMM 属性组合与 rx 流程、study 一键全流程离线打桩）；全套测试 76 条全绿

---

## v0.9.0 — 2026-12-30

**主题：夯实数据基础——数据体检、多药归属、基因名标准化、KEGG 通路编号。**

### 新增

- **数据包体检 `lingshu np check --pack <包> [--herbs 黄芪,丹参] [--ob 30 --dl 0.18] [--json]`**（亦可用 `lingshu data check`）
  - 只读离线检查：成分数 / OB、DL 缺失 / PubChem CID、SMILES 覆盖 / 阈值通过率；靶点基因是否大写规范、是否混入 UniProt 编号、空值占位符、重复对、孤儿成分 ID、无靶点成分；每味药成分覆盖与无成分药材
  - 输出 错误（阻断，退出码 1）/ 提示（警告）；对应《网络药理学评价方法指南》关于数据来源与靶点规范的基本要求
- **KEGG 通路自动补 hsa 编号**：Enrichr 的 KEGG_2021_Human 只给通路名，现用 KEGG 官方 REST `list/pathway/hsa`（带缓存）补全 `id` 列；实测 demo 189 条 KEGG 结果 182 条补上 hsa 编号（离线无缓存时静默跳过，不影响富集）

### 修复（基础数据模型）

- **多药共有成分归属丢失**：`data import` 原先按 compound_id 去重，同一 MOL ID 属于多味药时只保留第一味药 → 新增 `herb_compounds.csv`（药-成分多对多），`compounds.csv` 的 `herb_cn` 合并为 `药A;药B`，`subset_herbs` 优先按归属表筛选；单味药筛选现在能拿到共有成分，并已验证磁盘重新加载后仍正确
- **导入时基因符号未标准化**：统一去空白、转大写、剔除 NA/None/- 等占位符与不合格式记录（人类基因符号为大写标准）
- 新增 `tests/test_v09_features.py` 4 条；全套测试 71 条全绿

---

## v0.8.0 — 2026-12-30

**主题：一键生成中文论文素材包（Word / Markdown / BibTeX）。**

### 新增

- **`lingshu manuscript`**：把网络药理学（`--np`）、处方分析（`--rx`）、对接结果（`--dock`）任意组合的结果，汇总成可直接改写的中文论文草稿
  - 输出 `论文素材包.md` 与 `论文素材包.docx`（已安装 python-docx 时；宋体/黑体中文排版、三线表样式）、`references.bib`（17 条方法学经典引用 BibTeX，可直接导入 Zotero/EndNote）、`tables/` 与 `figures/` 副本（按论文图号重命名 png+pdf）、`manifest.json`
  - 内容：资料与方法（自动读取 run_manifest 的 OB/DL、PPI 阈值、富集 FDR、hub 方法、数据源检索日期等真实参数）、结果（真实数字 + 主要活性成分表、枢纽基因表、MCODE 模块、GO/KEGG 前 10 表、高频药、关联规则、类方簇、对接结合能表）、讨论写作提示、图表清单、GB/T 7714 格式参考文献
  - 所有数字取自实际 output，不编造；缺少的模块自动跳过并在图表清单如实列出
  - 实测：用 /tmp 的 np 输出 + 30 首安神方 rx 输出 + 2×2 真实对接结果生成：16 张图、16 个附表、8 个 Word 表格、88 段落，内容与 manifest 数值一一对应
- 新增 `tests/test_v08_features.py` 3 条；全套测试 67 条全绿

---

## v0.7.0 — 2026-12-30

**主题：处方挖掘直通网络药理学、对接可调度可续跑、相似度全景图。**

### 新增

- **处方分析 → 网络药理学联动 `lingshu rx to-np`**
  - 读取 `rx run` 输出目录（高频药、共现边、Louvain 社团），按数据包中实际有成分-靶点数据的药材交集，自动生成 `jobs.csv`：核心药对（共现次数 TopN）、核心药组（社团内可匹配 ≥2 味）、高频药 TopN；未覆盖的处方药会明确提示
  - 默认直接批量执行 `np batch` 输出到 `<out>/batch`（每任务独立目录：报告、表格、8+ 张图、合规自检、manifest）；`--spec-only` 只生成任务表，`--json` 输出机器可读摘要
  - 新模块 `lingshu/rx/bridge.py`（`build_rx_np_jobs`）；已用合成 4 味药包实测 7 条任务生成并端到端跑通一组完整网络药理学（GO/KEGG、合规自检、报告齐全）
- **对接调度增强 `lingshu np dock`**
  - 新增 `--exhaustiveness`（默认 16）、`--n-poses`（默认 9）写入每个 config（`exhaustiveness = …` / `num_modes = …`）
  - 新增 `--jobs N`：Python Vina 回退路径多线程并行；`--resume`：续跑跳过已有 `*_out.pdbqt`（实测 2 对先跑 1 对再续跑，日志显示"续跑：跳过已完成的 2 对"）
  - 实测 /tmp 2×2 对接 `--exhaustiveness 8 --jobs 2 --resume`，配置文件确认为 8
- **方剂 Jaccard 相似度热图** `figures/07_formula_similarity.png|pdf|svg`：按类方簇排序，簇号标在坐标轴，报告图注同步
- 新增 `tests/test_v07_features.py` 4 条；测试共 64 条全绿；修正 v0.3 对接配置测试适配新占位符

---

## v0.6.0 — 2026-12-30

**主题：界面能直接用、方剂能找"类方"、对接能看全景。**

### 新增

- **方剂相似度与类方聚类（Jaccard）**
  - `lingshu/rx/core.py` 新增 `formula_similarity`：方剂两两 Jaccard 相似度 + average linkage 层次聚类（距离阈值 0.6，即相似度 ≥ 0.4 归为一类），并记录每首方的最相似方与相似度
  - 输出 `tables/formula_clusters.csv`、`tables/similar_formulas.csv`（相似度排序药方对）、`figures/06_formula_clusters`（方剂聚类树，png/pdf/svg）
  - 内置 30 首安神方实测：温胆汤↔黄连温胆汤 0.889、八珍汤↔十全大补汤 0.800、逍遥散↔加味逍遥散 0.800，聚成 24 个类方簇；方法学段落与报告同步
- **对接亲和力热图**：`dock-analyze` 新增 `analysis/affinity_heatmap.png|pdf|svg`（行=基因、列=成分、数值=最优结合能，越负越强；无结果格显示 —），报告同步说明
- **网页界面 `lingshu ui` 升级（3 个页签）**
  - 网络药理学：高级参数新增富集库勾选（GO_BP/GO_CC/GO_MF/KEGG/Reactome）
  - 处方分析：文件上传改为按原始字节 base64 上传（xlsx 与 GBK 编码 CSV 不再乱码）；新增"合并炮制名"勾选；结果卡显示性味匹配药数与类方簇数
  - 新增"③ 对接结果解析"页签：填对接目录路径 → 解析并生成内嵌亲和力表、热图与 2D 相互作用图的报告页
- 新增 `tests/test_v06_features.py` 4 条（方剂相似度、Jaccard 数值、亲和力热图、UI 新入口）；共 59 条全绿

### 修复

- 处方报告中"性味归经匹配药数"一直显示 0（`attribute_stats` 聚合后丢掉了 herbs 列）→ 改为 `attrs["matched_herbs"]` 传递，内置 demo 现显示匹配 60 味
- 对接热图缺失值着色改用 `with_extremes`，消除 matplotlib 弃用警告

---

## v0.5.0 — 2026-12-30

**主题：真实处方导出的脏数据也要能跑通（为实践做准备）。**

### 新增

- **`lingshu rx check --input <文件>` 处方数据体检**：先看解析是否干净——方剂数/药味数/平均药味数、是否带剂量、性味归经匹配数、可疑药名（单字/含数字字母/过长）、属性表未收录药名、高频前 10，避免"直接跑出垃圾结果"
- **真实处方格式兼容（`lingshu/rx/core.py` 重写读取层）**
  - 宽表：列头为药名、单元格为剂量（`30`、`20g`、`3枚`）或留空；首列可为方名（方名/处方/方剂/序号…）
  - 长表：药名与剂量写在同一格（`黄芪30g`、`黄芪 30 g`、`黄芪(30g)`、`炙甘草（先煎）6g`、`大枣3枚`）；也支持独立 `dose/剂量/用量/克数` 列
  - CSV 编码自动回退 UTF-8 / GBK / GB18030
  - 自动去除方名后括号里的煎服注释（先煎/后下/包煎）与星号
  - `--normalize-processing`：按 60+ 条映射把炮制名归一到原药材（炙甘草→甘草、炒白术/麸炒白术→白术、煅牡蛎→牡蛎、姜半夏/法半夏/清半夏→半夏、酒当归→当归、醋柴胡→柴胡 等；生地黄/熟地黄等不同药材不合并）
- **剂量统计**：表中有剂量时输出 `tables/herb_dose.csv`（每味药的 n/均值/中位数/最小/最大），方法学段落与 HTML 报告同步
- 新增测试 `tests/test_v05_features.py` 5 条（药名单元格各种写法、GBK 宽表带剂量、长表炮制名归一、剂量统计与体检、无剂量兼容）；共 55 条全绿

### 说明

- 未在真实论文处方上跑过之前，先 `rx check` 看体检结果；有可疑药名先改原表或加 `--herb-properties` 补属性

---

## v0.4.0 — 2026-12-30

**主题：把"对接跑完"和"处方写完"的最后一公里补齐，并让数据来路更宽。**

### 新增

- **分子对接结果解析 `lingshu np dock-analyze --dir <对接目录>`**（模块 `lingshu/np/dock_results.py`）
  - 解析 Vina 输出 `*_out.pdbqt`（MODEL 块 + `REMARK VINA RESULT`）与命令行 `*_log.txt`，汇总每对「基因 × 成分」的最优亲和力、构象数与各构象分数 → `analysis/docking_results.csv`
  - 基于最优构象做**配体–残基接触分析**（只取受体标准氨基酸 ATOM 重原子，自动排除水、缓冲液与共晶配体）：氢键（N/O–N/O ≤ 3.5 Å）、离子/静电（OA/NA/SA–ASP/GLU/LYS/ARG/HIS ≤ 4.0 Å）、卤键（F/Cl/Br/I–N/O ≤ 3.5 Å）、疏水（C/S–C/S ≤ 4.0 Å）、范德华（≤ 4.0 Å）；每个残基按优先级只保留一条主接触
  - 每个「基因 × 成分」输出**二维相互作用示意图**（配体经主成分投影到平面，残基置于圆周，按相互作用类型着色/虚线，标注距离；png/pdf/svg）
  - 生成 `analysis/docking_report.md`：亲和力汇总表、判定规则与阈值、注意事项
- **处方分析：性味归经 + 药对 PMI**
  - 内置 `lingshu/data/herb_properties_cn.csv`：190 味常用中药的性味、归经、功效分类（覆盖内置 30 首安神方全部 60 味药）；可用 `--herb-properties` 换用自己的表
  - 统计表 `tables/herb_attributes.csv`（按使用频次加权）与三面板图 `figures/05_herb_attributes`（性味/归经/功效分类）
  - 药对点互信息 `herb_pmi`（PMI 与归一化 NPMI）→ `tables/herb_pmi.csv`，PMI>0 提示协同用药倾向；报告与方法段落同步
- **富集库扩展**：`np run/demo --libraries GO_BP,GO_CC,GO_MF,KEGG,Reactome`，新增 Reactome 气泡图 `figures/09_reactome_enrichment` 与 `tables/reactome.csv`；HTML 报告自动展示额外库的图与表
- **数据导入预设**：`lingshu data import --preset batman|herb|etcm|symmap|tcmsp`，兼容 BATMAN-TCM、HERB、ETCM、SymMap 导出列名；没有独立成分 ID 的表（如 HERB）自动用成分名作 ID
- 新增文档 `docs/对接结果解析与属性统计.md`

### 修复

- `np dock` 生成的 `run_dock.sh`：obabel 选项顺序修正为 `obabel 输入 -O 输出 -xr -p 7.4`（原写法在 obabel 3.x 报错）；配置里 `out` 统一为 `configs/<GENE>__<CID>_out.pdbqt`，与 `docking_setup.csv` 一致
- `np dock --run-vina`：本机只有 vina Python 包（无 `vina` 命令行）时自动回退到 `vina` Python API 逐对对接并写出构象（已在 vm 实测 TP53 × 槲皮素 -5.497、木犀草素 -5.727 kcal/mol）
- `np dock` 文档里 `configs/*_log.pdbqt` 与输出路径说明同步

### 测试

- 新增 `tests/test_v04_features.py` 5 条（对接脚本规则、PDB/pdbqt/日志解析与接触分类、端到端分析出表出图、PMI 数值、性味归经统计）；测试总数 50 条全绿

---

## v0.3.0 — 2026-12-29

**主题：对标国际标准，把"审稿人会问的"都做成工具能力。**

### 新增

- **参数敏感性分析 `lingshu np sensitivity`**：围绕基线（OB/DL/STRING 置信度）做 6 档扰动，输出每档的成分数、共同靶点、PPI 规模、显著 KEGG 数，以及枢纽基因 TopN、Top5 通路与基线的 Jaccard 重合度；产出 `sensitivity.csv`、`figures/09_sensitivity.png`、`sensitivity.md`、`report.html`。对应《网络药理学评价方法指南》（SCM 0061—2021）B3.4.2 对敏感性分析的要求
- **分子对接输入准备 `lingshu np dock`**：枢纽基因 → UniProt（人源 reviewed）→ 从 UniProt-PDB 交叉引用挑分辨率好且带小分子配体的结构 → 下载 PDB → 自动识别原配体、取最大单分子拷贝、算 Vina 搜索盒（6 Å 边距、最小 18 Å）→ PubChem 3D SDF 配体 → 生成每对 `vina config` 与 `run_dock.sh`（本机有 vina/obabel 可加 `--run-vina` 直接跑）
  - 不需要 RCSB Search/Data API（该接口在部分网络环境下 503），只用 UniProt + files.rcsb.org
  - 排除水、缓冲液、修饰残基（TPO/SEP/MSE…）等伪配体
- **合规自检 `合规自检.md`**：每次 `np run/demo` 自动生成，对照 SCM 0061—2021 逐项核对本次运行留下的证据（数据来源与检索日期、参数与阈值、背景集、12 项拓扑指标、Cytoscape 文件、输出哈希、运行命令、敏感性分析、对接、实验验证）；并以 `合规自检.md` 收录进 `run_manifest.json` 的哈希清单
- **处方分析复杂网络增强**：共现网络新增 **Louvain 社团发现**（核心药群，模块度 Q 写入 manifest，<3 味药的碎片并入"未成团"）与 **k-core 分解**；新增 `tables/communities.csv`、`tables/k_core.csv`，报告和方法段落同步
- 新增文档 `docs/敏感性分析与对接.md`；`docs/处方分析.md` 增社团/k-core 说明；方法学、SKILL、AGENTS、README 同步
- 新增测试 6 条（Jaccard、合规自检、PDB 解析/盒子、配体筛选、社团与 k-core、对接辅助函数）；测试总数 45 条

### 修复

- `lingshu np dock` 首版依赖 RCSB Search API（503 不可用）→ 改用 UniProt 交叉引用取结构列表、files.rcsb.org 下载坐标
- PDB 配体识别排除修饰残基，且同代码多拷贝时只取最大单分子，避免搜索盒被撑到 40+ Å
- `cli._herbs` 与 UI 一致支持中文顿号 `、` 分隔药材

---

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