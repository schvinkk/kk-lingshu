"""flora 的 12 个研究类型注册表（外加 general 通用类型）。

每个类型显式声明：必填字段、启用的确定性统计块、证据类型、AI 边界、验收判据。
新增类型只改这里，不改引擎——保证"每个类型都按同一套统计规范计算"。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass(frozen=True)
class StudyType:
    key: str
    cn: str
    focus: str                       # 一句话定位
    required: List[str]
    blocks: List[str]                # 启用的统计块
    evidence_type: str
    ai_boundary: List[str]
    acceptance: List[str]
    needs_numeric: bool = True       # 是否必须有数值指标列
    imrad_hint: str = ""

    def as_dict(self) -> dict:
        return {"key": self.key, "cn": self.cn, "focus": self.focus,
                "required": self.required, "blocks": self.blocks,
                "evidence_type": self.evidence_type,
                "ai_boundary": self.ai_boundary, "acceptance": self.acceptance,
                "imrad_hint": self.imrad_hint}


_NO_AI_VERDICT = [
    "AI 不得直接判定某处理/某产地/某基因型「更好」「更优」——只输出统计量与效应量",
    "AI 不得在无参考库命中时推断物种身份",
    "AI 不得把相关写成因果",
]

TYPES: Dict[str, StudyType] = {}


def _reg(t: StudyType) -> None:
    TYPES[t.key] = t


_reg(StudyType(
    key="taxonomy", cn="分类与鉴定",
    focus="条形码/形态/分子鉴定结果的可靠性与物种归属核对",
    required=["identification_method"],
    blocks=["barcode", "name_mapping", "desc"],
    evidence_type="computed_identification_support",
    ai_boundary=[
        "AI 不得凭图片或文字描述「认定」物种",
        "参考库未命中时必须输出「未鉴定/待核」，不得给最相近物种当作结论",
    ] + _NO_AI_VERDICT[:2],
    acceptance=[
        "每条鉴定结论都能回指参考库条目、版本与相似度阈值",
        "未能达到阈值的样本标为 unassigned，不进入下游物种统计",
    ],
    imrad_hint="方法学应交代条形码片段、参考库版本、相似度阈值与判定规则",
))

_reg(StudyType(
    key="genetics", cn="遗传多样性",
    focus="居群遗传多样性、分化与结构的确定性计算（居群标识来自基因型表）",
    required=[],
    blocks=["genetic_diversity", "correlation", "desc"],
    evidence_type="computed_population_genetics",
    ai_boundary=[
        "AI 不得推断居群历史（瓶颈、迁移）除非有专门模型输出支撑",
        "位点数不足时不得给出遗传结构结论",
    ],
    acceptance=[
        "Na/Ne/Ho/He/PIC 的计算口径（位点数、缺失处理）必须写明",
        "Fst 等分化指标需报告位点数量与样本量",
    ],
    imrad_hint="结果需给出位点过滤标准、缺失率阈值与 Hardy-Weinberg 检验结论",
))

_reg(StudyType(
    key="physiology", cn="生理与品质性状",
    focus="处理/产地/时期对生理生化与品质指标的影响",
    required=["group"],
    blocks=["group_effect", "correlation", "desc"],
    evidence_type="computed_effect",
    ai_boundary=_NO_AI_VERDICT,
    acceptance=[
        "每组重复数、方差齐性与正态性检验结论必须报告",
        "多组比较必须给多重校正后的 q 值",
    ],
    imrad_hint="结果按「指标 × 组别」逐项给均值±SD、效应量与校正后 p",
))

_reg(StudyType(
    key="ecology", cn="生态与适生区",
    focus="产地环境—品质关系与适生区判定（环境相似度/逻辑回归，非黑箱）",
    required=["latitude", "longitude", "env_source", "env_version", "env_resolution"],
    blocks=["suitability", "group_effect", "correlation", "desc"],
    evidence_type="computed_suitability",
    ai_boundary=[
        "AI 不得声称「某地一定适宜种植」——只输出模型给出的适生概率与阈值",
        "环境图层缺来源/版本/分辨率时不得出图",
    ],
    acceptance=[
        "每个图层记录来源、版本、分辨率；模型给 AUC 与阈值选择依据",
        "样本量 < 15 时模型结果标为 exploratory",
    ],
    imrad_hint="方法需写清图层清单、空间分辨率、背景点抽样方式与 AUC/阈值",
))

_reg(StudyType(
    key="cultivation", cn="栽培与种植",
    focus="栽培措施（施肥/密度/遮阴/灌溉/采收期）对产量与品质的效应",
    required=["treatment"],
    blocks=["group_effect", "correlation", "growth_curve", "desc"],
    evidence_type="computed_effect",
    ai_boundary=_NO_AI_VERDICT,
    acceptance=[
        "处理组与对照组必须同批次、同产地，否则标注混杂",
        "产量与品质指标分开报告，不得合成单一「综合得分」隐去权衡",
    ],
    imrad_hint="需写清试验设计（小区面积、重复、随机区组）与农艺措施具体参数",
))

_reg(StudyType(
    key="metabolism", cn="代谢与成分",
    focus="代谢物/成分差异与基因—代谢物关联（含多重校正）",
    required=[],
    blocks=["group_effect", "correlation", "enrichment", "desc"],
    evidence_type="computed_association",
    ai_boundary=[
        "AI 不得为未注释的峰编造化合物名称",
        "相关性不得超过 |r| 阈值与 q 值阈值被写成「调控关系」",
    ],
    acceptance=[
        "化合物注释需给数据库、版本与匹配分数",
        "差异分析必须给 FC、q 值与检验方法",
    ],
    imrad_hint="代谢组方法需交代提取、仪器、色谱柱、内标与注释库版本",
))

_reg(StudyType(
    key="microbiome", cn="微生物组",
    focus="根际/内生微生物多样性、群落结构与处理效应",
    required=[],
    blocks=["diversity", "community", "group_effect", "desc"],
    evidence_type="computed_community",
    ai_boundary=[
        "AI 不得由 16S 数据推断功能或表型",
        "不得把 PERMANOVA 显著写成「处理导致群落改变」的因果结论",
    ],
    acceptance=[
        "测序深度、抽平策略与引物区必须写明",
        "PERMANOVA 需给 R²、F、p 与置换次数",
    ],
    imrad_hint="需写清 DNA 提取、引物、测序平台、抽平深度与 β 多样性距离",
))

_reg(StudyType(
    key="breeding", cn="育种与种质",
    focus="种质/基因型间性状差异与候选材料排序（不生成「品种审定」结论）",
    required=["genotype_group"],
    blocks=["group_effect", "genetic_diversity", "correlation", "desc"],
    evidence_type="computed_comparison",
    ai_boundary=[
        "AI 不得给出品种审定、推广建议或适应性承诺",
        "综合排序必须公开权重与标准化方法",
    ],
    acceptance=[
        "基因型来源与重复数必须可追溯",
        "排序结果需给敏感性（权重变化下的稳定性）",
    ],
    imrad_hint="需说明参试材料来源、田间设计、考察性状与统计模型",
))

_reg(StudyType(
    key="conservation", cn="保护与资源评估",
    focus="分布现状、威胁与保护优先级的**草案**（不替代 IUCN 正式评估）",
    required=["latitude", "longitude"],
    blocks=["draft_assessment", "suitability", "group_effect", "desc"],
    evidence_type="computed_draft_assessment",
    ai_boundary=[
        "AI 不得直接给出 IUCN 等级结论——只输出按规则计算的草案条目与缺失项",
        "分布点 < 5 时不得计算分布区面积类指标",
    ],
    acceptance=[
        "每条评估准则的输入、阈值与计算结果逐项列出",
        "缺失数据必须显式列出，不得用默认值填充",
    ],
    imrad_hint="需给分布点来源、去重规则、投影与面积计算方法",
))

_reg(StudyType(
    key="postharvest", cn="采收与加工",
    focus="干燥/炮制/贮藏条件对成分与品质的影响",
    required=["treatment"],
    blocks=["group_effect", "correlation", "desc"],
    evidence_type="computed_effect",
    ai_boundary=_NO_AI_VERDICT,
    acceptance=[
        "加工参数（温度、时间、湿度）必须记录，否则不得比较",
        "成分变化需与水分/得率一并报告，避免换算误差",
    ],
    imrad_hint="需交代采收期、初加工、干燥曲线与取样时点",
))

_reg(StudyType(
    key="biotech", cn="生物技术",
    focus="组织培养/毛状根/细胞悬浮等体系的产量与成分效应",
    required=["treatment"],
    blocks=["group_effect", "correlation", "growth_curve", "desc"],
    evidence_type="computed_effect",
    ai_boundary=[
        "AI 不得声称某个体系「可工业化生产」",
        "诱导子/激素浓度效应需给剂量—效应关系，不得只报单点最优",
    ],
    acceptance=[
        "培养基配方、激素浓度、培养条件与继代次数必须记录",
        "产量以干重计，需给生物学重复数",
    ],
    imrad_hint="需写清外植体来源、灭菌、培养基、光温条件与取样时间点",
))

_reg(StudyType(
    key="ethnobotany", cn="民族植物学",
    focus="地方名—用途—基原植物的结构化整理与跨名录映射",
    required=["local_name"],
    blocks=["name_mapping", "contingency", "desc"],
    evidence_type="structured_record",
    ai_boundary=[
        "AI 不得替受访者补全用途或疗效描述",
        "地方名不得在无依据时映射到某拉丁名",
    ],
    acceptance=[
        "每条用途记录需带受访者编号（脱敏）、地点与采集时间",
        "三名（地方名—中药名—拉丁名）未映射项单列，不合并",
    ],
    imrad_hint="需写清知情同意、受访者纳入标准、访谈提纲与凭证标本编号",
))

_reg(StudyType(
    key="general", cn="通用",
    focus="通用描述统计与组间比较（用于初步探索）",
    required=[],
    blocks=["group_effect", "correlation", "desc"],
    evidence_type="computed_effect",
    ai_boundary=_NO_AI_VERDICT,
    acceptance=["必须声明所用检验与校正方法"],
    imrad_hint="探索性分析需在方法中标注 exploratory",
))

TYPE_KEYS: List[str] = list(TYPES.keys())


def get(key: str) -> StudyType:
    k = (key or "general").lower()
    if k not in TYPES:
        raise KeyError(f"未知研究类型：{key}；可用：{', '.join(TYPE_KEYS)}")
    return TYPES[k]


def table(rows: bool = True):
    """返回类型总表（供 CLI 打印）。"""
    data = [t.as_dict() for t in TYPES.values()]
    if rows:
        return data
    import pandas as pd
    return pd.DataFrame([{ "类型": t.cn, "key": t.key, "定位": t.focus,
                          "必填字段": ", ".join(t.required) or "—",
                          "统计块": ", ".join(t.blocks) } for t in TYPES.values()])
