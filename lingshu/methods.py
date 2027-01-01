"""投稿级方法学与报告规范章节生成器（v0.59.0）——面向中医药主流研究类型。

与 `lingshu ethnic methods`（民族医药专用）互补：本模块覆盖 **网络药理学 / 处方数据挖掘 / 中医临床 /
药用植物与资源 / 分子对接 / 湿实验验证** 六类研究，输出可直接进投稿稿的「中英文双语方法学」+
「报告规范对照」+「数据与代码可用性」+「AI 使用声明」，以及一份未填项清单。

硬规则（不编造、不放水）：
1. 面板字段一律来自用户输入，未填渲染为 `【待填：…】` 并列入「待补清单」，**绝不代填任何数据库版本、
   阈值、检索词、批号、PDB ID**；
2. 声明与证据不一致时**阻断**（返回码 2）：
   - `--claim-dock`（声称做了分子对接验证）但没有给出受体 PDB ID / 分辨率和重对接 RMSD；
   - `--involves-human`（涉及人类受试者或人源样本）但没有伦理批号；
   - `--claim-wet`（声称做了湿实验验证）但没有给出方法学验证（线性/LOD/LOQ/回收率）；
3. 报告规范按研究类型给出名称（PRISMA 2020 / STROBE / CONSORT 2010 / STARD / ARRIVE 2.0 / TRIPOD+AI），
   只写清单名，不虚构条目。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PLACEHOLDER = "【待填：{}】"


@dataclass(frozen=True)
class FieldSpec:
    key: str
    cn: str          # 中文字段名（也是待填占位符文字）
    en: str          # English label
    hint: str = ""   # 填写示例/提示
    group: str = ""  # 分组（UI 用）
    optional: bool = False  # 未填只记「可选待填」，不当作必填缺口


@dataclass(frozen=True)
class Section:
    key: str
    cn_title: str
    en_title: str
    cn: str   # 可用 {字段key} 的模板
    en: str


@dataclass
class Domain:
    key: str
    cn: str
    en: str
    reporting_cn: str
    reporting_en: str
    fields: Tuple[FieldSpec, ...]
    sections: Tuple[Section, ...]


def F(key, cn, en, hint="", group="", optional=False):
    return FieldSpec(key, cn, en, hint, group, optional)


DOMAINS: Dict[str, Domain] = {}


def _reg(d: Domain) -> None:
    DOMAINS[d.key] = d


# ----------------------------------------------------------------------------------
# 网络药理学
# ----------------------------------------------------------------------------------
_reg(Domain(
    key="np", cn="网络药理学", en="Network pharmacology",
    reporting_cn="可复核性原则（数据库与版本、阈值、背景集、校正方式逐项报告）；若含系统检索流程，同时遵循 PRISMA 2020",
    reporting_en="Reproducibility-first reporting (databases and versions, thresholds, background set, correction); PRISMA 2020 if a systematic search was performed",
    fields=(
        F("species", "研究物种（如人源 Homo sapiens）", "Species (e.g. Homo sapiens)", "人源", "数据来源"),
        F("databases", "数据库与版本（如 TCMSP 2.3、ETCM 2.0、SwissTargetPrediction、ChEMBL 34）", "Databases and versions",
          "必须写版本号与访问日期", "数据来源"),
        F("access_date", "检索/下载日期（YYYY-MM-DD）", "Access date (YYYY-MM-DD)", "", "数据来源"),
        F("screening", "成分筛选阈值与理由（如 OB ≥ 30%、DL ≥ 0.18；未施加须写明“未施加”）", "Compound screening thresholds and rationale",
          "", "成分与靶点"),
        F("target_standard", "靶点标准化与去重（UniProt/HGNC 映射、人源限定、去重规则）", "Target standardisation and de-duplication",
          "", "成分与靶点"),
        F("disease_targets", "疾病靶点来源、检索词与过滤条件", "Disease target sources, search terms and filters",
          "", "成分与靶点"),
        F("intersection", "交集/共有靶点获取方式", "Intersection method", "", "分析"),
        F("ppi", "PPI 数据库与置信度阈值（如 STRING 12.0，combined score ≥ 0.4）", "PPI database and confidence threshold", "", "分析"),
        F("enrich", "富集分析与背景集（GO/KEGG、背景基因数、最小基因数）", "Enrichment analysis and background set", "", "分析"),
        F("stats", "统计方法与校正（超几何/Fisher 精确检验、BH-FDR、显著性阈值）", "Statistical methods and correction", "", "分析"),
        F("software", "软件与版本（如 R 4.3.1、clusterProfiler 4.10、Cytoscape 3.10.2）", "Software and versions", "", "分析"),
        F("topology", "网络拓扑与枢纽定义（度、介数、阈值）", "Topology metrics and hub definition", "", "分析"),
        F("docking_general", "分子对接验证的总体参数（受体 PDB ID、分辨率、链、对接软件与版本、重对接 RMSD）", "Docking validation parameters",
          "只有做了对接才填；做了没填视为与声明不一致", "验证", True),
        F("docking_extra", "对接细节补充（盒子尺寸/坐标、配体来源、打分阈值）", "Docking details", "", "验证", True),
    ),
    sections=(
        Section("s1", "数据来源与检索时间", "Data sources and access date",
                "本研究于 {access_date} 访问 {databases}，物种限定为 {species}。",
                "Databases {databases} were accessed on {access_date} for {species}."),
        Section("s2", "成分筛选与靶点标准化", "Compound screening and target standardisation",
                "成分筛选标准：{screening}。靶点标准化与去重：{target_standard}。",
                "Compound screening: {screening}. Target standardisation and de-duplication: {target_standard}."),
        Section("s3", "疾病靶点与交集", "Disease targets and intersection",
                "疾病靶点来自 {disease_targets}；药材靶点与疾病靶点的交集按 {intersection} 获取。",
                "Disease targets were obtained from {disease_targets}; herb-disease target intersection used {intersection}."),
        Section("s4", "PPI 网络与枢纽筛选", "PPI network and hub selection",
                "PPI 网络基于 {ppi} 构建；拓扑筛选与枢纽定义：{topology}。",
                "The PPI network was built from {ppi}; topology filtering and hub definition: {topology}."),
        Section("s5", "功能富集分析与统计", "Functional enrichment and statistics",
                "富集分析采用 {enrich}，统计方法与多重校正为 {stats}；分析软件：{software}。",
                "Enrichment used {enrich}; statistics and multiple-testing correction: {stats}; software: {software}."),
        Section("s6", "分子对接验证", "Molecular docking validation",
                "对接验证参数：{docking_general}；补充：{docking_extra}。",
                "Docking validation: {docking_general}; details: {docking_extra}."),
    ),
))

# ----------------------------------------------------------------------------------
# 处方数据挖掘
# ----------------------------------------------------------------------------------
_reg(Domain(
    key="rx", cn="处方数据挖掘", en="Prescription data mining",
    reporting_cn="STROBE（观察性研究）类报告要点 + 数据挖掘可复算口径",
    reporting_en="STROBE-type items for observational designs plus reproducible data-mining reporting",
    fields=(
        F("data_source", "处方来源（医院/典籍/数据库）、地区与时间范围", "Prescription sources, region and period", "", "数据"),
        F("inclusion", "纳入与排除标准", "Inclusion and exclusion criteria", "", "数据"),
        F("n_formula", "处方数量（及涉及患者数/医师数）", "Number of prescriptions (and patients/practitioners)", "", "数据"),
        F("normalization", "术语与炮制名规范化（词表版本与规则）", "Terminology normalisation (vocabulary version and rules)", "", "数据"),
        F("doses", "剂量换算规则与单位", "Dose conversion rules and units", "", "数据"),
        F("thresholds", "关联规则阈值（支持度/置信度/提升度）", "Association-rule thresholds (support/confidence/lift)", "", "分析"),
        F("cluster", "聚类/社团发现方法（如 Jaccard、Louvain、k-core、MIE）", "Clustering / community detection methods", "", "分析"),
        F("stats", "统计方法与显著性口径（Fisher 检验、多重校正等）", "Statistical methods and significance criteria", "", "分析"),
        F("software", "分析软件与版本（R 版本、灵素版本）", "Software and versions", "", "分析"),
        F("tcm_theory", "中医理论解释边界（是否以君臣佐使/性味归经解释）", "TCM-theory interpretation boundaries", "", "解释"),
    ),
    sections=(
        Section("s1", "数据来源与纳排", "Data sources and selection",
                "处方来源于 {data_source}；纳入与排除标准：{inclusion}；共纳入处方 {n_formula} 首。",
                "Prescriptions were collected from {data_source}; eligibility criteria: {inclusion}; {n_formula} prescriptions were included."),
        Section("s2", "数据清洗与规范化", "Data cleaning and normalisation",
                "术语规范化按 {normalization}；剂量换算：{doses}。",
                "Terminology was normalised using {normalization}; dose conversion: {doses}."),
        Section("s3", "关联规则与聚类", "Association rules and clustering",
                "关联规则阈值：{thresholds}；聚类/社团方法：{cluster}；统计口径：{stats}；软件：{software}。",
                "Association-rule thresholds: {thresholds}; clustering/community detection: {cluster}; statistics: {stats}; software: {software}."),
        Section("s4", "结果解释的边界", "Boundaries of interpretation",
                "结果解释遵循：{tcm_theory}；候选新方仅作为假说提出，不表述为已验证处方。",
                "Interpretation followed {tcm_theory}; candidate formulae are reported as hypotheses only, not as validated prescriptions."),
    ),
))

# ----------------------------------------------------------------------------------
# 中医临床
# ----------------------------------------------------------------------------------
_reg(Domain(
    key="clinic", cn="中医临床研究", en="TCM clinical study",
    reporting_cn="按设计选用：随机对照试验 → CONSORT 2010（中药复方干预加用 CONSORT–CHM Formulas 2017，Ann Intern Med 2017;167:112-121；针刺加用 STRICTA 2010）；观察性研究 → STROBE；诊断准确性 → STARD 2015",
    reporting_en="By design: CONSORT 2010 for randomised trials (plus CONSORT-CHM Formulas 2017, Ann Intern Med 2017;167:112-121, for Chinese herbal medicine formulae; STRICTA 2010 for acupuncture); STROBE for observational studies; STARD 2015 for diagnostic accuracy",
    fields=(
        F("design", "研究设计（回顾性/前瞻性队列、RCT、横断面、病例系列）", "Study design", "", "设计"),
        F("setting", "研究场所与时间", "Setting and period", "", "设计"),
        F("participants", "诊断标准、纳排标准（中医证候标准须给出来源）", "Diagnostic criteria and eligibility (with TCM syndrome standard source)", "", "设计"),
        F("sample_size", "样本量或样本量估算依据", "Sample size or its justification", "", "设计"),
        F("syndrome_standard", "证候/体质判定标准与判定者（双人独立？一致性 Kappa）", "Syndrome/constitution criteria and assessors (independent, kappa?)", "", "设计"),
        F("intervention", "干预措施（方剂组成、剂量、煎服法、疗程、对照）", "Interventions (composition, dose, decoction, course, comparator)", "", "干预"),
        F("outcome", "结局指标与最小临床重要差异（MCID）来源", "Outcomes and MCID source", "", "结局"),
        F("stats", "统计方法（检验、效应量 95%CI、多重校正、缺失值处理）", "Statistical methods", "", "统计"),
        F("software", "统计软件与版本", "Software and versions", "", "统计"),
        F("ethics_no", "伦理批件号（涉人研究必填）", "Ethics approval reference", "", "合规"),
        F("deid", "数据去标识方式（去标识字段与责任人）", "De-identification procedure", "", "合规"),
        F("registration", "临床试验注册号与注册平台（如未注册请写“未注册”；回顾性研究可写“不适用”）", "Trial registration number (or 'not registered')", "", "合规", True),
    ),
    sections=(
        Section("s1", "研究设计与场所", "Design and setting",
                "本研究为 {design}，于 {setting} 开展。",
                "This was a {design} conducted at {setting}."),
        Section("s2", "研究对象", "Participants",
                "诊断标准与纳排标准：{participants}；证候/体质判定：{syndrome_standard}；样本量：{sample_size}。",
                "Diagnostic and eligibility criteria: {participants}; syndrome/constitution assessment: {syndrome_standard}; sample size: {sample_size}."),
        Section("s3", "干预与对照", "Interventions",
                "干预措施：{intervention}。",
                "Interventions: {intervention}."),
        Section("s4", "结局与统计", "Outcomes and statistics",
                "结局指标与 MCID：{outcome}；统计方法：{stats}；软件：{software}。",
                "Outcomes and MCID: {outcome}; statistics: {stats}; software: {software}."),
        Section("s5", "伦理、注册与数据治理", "Ethics, registration and data governance",
                "伦理批件号：{ethics_no}；数据去标识：{deid}；临床试验注册：{registration}。",
                "Ethics approval: {ethics_no}; de-identification: {deid}; trial registration: {registration}."),
    ),
))

# ----------------------------------------------------------------------------------
# 药用植物与资源
# ----------------------------------------------------------------------------------
_reg(Domain(
    key="flora", cn="药用植物与资源研究", en="Medicinal plant and resource research",
    reporting_cn="物种鉴定与凭证标本可追溯 + 抽样设计可复现；保护评估按 IUCN 准则口径（草案须声明）",
    reporting_en="Traceable species identification with voucher specimens + reproducible sampling design; conservation assessment follows IUCN criteria (declared as preliminary if so)",
    fields=(
        F("taxonomy", "分类学依据（Flora 版本、World Flora Online/POWO 核对日期）", "Taxonomic authority (flora version, WFO/POWO check date)", "", "物种"),
        F("voucher", "凭证标本号与馆藏地、鉴定人", "Voucher specimen numbers, herbarium and identifier", "", "物种"),
        F("sampling", "采样设计（样地数、样方面积、个体数、采样时间）", "Sampling design", "", "采样"),
        F("site", "采样地经纬度、海拔、生境", "Sampling sites (coordinates, elevation, habitat)", "", "采样"),
        F("molecular", "分子标记/测序与建树方法（若有）", "Molecular markers / sequencing / phylogeny (if any)", "", "实验", True),
        F("chem", "化学成分或含量测定方法（若有）", "Phytochemical or quantitative analysis (if any)", "", "实验", True),
        F("stats", "统计方法（多样性指数、置换检验、排序等）", "Statistical methods", "", "统计"),
        F("conservation", "保护评估依据（IUCN 准则版本、EOO/AOO 网格）", "Conservation assessment basis (IUCN version, grid)", "", "保护"),
        F("software", "软件与版本", "Software and versions", "", "统计"),
    ),
    sections=(
        Section("s1", "物种鉴定", "Species identification",
                "分类学依据：{taxonomy}；凭证标本：{voucher}。",
                "Taxonomic treatment followed {taxonomy}; voucher specimens: {voucher}."),
        Section("s2", "采样设计", "Sampling",
                "采样设计：{sampling}；采样地：{site}。",
                "Sampling design: {sampling}; sampling sites: {site}."),
        Section("s3", "实验方法", "Laboratory methods",
                "分子分析：{molecular}；化学成分/含量测定：{chem}。",
                "Molecular analysis: {molecular}; phytochemical/quantitative analysis: {chem}."),
        Section("s4", "统计与保护评估", "Statistics and conservation assessment",
                "统计方法：{stats}；软件：{software}；保护评估：{conservation}。",
                "Statistics: {stats}; software: {software}; conservation assessment: {conservation}."),
    ),
))

# ----------------------------------------------------------------------------------
# 分子对接
# ----------------------------------------------------------------------------------
_reg(Domain(
    key="dock", cn="分子对接验证", en="Molecular docking validation",
    reporting_cn="重对接（阳性对照）验证流程通过后才报告结合能 + 对接参数与盒子完整报告",
    reporting_en="Re-docking (positive control) validation must pass before reporting affinities; full docking parameters and box reported",
    fields=(
        F("receptor", "受体来源（PDB ID、分辨率 Å、链、原始配体名）", "Receptor (PDB ID, resolution, chain, co-crystallised ligand)", "", "受体"),
        F("prep", "受体准备（去水/加氢/去配体、pH、软件）", "Receptor preparation", "", "受体"),
        F("redock", "重对接 RMSD（Å）与判定阈值（≤ 2.0 Å 通过）", "Re-docking RMSD and threshold", "", "验证"),
        F("ligand", "配体来源与构象（PubChem CID/自建 3D/MMFF94 优化）", "Ligand source and conformers", "", "配体"),
        F("software", "对接软件与版本（如 AutoDock Vina 1.2.5）", "Docking software and version", "", "对接"),
        F("box", "盒子尺寸（Å）与中心坐标", "Box size (Å) and centre coordinates", "", "对接"),
        F("scoring", "打分函数与结合能阈值说明", "Scoring function and affinity threshold rationale", "", "对接"),
        F("controls", "阳性/阴性对照（共晶配体重对接、已知抑制剂）", "Positive/negative controls", "", "验证"),
    ),
    sections=(
        Section("s1", "受体与配体准备", "Receptor and ligand preparation",
                "受体：{receptor}；受体准备：{prep}；配体：{ligand}。",
                "Receptor: {receptor}; preparation: {prep}; ligand: {ligand}."),
        Section("s2", "对接流程与参数", "Docking protocol and parameters",
                "对接软件：{software}；盒子：{box}；打分：{scoring}。",
                "Docking software: {software}; box: {box}; scoring: {scoring}."),
        Section("s3", "流程验证与对照", "Validation and controls",
                "重对接：{redock}；对照：{controls}。",
                "Re-docking: {redock}; controls: {controls}."),
    ),
))

# ----------------------------------------------------------------------------------
# 湿实验验证
# ----------------------------------------------------------------------------------
_reg(Domain(
    key="wet", cn="湿实验验证", en="Experimental (wet-lab) validation",
    reporting_cn="ARRIVE 2.0（动物）；细胞 STR 鉴定与支原体检测；分析方法学验证（线性/LOD/LOQ/精密度/加样回收率）",
    reporting_en="ARRIVE 2.0 (animals); STR authentication and mycoplasma testing for cells; analytical method validation (linearity/LOD/LOQ/precision/recovery)",
    fields=(
        F("model", "实验模型（细胞系及来源/STR、动物品系与合格证号）", "Experimental model (cell line provenance/STR, animal strain and licence)", "", "模型"),
        F("groups", "分组、样本量（每组 n）与随机化/盲法", "Groups, sample size (n per group), randomisation/blinding", "", "设计"),
        F("treatment", "给药/处理方案（剂量、频次、疗程、溶剂对照）", "Treatment protocol", "", "设计"),
        F("assay", "检测方法与仪器（试剂盒批号、平台）", "Assays and instruments (kit lot numbers, platform)", "", "检测"),
        F("validation", "分析方法学验证（线性 r²、LOD、LOQ、精密度 RSD、加样回收率）", "Analytical validation (linearity r², LOD, LOQ, precision, recovery)", "", "验证"),
        F("stats", "统计方法（检验、效应量、多重校正、异常值处理）", "Statistical methods", "", "统计"),
        F("ethics_no", "动物/伦理批件号（涉动物或人源样本必填）", "Animal/ethics approval reference", "", "合规"),
        F("software", "统计软件与版本", "Software and versions", "", "统计"),
    ),
    sections=(
        Section("s1", "模型", "Model",
                "实验模型：{model}；伦理/动物批件：{ethics_no}。",
                "Model: {model}; ethics/animal approval: {ethics_no}."),
        Section("s2", "设计与处理", "Design and treatment",
                "分组与样本量：{groups}；处理方案：{treatment}。",
                "Groups and sample size: {groups}; treatment: {treatment}."),
        Section("s3", "检测与分析验证", "Assays and analytical validation",
                "检测方法与仪器：{assay}；方法学验证：{validation}。",
                "Assays and instruments: {assay}; analytical validation: {validation}."),
        Section("s4", "统计", "Statistics",
                "统计方法：{stats}；软件：{software}。",
                "Statistics: {stats}; software: {software}."),
    ),
))

REPORTING_EXTRAS: Dict[str, Tuple[str, str]] = {
    "review": ("系统评价/综述：PRISMA 2020（检索式、去重、筛选流程图、偏倚风险工具）",
               "Systematic review: PRISMA 2020 (search strings, de-duplication, flow diagram, risk-of-bias tool)"),
    "ai": ("涉及 AI/机器学习：TRIPOD+AI 2024",
           "If AI/machine learning is involved: TRIPOD+AI 2024"),
}


@dataclass
class MethodsRequest:
    domain: str = "np"
    lang: str = "both"
    title: str = ""
    values: Dict[str, str] = field(default_factory=dict)
    claim_dock: bool = False
    claim_wet: bool = False
    involves_human: bool = False
    is_animal: bool = False
    data_availability: str = ""
    ai_tools: str = ""


@dataclass
class MethodsOut:
    markdown: str
    chinese: str
    english: str
    gaps: List[str]
    blocks: List[str]
    domain: str
    gaps_optional: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.blocks


def _v(req: MethodsRequest, spec: FieldSpec, gaps: List[str]) -> str:
    raw = (req.values.get(spec.key) or "").strip()
    if raw:
        return raw
    gaps.append(spec.cn)
    return PLACEHOLDER.format(spec.cn)


def _v_en(req: MethodsRequest, spec: FieldSpec) -> str:
    raw = (req.values.get(spec.key) or "").strip()
    return raw if raw else PLACEHOLDER.format(spec.en)


def build(req: MethodsRequest) -> MethodsOut:
    d = DOMAINS.get(req.domain)
    if d is None:
        raise KeyError(f"不支持的研究类型：{req.domain}（可选：{'/'.join(DOMAINS)}）")

    gaps: List[str] = []
    gaps_optional: List[str] = []
    blocks: List[str] = []

    # np 未声明做对接时：不把对接字段算作必填缺口，也不渲染对接子章节
    skip_dock = (req.domain == "np" and not req.claim_dock)
    fields = [f for f in d.fields if not (skip_dock and f.key in ("docking_general", "docking_extra"))]

    def _val(spec: FieldSpec, en: bool, record: bool = False) -> str:
        raw = (req.values.get(spec.key) or "").strip()
        label = spec.en if en else spec.cn
        if raw:
            return raw
        if record:
            (gaps_optional if spec.optional else gaps).append(spec.cn)
        return PLACEHOLDER.format(label)

    vals = {f.key: _val(f, False, record=True) for f in fields}
    vals_en = {f.key: _val(f, True, record=False) for f in fields}
    # gaps 去重，保持顺序
    gaps = list(dict.fromkeys(gaps))
    gaps_optional = list(dict.fromkeys(gaps_optional))

    # ---- 一致性阻断规则 ----
    if req.claim_dock or req.domain == "dock":
        docker = (req.values.get("docking_general") or req.values.get("receptor") or "").strip()
        redock = (req.values.get("redock") or "").strip()
        if req.claim_dock and not docker:
            blocks.append("声称做了分子对接验证（--claim-dock），但未给出受体 PDB ID / 分辨率等对接参数：不得在稿件中报告结合能")
        if req.claim_dock and docker and not redock:
            blocks.append("声称做了分子对接验证，但未给出重对接（阳性对照）RMSD：流程未验证，不得报告结合能")
    if req.involves_human and not (req.values.get("ethics_no") or "").strip():
        blocks.append("涉及人类受试者或人源样本，但未提供伦理批件号（--set ethics_no=…）：不得投稿")
    if req.is_animal and not (req.values.get("ethics_no") or "").strip():
        blocks.append("涉及动物实验，但未提供动物伦理/实验动物合格证号：不得投稿")
    if req.claim_wet:
        if not (req.values.get("validation") or "").strip():
            blocks.append("声称做了湿实验验证（--claim-wet），但未给出分析方法学验证（线性/LOD/LOQ/精密度/加样回收率）")

    def fill(tpl: str, table: Dict[str, str]) -> str:
        out = tpl
        for k, v in table.items():
            out = out.replace("{" + k + "}", v)
        return out

    ch_lines: List[str] = []
    en_lines: List[str] = []
    for sec in d.sections:
        if skip_dock and sec.key == "s6":
            ch_lines += ["### 分子对接验证", "", "本研究未进行分子对接验证，未报告任何结合能数值。", ""]
            en_lines += ["### Molecular docking validation", "", "No molecular docking validation was performed and no binding affinities are reported.", ""]
            continue
        ch_lines += [f"### {sec.cn_title}", "", fill(sec.cn, vals), ""]
        en_lines += [f"### {sec.en_title}", "", fill(sec.en, vals_en), ""]

    extra_cn = d.reporting_cn
    extra_en = d.reporting_en
    for extra_key, (cn, en) in REPORTING_EXTRAS.items():
        if req.domain == extra_key or (extra_key == "ai" and (req.ai_tools.strip())):
            extra_cn += "；" + cn
            extra_en += "; " + en

    da_cn = req.data_availability.strip() or PLACEHOLDER.format("数据与代码存放位置（仓库/附录编号）")
    da_en = req.data_availability.strip() or PLACEHOLDER.format("data and code repository / supplementary file numbers")
    if not req.data_availability.strip():
        gaps.append("数据与代码存放位置（仓库/附录编号）")
    if req.ai_tools.strip():
        ai_cn = (f"本文使用 {req.ai_tools.strip()} 辅助文献信息抽取、统计分析脚本编写与文字润色；所有数据、结论与引用均经作者逐条核验，"
                 "AI 未参与结果判定，作者对全文内容负全部责任。")
        ai_en = (f"{req.ai_tools.strip()} was used for literature information extraction, analysis-script drafting and language editing; "
                 "all data, conclusions and citations were verified item by item by the authors, AI did not participate in outcome adjudication, and the authors take full responsibility for the content.")
    else:
        ai_cn = "本文未使用生成式 AI 工具参与数据分析或写作。"
        ai_en = "No generative AI tools were used for data analysis or writing."

    ch_lines += ["### 报告规范", "", extra_cn, ""]
    en_lines += ["### Reporting standard", "", extra_en, ""]
    ch_lines += ["### 数据与代码可用性", "", f"支撑结论的数据、脚本与参数文件存放于：{da_cn}。第三方数据库数据按各自许可条款引用，不二次分发受限数据。", ""]
    en_lines += ["### Data and code availability", "", f"Data, scripts and parameter files supporting the conclusions are available at {da_en}. Third-party database records are cited under their own licences and are not redistributed where licences forbid it.", ""]
    ch_lines += ["### AI 使用声明", "", ai_cn, ""]
    en_lines += ["### AI-use statement", "", ai_en, ""]

    chinese = "\n".join(ch_lines).strip()
    english = "\n".join(en_lines).strip()

    head = [f"# {req.title.strip() or d.cn + '研究'} — 方法学与报告规范章节（{d.cn} / {d.en}）", ""]
    head.append(f"- 研究类型：{d.cn}（{d.en}）｜ 语言：{req.lang}")
    head.append(f"- 报告规范：{d.reporting_cn}")
    if gaps or blocks or gaps_optional:
        head += ["", "## 待补清单（未填项已渲染为占位符，禁止带着占位符投稿）"]
        head += [f"- 【待填】{g}" for g in gaps]
        head += [f"- 【待填·可选】{g}" for g in gaps_optional]
        head += [f"- **【阻断】**{b}" for b in blocks]
    head.append("")
    md = "\n".join(head)
    if req.lang in ("zh", "both"):
        md += "\n## 中文版（中文期刊 / 学位论文）\n\n" + chinese + "\n\n"
    if req.lang in ("en", "both"):
        md += "\n## English version (SCI submission)\n\n" + english + "\n\n"
    md += ("---\n\n> 说明：本文件为结构性模板。所有数据库版本、阈值、检索词、批号、PDB ID 均须由作者按实际填写；"
           "灵素只做口径与合规约束，不生成任何未经核实的事实。\n")
    return MethodsOut(markdown=md.strip() + "\n", chinese=chinese, english=english, gaps=gaps, blocks=blocks,
                      domain=req.domain, gaps_optional=gaps_optional)


def schema(domain: Optional[str] = None) -> Dict[str, Any]:
    """返回可选研究类型与字段定义（CLI --json / 本地界面用）。"""
    keys = [domain] if domain else list(DOMAINS)
    out: Dict[str, Any] = {}
    for k in keys:
        d = DOMAINS.get(k)
        if not d:
            continue
        out[k] = {"cn": d.cn, "en": d.en, "reporting_cn": d.reporting_cn,
                  "fields": [{"key": s.key, "cn": s.cn, "en": s.en, "hint": s.hint, "group": s.group} for s in d.fields]}
    return out


def save(out: MethodsOut, out_dir: str, name: str = "方法学与报告规范章节") -> Dict[str, str]:
    from . import provenance

    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{name}.md"
    p.write_text(provenance.stamp_text(out.markdown), "utf-8")
    return {"md": str(p)}
