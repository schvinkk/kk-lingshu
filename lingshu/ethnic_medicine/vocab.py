"""民族医药受控词表：支持体系、理论框架字段、映射类型、置信度。

词表来源见 docs/民族医药术语标准登记.md；每条内置框架只放“该体系公认的核心理论关键词”，
**均按【待核实】对待**（不得声称已对齐现行标准）；允许用户用 `--framework-vocab 文件.csv`
追加受控框架字段（列：system, term, label）。

v0.36.0 新增体系（依据公开教学/政府/标准资料整理，来源见 docs/民族医药术语标准登记.md）：
  miao（苗医·两纲五经/冷病热病）、zhuang（壮医·阴阳为本/三气同步/三道两路/毒虚致病）、
  yao（瑶医·盈亏平衡/三元和谐/症同疾异）、korean（朝医·四象人）、kazakh（哈萨克医·六元）。
"""

from __future__ import annotations

from typing import Dict, List

SYSTEMS: Dict[str, Dict[str, object]] = {
    "tibetan": {"cn": "藏医", "en": "Tibetan medicine", "frameworks": ["rlung", "mkhris_pa", "bad_kan"], "aliases": {"隆": "rlung", "赤巴": "mkhris_pa", "培根": "bad_kan"}},
    "mongolian": {"cn": "蒙医", "en": "Mongolian medicine", "frameworks": ["hey", "xila", "badagan"], "aliases": {"赫依": "hey", "希拉": "xila", "巴达干": "badagan"}},
    "uyghur": {"cn": "维医", "en": "Uyghur medicine", "frameworks": ["mizaj", "hilit"], "aliases": {"密杂吉": "mizaj", "合力特": "hilit"}},
    "dai": {"cn": "傣医", "en": "Dai medicine", "frameworks": ["wind", "fire", "water", "earth"], "aliases": {"风": "wind", "火": "fire", "水": "water", "土": "earth"}},
    "miao": {"cn": "苗医", "en": "Miao medicine", "frameworks": ["cold_disease", "heat_disease"],
             "aliases": {"冷病": "cold_disease", "热病": "heat_disease"},
             "source": "两纲五经辨证：两纲=冷病/热病（广西壮族自治区中医药管理局网站）"},
    "zhuang": {"cn": "壮医", "en": "Zhuang medicine", "frameworks": ["yin_yang", "three_qi", "three_dao_two_lu", "toxin_deficiency",
                                              "gu_dao", "shui_dao", "qi_dao", "long_lu", "huo_lu"],
               "aliases": {"阴阳为本": "yin_yang", "三气同步": "three_qi", "三道两路": "three_dao_two_lu",
                           "毒虚致病": "toxin_deficiency", "谷道": "gu_dao", "水道": "shui_dao", "气道": "qi_dao",
                           "龙路": "long_lu", "火路": "huo_lu"},
               "source": "壮医基础理论（广西中医药大学壮医药学院课程质量标准、执业医师考试大纲）"},
    "yao": {"cn": "瑶医", "en": "Yao medicine", "frameworks": ["ying_kui", "san_yuan", "zheng_tong_ji_yi"],
            "aliases": {"盈亏平衡": "ying_kui", "三元和谐": "san_yuan", "症同疾异": "zheng_tong_ji_yi"},
            "source": "瑶医盈亏平衡/三元和谐等理论（公开民族医学资料整理）"},
    "korean": {"cn": "朝医", "en": "Chao (Chinese Korean) medicine, Sasang constitutional medicine", "frameworks": ["taiyang", "shaoyang", "taiyin", "shaoyin"],
               "aliases": {"太阳人": "taiyang", "少阳人": "shaoyang", "太阴人": "taiyin", "少阴人": "shaoyin"},
               "source": "朝医四象人论（《东医寿世保元》；吉林省地方标准 DB22/T 2747.1-2017 术语）"},
    "kazakh": {"cn": "哈萨克医", "en": "Kazakh medicine", "frameworks": ["six_yuan", "tian_yuan", "di_yuan", "ming_yuan", "an_yuan", "han_yuan", "re_yuan"],
               "aliases": {"六元": "six_yuan", "天元": "tian_yuan", "地元": "di_yuan", "明元": "ming_yuan",
                           "暗元": "an_yuan", "寒元": "han_yuan", "热元": "re_yuan"},
               "source": "哈萨克医六元学说（《哈萨克医典》；中国民族文化资源网）"},
    "other": {"cn": "其他（预留）", "en": "Other (reserved)", "frameworks": [], "aliases": {}},
}

MAPPING_TYPES = {"equivalent", "partial", "analogous", "unmapped"}
CONFIDENCE = {"high", "medium", "low"}
MAPPING_STATUS = {"mapped", "partial", "unmapped"}

# TCM 的寒热虚实等字段**只属于中医**，不得填进民族医 theoretical_framework（E2）
TCM_FRAMEWORK_WORDS = {"寒", "热", "虚", "实", "寒热", "虚实", "表里", "阴阳", "气血", "气滞", "血瘀", "气虚", "阳虚", "阴虚"}


def framework_terms(system: str, extra: Dict[str, List[str]] | None = None) -> List[str]:
    base = list(SYSTEMS.get(system, {}).get("frameworks", []))  # type: ignore[arg-type]
    if extra and system in extra:
        base += list(extra[system])
    return base


def normalize_framework(system: str, value) -> List[str]:
    """把字段值（|、,、空格分隔）规范成框架术语列表；中文别称映射为拉丁/英文键。"""
    import re
    if value is None:
        return []
    raw = [x for x in re.split(r"[|｜,，;；/\s]+", str(value).strip()) if x]
    al = dict(SYSTEMS.get(system, {}).get("aliases", {}))  # type: ignore[arg-type]
    return [al.get(x, al.get(x.lower(), x.lower())) for x in raw]


def system_cn(system: str) -> str:
    return str(SYSTEMS.get(system, {}).get("cn", system))
