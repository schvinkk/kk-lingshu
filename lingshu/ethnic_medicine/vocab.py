"""民族医药受控词表：支持体系、理论框架字段、映射类型、置信度。

词表来源见 docs/民族医药术语标准登记.md；每条内置框架只放“该体系公认的核心理论关键词”，
**均按【待核实】对待**（不得声称已对齐现行标准）；允许用户用 `--framework-vocab 文件.csv`
追加受控框架字段（列：system, term, label）。

v0.36.0 新增体系（依据公开教学/政府/标准资料整理，来源见 docs/民族医药术语标准登记.md）：
  miao（苗医·两纲五经/冷病热病）、zhuang（壮医·阴阳为本/三气同步/三道两路/毒虚致病）、
  yao（瑶医·盈亏平衡/三元和谐/症同疾异）、korean（朝医·四象人）、kazakh（哈萨克医·六元）。

v0.41.0 新增体系（均有公开标准/专著/政府或行业资料出处，仍标【待核实】）：
  yi（彝医·一元/二气/五行/六路/毒邪，T/CMAM Y3—2021）、tujia（土家医·三元学说/气血精/毒气，T/CMAM T19-2018）、
  dong（侗医·五位一体/六性六味）、she（畲医·六神/疳积/痧症，《中国畲族医药学》）。

v0.43.0 新增体系：
  hui（回医·真一/元气/七行四元三子/四性四液）、li（黎医·风毒火淤沙、麦滋囵、骨伤疗法）。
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
    "yi": {"cn": "彝医", "en": "Yi medicine",
           "frameworks": ["one_yuan", "two_qi", "five_elements", "six_paths", "toxin"],
           "aliases": {"一元": "one_yuan", "二气": "two_qi", "清气": "two_qi", "浊气": "two_qi",
                       "五行": "five_elements", "六路": "six_paths", "二气六路": "six_paths", "毒邪": "toxin", "毒": "toxin"},
           "source": "彝医基础理论核心“一元、二气、五行、六路、毒邪理论”；二气六路（中国民族医药协会团体标准 T/CMAM Y3—2021《彝医药名词术语》）【待核实】"},
    "tujia": {"cn": "土家医", "en": "Tujia medicine",
              "frameworks": ["three_yuan", "qi_xue_jing", "toxin_qi", "cold_heat"],
              "aliases": {"三元": "three_yuan", "上元": "three_yuan", "中元": "three_yuan", "下元": "three_yuan",
                          "气血精": "qi_xue_jing", "内三元": "qi_xue_jing", "毒气": "toxin_qi", "冷热失衡": "cold_heat"},
              "source": "土家医“三元学说”（上元脑心肺/中元胃肠肝/下元肾膀胱生殖）与毒气学说；《土家医药名词术语》T/CMAM T19-2018、吉首大学学报综述【待核实】"},
    "dong": {"cn": "侗医", "en": "Dong medicine",
             "frameworks": ["five_in_one", "qi_water", "six_natures", "six_flavors", "cold_heat"],
             "aliases": {"五位一体": "five_in_one", "气水": "qi_water", "六性": "six_natures", "六味": "six_flavors",
                         "冷病": "cold_heat", "热病": "cold_heat"},
             "source": "侗医天、地、气、水、人五位一体；六性（热凉收散退补）六味（酸涩苦辣香淡甜）；中国民族文化资源库/《中国侗药学》（注意文献另有“七气/三性六味”分歧）【待核实】"},
    "she": {"cn": "畲医", "en": "She medicine",
            "frameworks": ["six_shen", "ganji", "sha"],
            "aliases": {"六神": "six_shen", "心神": "six_shen", "肝神": "six_shen", "肺神": "six_shen", "脾神": "six_shen",
                        "肾神": "six_shen", "胆神": "six_shen", "疳积": "ganji", "痧症": "sha", "痧": "sha"},
            "source": "畲医三大理论：六神学说、疳积理论、痧症理论；《中国畲族医药学》（雷后兴、李水福，中国中医药出版社 2007）【待核实】"},
    "hui": {"cn": "回医", "en": "Hui medicine (Chinese Muslim medicine)",
            "frameworks": ["zhen_yi", "yuan_qi", "seven_elements", "four_humors"],
            "aliases": {"真一": "zhen_yi", "元气": "yuan_qi", "七行": "seven_elements", "四元": "seven_elements",
                        "三子": "seven_elements", "四液": "four_humors", "四性": "four_humors"},
            "source": "回医“真一七行论”：真一—元气—阴阳—四元（气火水土）三子（金木活）—四性四液；中国民族文化资源网《回医:真一七行论》、《上海中医药杂志》七行学说对比论文【待核实】"},
    "li": {"cn": "黎医", "en": "Li medicine",
           "frameworks": ["wind", "toxin", "fire", "stasis", "sha", "maizilun", "bone_setting"],
           "aliases": {"风": "wind", "毒": "toxin", "火": "fire", "淤": "stasis", "瘀": "stasis", "沙": "sha", "痧": "sha",
                       "麦滋囵": "maizilun", "骨伤": "bone_setting"},
           "source": "黎医骨伤科“风、毒、火、淤、沙”与“麦滋囵”理论（《基于数据挖掘浅析海南黎族骨伤科用药特点》，维普）；海南省旅文厅“黎族医药（骨伤疗法）”省级非遗条目【待核实】"},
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
