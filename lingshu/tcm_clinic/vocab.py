"""受控词表与同义/近义规则（全部显式列出，可改可查）。

说明：舌脉词表按中医诊断学通行 28 脉与常见舌象收录；功效/治法近义对应为教学层面
的常见对应关系，属于【待核实】条目（见 docs/中医术语标准登记.md），发表前须由作者核对。
"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

# 28 脉（含常见复合写法）
PULSE_VOCAB: List[str] = [
    "浮", "沉", "迟", "数", "虚", "实", "弦", "滑", "涩", "细", "弱", "紧", "濡", "洪",
    "结", "代", "促", "微", "缓", "长", "短", "芤", "革", "牢", "动", "疾", "伏", "细数",
    "弦滑", "弦细", "沉细", "沉弦", "滑数", "细涩", "濡缓", "浮紧", "沉紧", "弦数",
]
PULSE_POSITION = {"浮", "中", "沉"}
PULSE_RATE = {"迟", "数", "平", "缓"}
PULSE_STRENGTH = {"虚", "实", "平"}

TONGUE_BODY_VOCAB: List[str] = [
    "淡", "淡红", "红", "绛", "紫", "紫暗", "青紫", "淡白", "胖大", "瘦薄", "齿痕", "裂纹",
    "瘀点", "瘀斑", "老", "嫩", "淡暗", "暗红",
]
TONGUE_COATING_VOCAB: List[str] = [
    "薄", "薄白", "白", "白腻", "黄", "黄腻", "黄燥", "黄厚", "白厚", "腻", "厚腻", "少苔",
    "无苔", "剥脱", "剥苔", "灰黑", "灰", "黑", "燥", "润", "少津", "滑", "白滑", "白厚腻",
    "黄厚腻", "白腻微黄", "薄黄",
]

# 治法/功效近义组：同组视为等价或近义
SYNONYM_GROUPS: List[List[str]] = [
    ["益气", "补气", "益气健脾", "补脾益气"],
    ["健脾", "补脾", "益脾", "健脾益气"],
    ["养血", "补血", "养血补血"],
    ["活血", "行血", "活血化瘀", "活血祛瘀", "活血通络"],
    ["化瘀", "祛瘀", "化瘀通络", "活血化瘀"],
    ["清热", "清火", "泻火", "清热泻火", "清热泄火"],
    ["解毒", "清热解毒"],
    ["利湿", "渗湿", "利水渗湿", "利水", "祛湿", "化湿", "燥湿", "除湿", "清热利湿", "清热化湿"],
    ["通络", "通经", "通痹", "舒筋活络", "通络止痛"],
    ["止痛", "止疼"],
    ["散寒", "祛寒", "温中散寒", "温经散寒"],
    ["祛风", "祛风湿", "祛风除湿"],
    ["滋阴", "养阴", "补阴", "滋养肝肾", "滋补肝肾", "补肝肾"],
    ["温阳", "助阳", "温补脾肾", "温补肾阳", "补阳"],
    ["疏肝", "疏肝理气", "疏肝解郁", "行气解郁"],
    ["行气", "理气", "行气活血"],
    ["化痰", "消痰"],
    ["泻下", "通便", "润肠通便", "润肠"],
    ["补益肝肾", "补肝肾", "滋补肝肾"],
    ["泻火", "清热泻火"],
    ["消肿", "散结", "消肿散结"],
    ["凉血", "清热凉血"],
    ["安神", "宁心", "养心安神"],
    ["益精", "填精", "益精填髓"],
    ["生津", "养阴生津"],
    ["明目", "清肝明目"],
    ["强筋骨", "补肝肾强筋骨"],
    ["固表", "固表止汗"],
    ["降逆", "降逆止呕"],
]

# 治法常用的前缀/连接词（拆分时去掉）
_PREFIXES = ("清热", "益气", "疏肝", "活血", "温补", "滋补", "养血", "补气", "解毒", "祛风", "散寒", "利水", "利湿")


def split_terms(value) -> List[str]:
    """把 'a|b、c' 或列表拆成词条列表。"""
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        raw = list(value)
    else:
        raw = re.split(r"[|｜、,，;；/]+", str(value))
    return [str(x).strip() for x in raw if str(x).strip()]


def _clean_tongue_token(tok: str, kind: str) -> str:
    t = tok.strip()
    for p in ("舌质", "舌苔", "舌", "苔"):
        if kind == "body" and p == "苔":
            continue
        if kind == "coating" and p in ("舌质", "舌"):
            continue
        if t.startswith(p):
            t = t[len(p):]
    return t.strip() or tok.strip()


def check_tongue(body: str, coating: str) -> Tuple[bool, List[str]]:
    """返回 (是否合规, 违规 token)。空值不视为违规。"""
    bad: List[str] = []
    for tok in split_terms(body):
        c = _clean_tongue_token(tok, "body")
        if c not in TONGUE_BODY_VOCAB and tok not in TONGUE_BODY_VOCAB and not any(c.endswith(v) for v in TONGUE_BODY_VOCAB):
            bad.append(tok)
    for tok in split_terms(coating):
        c = _clean_tongue_token(tok, "coating")
        if c not in TONGUE_COATING_VOCAB and tok not in TONGUE_COATING_VOCAB and not any(c.endswith(v) for v in TONGUE_COATING_VOCAB):
            bad.append(tok)
    return (len(bad) == 0), bad


def check_pulse(position: str, rate: str, strength: str, shape: str) -> Tuple[bool, List[str]]:
    bad: List[str] = []
    for val, allowed, name in ((position, PULSE_POSITION, "position"), (rate, PULSE_RATE, "rate"),
                               (strength, PULSE_STRENGTH, "strength")):
        for tok in split_terms(val):
            if tok not in allowed:
                bad.append(f"{name}:{tok}")
    for tok in split_terms(shape):
        if tok not in PULSE_VOCAB:
            bad.append(f"shape:{tok}")
    return (len(bad) == 0), bad


def pulse_tokens(position: str, rate: str, strength: str, shape: str) -> List[str]:
    out: List[str] = []
    for val in (position, rate, strength, shape):
        out.extend(split_terms(val))
    return out


def synonym_group_index() -> Dict[str, int]:
    idx: Dict[str, int] = {}
    for i, grp in enumerate(SYNONYM_GROUPS):
        for term in grp:
            idx.setdefault(term, i)
    return idx


def term_related(a: str, b: str) -> Tuple[str, str]:
    """判断两个功效/治法术语的关系。返回 (关系, 依据)，关系 ∈ {direct, partial, none}。

    - direct：完全相同，或在同一近义组内；
    - partial：一方包含另一方的核心词（如『清热』vs『清热泻火』），或共享 ≥2 字的核心语素；
    - none：无对应。
    """
    a, b = str(a).strip(), str(b).strip()
    if not a or not b:
        return "none", ""
    if a == b:
        return "direct", "完全一致"
    idx = synonym_group_index()
    if a in idx and a in idx and b in idx and idx[a] == idx[b]:
        return "direct", f"近义组 {idx[a]}({a}↔{b})：教学整理对应关系，待核实"
    # 组内成员互为包含（如 益气 ↔ 益气健脾）
    for grp in SYNONYM_GROUPS:
        if a in grp and b in grp:
            return "direct", f"近义组内成员（{a}↔{b}）：教学整理对应关系，待核实"
    if a in b or b in a:
        core = a if a in b else b
        return "partial", f"包含关系：『{core}』是『{b if core == a else a}』的组成部分（上下位/复合关系）"
    shared = [ch for ch in set(a) & set(b) if "\u4e00" <= ch <= "\u9fff"]
    if len(shared) >= 2:
        return "partial", f"共享语素：{''.join(sorted(shared))}（字面重叠，非术语等价）"
    return "none", ""
