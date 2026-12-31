"""民族医药受控词表：支持体系、理论框架字段、映射类型、置信度。

词表来源为教学/常识层面的整理，**均按【待核实】对待**（见 docs/民族医药术语标准登记.md）；
允许用户用 `--framework-vocab 文件.csv` 追加受控框架字段（列：system, term, label）。
"""

from __future__ import annotations

from typing import Dict, List

SYSTEMS: Dict[str, Dict[str, object]] = {
    "tibetan": {"cn": "藏医", "frameworks": ["rlung", "mkhris_pa", "bad_kan"], "aliases": {"隆": "rlung", "赤巴": "mkhris_pa", "培根": "bad_kan"}},
    "mongolian": {"cn": "蒙医", "frameworks": ["hey", "xila", "badagan"], "aliases": {"赫依": "hey", "希拉": "xila", "巴达干": "badagan"}},
    "uyghur": {"cn": "维医", "frameworks": ["mizaj", "hilit"], "aliases": {"密杂吉": "mizaj", "合力特": "hilit"}},
    "dai": {"cn": "傣医", "frameworks": ["wind", "fire", "water", "earth"], "aliases": {"风": "wind", "火": "fire", "水": "water", "土": "earth"}},
    "other": {"cn": "其他（预留）", "frameworks": [], "aliases": {}},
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
