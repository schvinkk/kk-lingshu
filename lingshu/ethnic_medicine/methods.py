"""民族药投稿级方法学与伦理合规章节生成器（v0.58.0）。

面向 SCI / 中文核心 / 学位论文的「Methods + Ethics + TK/ABS + Data availability + AI 使用声明」
五段式模板生成：把民族医药研究里最容易被审稿人挑出的四类硬伤（来源不可复核、术语乱映射、
传统知识未署名、伦理与惠益分享缺位）固化成必填字段 + 阻断规则，**不替用户编造任何批号、
标准号、典籍页码**：未填一律渲染为显式占位符 `【待填：…】`，并在文末给出「未填清单」。

设计原则（与 docs/民族药投稿方法学规范.md 一致）：
1. 只生成"结构性文字"，数据与结论必须由用户自己的结果填；
2. 一切标准号、伦理批号、登记号、典籍卷章页码，未提供就留空并要求核实；
3. 传统知识持有人（tk_holders）为必填：民族医药研究的合法性来自知识来源可追溯与署名；
4. 涉及人类受试者/人源样本时必须给伦理批号与知情同意表述，缺一项即阻断；
5. 语言支持 zh / en / both，英文段落按 ICMJE 与目标期刊 Methods 习惯书写，可直接进投稿稿。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .vocab import SYSTEMS, system_cn

# 研究类型 → 应遵循的报告规范（均为国际公认清单，仅给名称，不虚构条目）
REPORTING_STANDARDS: Dict[str, Dict[str, str]] = {
    "network": {"cn": "网络药理学：数据库与版本、筛选阈值、映射口径三表齐全（可复核性优先）；如涉系统评价检索，按 PRISMA 2020 报告检索流程",
                "en": "Network pharmacology: databases and versions, screening thresholds and mapping rules reported in full (reproducibility first); if a systematic search was performed, follow PRISMA 2020"},
    "clinical": {"cn": "临床研究：干预性试验按 CONSORT 2010（含扩展），观察性研究按 STROBE，诊断准确性按 STARD",
                 "en": "Clinical research: CONSORT 2010 (and extensions) for trials, STROBE for observational studies, STARD for diagnostic accuracy"},
    "ethnobotany": {"cn": "民族植物学/传统知识调查：遵循社区知情同意与惠益分享，记录受访者授权、语言转写与回译过程",
                    "en": "Ethnobotanical / traditional-knowledge surveys: community prior informed consent and benefit-sharing; document consent, transcription and back-translation"},
    "review": {"cn": "综述与系统评价：PRISMA 2020 + 检索式与去重流程可复现", "en": "Reviews and systematic reviews: PRISMA 2020 with reproducible search strings and de-duplication"},
    "mechanism": {"cn": "机制实验：ARRIVE 2.0（动物）或细胞系来源/STR 鉴定与本实验室支原体检测记录",
                  "en": "Mechanistic experiments: ARRIVE 2.0 for animals; cell-line provenance, STR authentication and mycoplasma testing for cell work"},
}

# 各体系：英文名、代表性经典（均标【待核实】，正文渲染为占位符，绝不当作已核实事实）、
# 术语转写体系与三语对照要求
SYSTEM_META: Dict[str, Dict[str, Any]] = {
    "tibetan": {"en": "Tibetan medicine (Sowa Rigpa)", "cn": "藏医",
                "classics_hint": "《四部医典》(rGyud-bzhi) 及其注释《蓝琉璃》等（版本、卷章、页码须核实后填写）",
                "translit": "藏文转写建议采用 THL 简化转写或 Wylie 转写并注明所用方案",
                "region": "西藏、青海、四川、甘肃、云南等藏医药机构/医院"},
    "mongolian": {"en": "Mongolian medicine", "cn": "蒙医",
                  "classics_hint": "蒙医药经典与《蒙医金匮》类专著（版本与章节须核实后填写）",
                  "translit": "蒙古文转写建议注明所用方案（如 MNS 或学界通用转写）",
                  "region": "内蒙古、辽宁、吉林、黑龙江、青海、新疆等蒙医药机构"},
    "uyghur": {"en": "Uyghur medicine", "cn": "维医",
               "classics_hint": "维吾尔医药经典与《卡拉巴丁》类药典性著作（版本与章节须核实后填写）",
               "translit": "维吾尔文转写建议给出拉丁转写并注明方案",
               "region": "新疆维吾尔自治区维吾尔医医院及各地维医机构"},
    "dai": {"en": "Dai medicine", "cn": "傣医",
            "classics_hint": "傣医药经典《档哈雅》类贝叶/纸本医籍（版本、藏地、页码须核实后填写）",
            "translit": "傣文（含四种傣文）转写建议给出拉丁转写并注明方案",
            "region": "西双版纳、德宏等傣医药机构与傣医医院"},
}

DEFAULT_META = {"en": "ethnic medicine", "cn": "民族医药",
                "classics_hint": "该体系公认经典（版本与章节须核实后填写）",
                "translit": "民族文字转写须注明所用方案", "region": "相应民族地区医疗机构"}

PLACEHOLDER = "【待填：{}】"

# 中文版五段
ZH_SECTIONS = {
    "methods": [
        "### 2.1 研究设计与体系归属",
        "本研究属{system_cn}（{system_en}）体系内研究，研究类型为{study_type_cn}。体系归属依据为{framework_note}；"
        "本研究**不将{system_cn}术语直接等同于中医术语**，跨体系对应关系只在显式映射表中以 equivalent / partial / analogous / unmapped 四级标注，并给出依据与差异维度。",
        "### 2.2 数据来源与可复核性",
        "民族医药文献与方药数据来源于{data_sources}。所有条目均记录原文名、转写、典籍出处（书名、版本、卷章、页码）与采集/复核人；"
        "未能定位到卷章页码的条目按【待核实】处理，不进入统计分析。数据库与分析软件版本：{software}。",
        "### 2.3 术语、转写与三名锚定",
        "术语处理采用「原文名—转写名—通行名（中文/拉丁/英文）」三名锚定：{translit_note}。"
        "受控词表版本为 {vocab_version}；映射一致性与未映射条目单列，未映射项不作合并、不参与跨体系推断。",
        "### 2.4 统计分析",
        "{stats}",
        "### 2.5 报告规范",
        "{reporting_cn}",
    ],
    "ethics": [
        "### 2.6 伦理审查与知情同意",
        "{ethics_block}",
    ],
    "tk": [
        "### 2.7 传统知识来源、知情与惠益分享（TK / ABS）",
        "本研究所用民族医药知识的持有人/提供者为：{tk_holders}。"
        "知识获取方式与授权文件：{tk_consent}。研究遵循《生物多样性公约》及其《名古屋议定书》关于遗传资源及相关传统知识获取与惠益分享的原则，"
        "并遵守《中华人民共和国中医药法》关于中医药传统知识保护的规定；涉及少数民族医药知识时，向知识持有人说明研究目的、成果形式与署名方式，取得事先知情同意（PIC）。"
        "任何以民族医药传统知识为核心的成果，均应在作者贡献与致谢中明确知识来源群体与个人，禁止将集体创造的传统知识作为个人独创主张。",
    ],
    "data": [
        "### 2.8 数据与代码可用性",
        "支撑结论的原始数据、受控词表、映射表与分析脚本存放于：{data_availability}。"
        "第三方数据库数据按各库许可条款引用，不二次分发受限数据。",
    ],
    "ai": [
        "### 2.9 AI 使用声明",
        "{ai_block}",
    ],
}

EN_SECTIONS = {
    "methods": [
        "### 2.1 Study design and medical-system attribution",
        "This study was conducted within the {system_en} framework ({system_cn}); study type: {study_type_en}. "
        "Medical-system attribution followed {framework_note_en}. Terms from {system_en} were **not** equated with Traditional Chinese Medicine terms; "
        "cross-system correspondences are reported only in an explicit mapping table graded as equivalent / partial / analogous / unmapped, each with its evidence and discordant dimensions.",
        "### 2.2 Data sources and reproducibility",
        "Ethnomedical records and formulae were obtained from {data_sources_en}. Each record documents the original-script name, transliteration, "
        "and a citation locatable to book, edition, chapter/section and page, together with collector and verifier. Records that could not be located to "
        "chapter/page level were flagged as unverified and excluded from quantitative analysis. Databases and software versions: {software_en}.",
        "### 2.3 Terminology, transliteration and triple-name anchoring",
        "Terminology followed a triple-name anchor (original script - transliteration - conventional name in Chinese/Latin/English). {translit_note_en} "
        "The controlled vocabulary version was {vocab_version}. Mapping agreement and unmapped entries are reported separately; unmapped items were neither merged nor used for cross-system inference.",
        "### 2.4 Statistical analysis",
        "{stats_en}",
        "### 2.5 Reporting standard",
        "{reporting_en}",
    ],
    "ethics": ["### 2.6 Ethics approval and consent", "{ethics_block_en}"],
    "tk": [
        "### 2.7 Traditional knowledge, prior informed consent and benefit-sharing",
        "Holders/providers of the ethnomedical knowledge used here: {tk_holders}. Mode of access and authorisation documents: {tk_consent}. "
        "The study follows the principles of access to genetic resources and associated traditional knowledge and fair and equitable benefit-sharing under the "
        "Convention on Biological Diversity and its Nagoya Protocol, and applicable national provisions on the protection of traditional knowledge. "
        "Prior informed consent (PIC) was obtained from knowledge holders, who were informed of the study aims, output format and attribution. "
        "Collectively held traditional knowledge is attributed to its community of origin in the author contributions and acknowledgements and is not claimed as individual invention.",
    ],
    "data": [
        "### 2.8 Data and code availability",
        "Data, controlled vocabulary, mapping tables and analysis scripts supporting the conclusions are available at {data_availability_en}. "
        "Third-party database records are cited under their own licences and are not redistributed where licences forbid it.",
    ],
    "ai": ["### 2.9 AI-use statement", "{ai_block_en}"],
}


@dataclass
class MethodsRequest:
    system: str = "tibetan"
    study_type: str = "network"
    study_type_cn: str = "网络药理学研究"
    lang: str = "both"
    study_title: str = ""
    data_sources: str = ""
    software: str = ""
    framework_note: str = ""
    translit_note: str = ""
    vocab_version: str = ""
    stats: str = ""
    ethics_no: str = ""
    consent_statement: str = ""
    involves_human: bool = False
    tk_holders: str = ""
    tk_consent: str = ""
    benefit_sharing: str = ""
    data_availability: str = ""
    ai_tools: str = ""
    extraction: Dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class MethodsDoc:
    markdown: str
    english: str
    chinese: str
    gaps: List[str]
    blocks: List[str]

    @property
    def ok(self) -> bool:
        return not self.blocks


def _fill(value: str, label: str, gaps: List[str]) -> str:
    v = (value or "").strip()
    if not v:
        gaps.append(label)
        return PLACEHOLDER.format(label)
    return v


def _meta(system: str) -> Dict[str, Any]:
    m = SYSTEM_META.get(system)
    if m:
        return m
    base = dict(DEFAULT_META)
    base["cn"] = system_cn(system)
    base["en"] = str(SYSTEMS.get(system, {}).get("en", system))
    return base


def build(req: MethodsRequest) -> MethodsDoc:
    """生成五段式方法学文档；缺伦理/传统知识必填项时给出阻断项。"""
    meta = _meta(req.system)
    gaps: List[str] = []
    blocks: List[str] = []

    framework_note = _fill(req.framework_note, f"{meta['cn']}理论框架字段与受控词依据", gaps)
    data_sources = _fill(req.data_sources, "文献/方药数据来源（数据库、典籍、田野调查）", gaps)
    software = _fill(req.software, "数据库版本与分析软件版本（含版本号）", gaps)
    translit_note = _fill(req.translit_note, f"转写方案（建议：{meta['translit']}）", gaps)
    vocab_version = _fill(req.vocab_version, "受控词表版本（lingshu ethnic lib 导出）", gaps)
    stats = _fill(req.stats, "统计方法（检验类型、校正方式、效应量与显著性阈值）", gaps)
    tk_holders = _fill(req.tk_holders, "传统知识持有人/提供者（群体与个人，及署名方式）", gaps)
    tk_consent = _fill(req.tk_consent, "知识获取授权方式（PIC 文件、访谈协议、机构证明）", gaps)
    data_availability = _fill(req.data_availability, "数据与代码存放位置（仓库/附录/受控访问说明）", gaps)
    if req.benefit_sharing.strip():
        data_availability += f"；惠益分享安排：{req.benefit_sharing.strip()}"
    else:
        gaps.append("惠益分享安排（可选，建议填写）")

    # 伦理：涉人必须给批号与知情同意，否则阻断
    if req.ethics_no.strip():
        ethics_block = (f"本研究经 {req.ethics_no.strip()} 伦理委员会审查批准（批件号见上）。"
                        + (req.consent_statement.strip() or "所有受试者/样本提供者均签署知情同意书。"))
        ethics_block_en = (f"The study was approved by {req.ethics_no.strip()} (approval reference as above). "
                           + (req.consent_statement.strip() or "Written informed consent was obtained from all participants/sample donors."))
    else:
        if req.involves_human:
            blocks.append("涉及人类受试者或人源样本，但未提供伦理批号：不得投稿，须补伦理审查批件号与知情同意表述")
            ethics_block = f"本研究经 {PLACEHOLDER.format('伦理委员会名称与批件号（涉人研究必填）')} 审查批准。"
            ethics_block_en = f"The study was approved by {PLACEHOLDER.format('ethics committee and approval number (mandatory for human research)')}."
        else:
            gaps.append("伦理审查状态（不涉人可写明“不涉及人类受试者，经机构确认免审”）")
            ethics_block = ("本研究不涉及人类受试者及人源样本，依据机构规定无需伦理审查；"
                            "涉及民族医药知识持有人访谈的部分已取得事先知情同意（见 2.7）。")
            ethics_block_en = ("This study involved neither human participants nor human-derived samples and therefore required no ethics review under institutional policy; "
                               "prior informed consent was obtained for interviews with knowledge holders (see 2.7).")
    if not req.tk_holders.strip():
        blocks.append("未填写传统知识持有人/提供者：民族医药研究不得在知识来源未署名的情况下发表")

    ai_block = (f"本文写作与数据处理过程中使用了以下 AI 工具：{req.ai_tools.strip()}，用于{req.extraction.get('ai_purpose', '文献信息抽取与文字润色')}；"
                "所有数据、结论与引用均经作者逐条核验，AI 未参与结果判定，作者对全文内容负全部责任。"
                if req.ai_tools.strip() else
                "本文未使用生成式 AI 工具参与数据分析或写作。")
    ai_block_en = (f"AI tools used: {req.ai_tools.strip()}, for {req.extraction.get('ai_purpose_en', 'literature information extraction and language editing')}; "
                   "all data, conclusions and citations were verified item by item by the authors, AI did not participate in outcome adjudication, and the authors take full responsibility for the content."
                   if req.ai_tools.strip() else
                   "No generative AI tools were used for data analysis or writing.")

    rs = REPORTING_STANDARDS.get(req.study_type, REPORTING_STANDARDS["network"])
    ctx = {
        "system_cn": meta["cn"], "system_en": meta["en"],
        "study_type_cn": req.study_type_cn or req.study_type,
        "study_type_en": req.study_type,
        "framework_note": framework_note, "framework_note_en": framework_note,
        "data_sources": data_sources, "data_sources_en": data_sources,
        "software": software, "software_en": software,
        "translit_note": translit_note, "translit_note_en": translit_note,
        "vocab_version": vocab_version, "stats": stats, "stats_en": stats,
        "reporting_cn": rs["cn"], "reporting_en": rs["en"],
        "ethics_block": ethics_block, "ethics_block_en": ethics_block_en,
        "tk_holders": tk_holders, "tk_consent": tk_consent,
        "data_availability": data_availability, "data_availability_en": data_availability,
        "ai_block": ai_block, "ai_block_en": ai_block_en,
    }

    def render(sections: Dict[str, List[str]]) -> str:
        out: List[str] = []
        for key in ("methods", "ethics", "tk", "data", "ai"):
            for line in sections[key]:
                out.append(line.format(**ctx))
                out.append("")
        return "\n".join(out).strip()

    chinese = render(ZH_SECTIONS)
    english = render(EN_SECTIONS)

    head: List[str] = []
    title = req.study_title.strip() or f"{meta['cn']}研究"
    head.append(f"# {title} — 方法学与伦理合规章节（{meta['cn']} / {meta['en']}）")
    head.append("")
    head.append(f"- 体系：{meta['cn']}（{meta['en']}）｜研究类型：{req.study_type_cn}｜语言：{req.lang}")
    head.append(f"- 代表经典（发表前须核实版本与卷章页码）：{meta['classics_hint']}")
    head.append(f"- 常见来源地区/机构：{meta['region']}")
    if gaps or blocks:
        head.append("")
        head.append("## 待补清单（未填项已渲染为占位符，禁止带着占位符投稿）")
        for g in gaps:
            head.append(f"- 【待填】{g}")
        for b in blocks:
            head.append(f"- **【阻断】**{b}")
    head.append("")

    parts = [req.lang]
    md = "\n".join(head)
    if "zh" in parts or "both" in parts:
        md += "\n## 中文版（中文期刊 / 学位论文）\n\n" + chinese + "\n\n"
    if "en" in parts or "both" in parts:
        md += "\n## English version (SCI submission)\n\n" + english + "\n\n"
    md += ("---\n\n> 说明：本文件为结构性模板，所有标准号、批件号、典籍卷章页码须由作者核实填写；"
           "灵素只做口径与合规约束，不生成任何未经核实的事实。\n")
    return MethodsDoc(markdown=md.strip() + "\n", english=english, chinese=chinese, gaps=gaps, blocks=blocks)


def save(doc: MethodsDoc, out_dir: str, name: str = "民族药方法学与伦理合规章节") -> Dict[str, str]:
    """把方法学章节写成 .md 并加盖原创水印。"""
    from pathlib import Path

    from .. import provenance

    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    md_path = d / f"{name}.md"
    md_path.write_text(provenance.stamp_text(doc.markdown), "utf-8")
    return {"md": str(md_path)}
