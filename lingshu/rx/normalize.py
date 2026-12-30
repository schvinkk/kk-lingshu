"""处方输入与术语标准化层（v0.12）。

以《中国药典》/《中药学》通行正名为目标，做四层可审计处理：
1. 字符清洗：全半角、空白、括号煎服注记、繁简/常见异体字；保留原文字符位置（raw_span）。
2. 别名归并：别名表 `lingshu/data/herb_aliases_cn.csv`（可追加自定义表）→ 正名；歧义名（如"芍药"）
   不自动选择，标 ambiguous 交人工确认。
3. 炮制规格归一：药名归正名，但炮制规格单独保存在 processing 列，**不丢失炮制信息**
   （如 炙甘草 → 甘草 + 炙；法半夏 → 半夏 + 法）。
4. 配伍禁忌/马兜铃酸拦截：命中十八反/十九畏或马兜铃酸风险药材整方标 blocked，
   在 `rx run --normalize-terms` 中**不进入分析**，并生成审计单。

剂量：只对无歧义单位（g/mg/kg/μg）换算；两/钱/分需显式给 --liang-grams；枚/片/条等
非计量单位、区间剂量保留原文不换算（状态标记 unconverted_*），**不静默换算、不取中值**。
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_ALIASES = DATA_DIR / "herb_aliases_cn.csv"
PROPS_PATH = DATA_DIR / "herb_properties_cn.csv"

# 常见繁体/异体字 → 简体（单字 1:1 映射，不改变字符位置）
_T2S_PAIRS = (
    "黃黄 耆芪 朮术 薑姜 蔘参 藥药 蘆芦 連连 翹翘 銀银 貝贝 殼壳 陳陈 鬱郁 棗枣 當当 歸归 "
    "雞鸡 麥麦 門门 遠远 龍龙 蠣蛎 蓮莲 蘇苏 葉叶 荊荆 風风 獨独 續续 斷断 澤泽 瀉泻 豬猪 "
    "車车 錢钱 兩两 龜龟 鱉鳖 鱗鳞 鮮鲜 鶴鹤 蘚藓 蔞蒌 樓楼 樸朴 蒼苍 蟬蝉 蛻蜕 蠶蚕 梔栀 "
    "乾干 於于 蔥葱 蠍蝎 蟲虫 鼈鳖 決决 齒齿 誌志 鉤钩 顆颗 飲饮 劑剂 複复 醫医 國国 廣广 "
    "漢汉 術术 與与 為为 來来 時时 間间 說说 對对 開开 關关 個个 問问 題题"
)
_T2S: Dict[str, str] = {pair[0]: pair[1] for pair in _T2S_PAIRS.split() if len(pair) == 2}

DECOCTION_NOTES = ("先煎", "后下", "包煎", "另煎", "烊化", "冲服", "泡服", "煎汤代水", "打碎",
                   "研末", "布包", "去渣", "兑服", "久煎", "文火", "武火", "单煎", "同煎", "后入")

# 歧义名：必须人工确认，不自动归并
AMBIGUOUS: Dict[str, List[str]] = {
    "芍药": ["白芍", "赤芍"], "芍": ["白芍", "赤芍"], "术": ["白术", "苍术"],
    "沙参": ["北沙参", "南沙参"], "二地": ["生地黄", "熟地黄"], "二冬": ["天冬", "麦冬"],
    "花粉": ["天花粉"], "姜": ["生姜", "干姜"], "麻仁": ["火麻仁", "火麻仁"],
    "生地熟地": ["生地黄", "熟地黄"],
}

# 常见炮制前缀（按长度降序；仅当"前缀 + 已知正名"时拆出 processing）
_PROC_PREFIX = sorted(
    ["麸炒", "土炒", "米炒", "砂炒", "蛤粉炒", "滑石粉炒", "竹沥", "蜜麸炒", "酒炙", "醋炙", "盐炙",
     "姜炙", "蜜炒", "蜜炙", "酒蒸", "酒炖", "醋蒸", "清", "法", "姜", "蜜", "炙", "酒", "醋", "盐",
     "煅", "制", "蒸", "煮", "燀", "炒", "焦", "炭", "生", "鲜", "熟", "烫", "萸"],
    key=len, reverse=True,
)

# --------------------------------------------------------------------------- #
# 十八反 / 十九畏 / 马兜铃酸
# 依据：2020 版《中国药典》一部【注意】项、北京市药监局《中药用药禁忌》附录 III、
# 深圳市地方标准 DB4403/T 142—2021《中药饮片处方审核规范》附录 C；
# 马兜铃酸：国家药监局国药监注〔2003〕121 号、国食药监注〔2004〕379 号及马兜铃科药材名单。
# --------------------------------------------------------------------------- #
_EIGHTEEN = [
    ("十八反：乌头类反半夏/瓜蒌/贝母/白蔹/白及", {"川乌", "草乌", "附子"},
     {"半夏", "瓜蒌", "瓜蒌皮", "瓜蒌子", "天花粉", "川贝母", "浙贝母", "平贝母", "伊贝母",
      "湖北贝母", "白蔹", "白及"}),
    ("十八反：甘草反海藻/大戟/甘遂/芫花", {"甘草"},
     {"海藻", "京大戟", "红大戟", "大戟", "甘遂", "芫花"}),
    ("十八反：藜芦反诸参/细辛/芍药", {"藜芦"},
     {"人参", "党参", "苦参", "丹参", "玄参", "南沙参", "北沙参", "沙参", "细辛", "赤芍", "白芍"}),
]
_NINETEEN = [
    ("十九畏：硫黄畏朴硝/芒硝", {"硫黄"}, {"朴硝", "芒硝", "玄明粉"}),
    ("十九畏：水银畏砒霜", {"水银"}, {"砒霜", "信石"}),
    ("十九畏：狼毒畏密陀僧", {"狼毒"}, {"密陀僧"}),
    ("十九畏：巴豆畏牵牛子", {"巴豆"}, {"牵牛子"}),
    ("十九畏：丁香畏郁金", {"丁香"}, {"郁金"}),
    ("十九畏：牙硝/芒硝畏三棱", {"牙硝", "芒硝", "朴硝"}, {"三棱"}),
    ("十九畏：川乌/草乌畏犀角", {"川乌", "草乌"}, {"犀角", "广角"}),
    ("十九畏：人参畏五灵脂", {"人参"}, {"五灵脂"}),
    ("十九畏：官桂畏赤石脂", {"官桂", "肉桂", "桂枝"}, {"赤石脂"}),
]
# 马兜铃酸风险：已取消药用标准或明确含马兜铃酸的马兜铃科药材（整方阻断）
_AA_BLOCK = {"关木通", "广防己", "青木香", "马兜铃", "天仙藤", "寻骨风", "朱砂莲",
             "木防己", "淮通", "杜衡", "大青木香", "九月生", "汉防己"}
# 只警告不阻断（药典仍收载，但有马兜铃酸 I 限度要求）
_AA_WARN = {"细辛": "细辛仅用根及根茎，2020 药典 AA-I 不得过 0.001%；需中医师处方并控制剂量与煎煮时间"}
_OTHER_WARN = {"朱砂": "含硫化汞，不宜久服/过量", "雄黄": "含砷，不宜久服/过量",
               "附子": "含乌头碱类，须依法炮制并久煎", "半夏": "生半夏有毒，内服须炮制"}

_DOSE_UNITS = ("ug", "μg", "微克", "mg", "毫克", "g", "克", "kg", "千克", "ml", "mL", "毫升",
               "钱", "两", "分", "斤", "枚", "片", "条", "只", "粒", "个", "朵", "支", "袋", "包",
               "丸", "锭", "对", "升", "L")
_UNIT_NORM = {"克": "g", "毫克": "mg", "微克": "μg", "ug": "μg", "千克": "kg", "毫升": "ml",
              "ML": "ml", "mL": "ml", "l": "L"}
_NONSTD_UNITS = {"枚", "片", "条", "只", "粒", "个", "朵", "支", "袋", "包", "丸", "锭", "对"}
_DOSE_AT_END = re.compile(
    r"(?P<dose>\d+(?:\.\d+)?(?:\s*[-~～—至]\s*\d+(?:\.\d+)?)?)\s*"
    r"(?P<unit>" + "|".join(sorted(_DOSE_UNITS, key=len, reverse=True)) + r")?\s*[）)]?\s*$"
)
_PAREN = re.compile(r"[（(][^（）()]*[）)]")


# --------------------------------------------------------------------------- #
# 表加载
# --------------------------------------------------------------------------- #
def _load_known_canonicals() -> set:
    known = set()
    try:
        props = pd.read_csv(PROPS_PATH, dtype=str)
        if "herb" in props.columns:
            known |= set(props["herb"].dropna().astype(str).str.strip())
        elif "herb_cn" in props.columns:
            known |= set(props["herb_cn"].dropna().astype(str).str.strip())
    except Exception:
        pass
    known |= {"山茱萸", "首乌藤", "川乌", "草乌", "白蔹", "京大戟", "红大戟", "海藻", "芫花", "甘遂",
              "藜芦", "硫黄", "朴硝", "芒硝", "水银", "砒霜", "狼毒", "密陀僧", "巴豆", "牵牛子",
              "三棱", "犀角", "广角", "赤石脂", "官桂", "五灵脂", "瓜蒌皮", "瓜蒌子", "平贝母",
              "伊贝母", "湖北贝母", "玄明粉", "信石", "玄参", "苦参", "党参", "南沙参", "北沙参"}
    return known


def load_alias_table(path: Optional[str | Path] = None,
                     extra_path: Optional[str | Path] = None) -> Tuple[Dict[str, Tuple[str, str, str]], set]:
    """返回 ({alias: (canonical, kind, note)}, known_canonicals)。"""
    table: Dict[str, Tuple[str, str, str]] = {}
    for p in [Path(path) if path else DEFAULT_ALIASES, Path(extra_path) if extra_path else None]:
        if p is None:
            continue
        if not p.exists():
            if path and Path(path) == p:
                raise FileNotFoundError(f"找不到别名表：{p}")
            continue
        df = pd.read_csv(p, dtype=str).fillna("")
        cols = {c.strip().lower(): c for c in df.columns}
        if "alias" not in cols or "canonical" not in cols:
            raise ValueError(f"别名表需包含列 alias, canonical[, kind, note]：{p}")
        for _, r in df.iterrows():
            a = str(r[cols["alias"]]).strip()
            c = str(r[cols["canonical"]]).strip()
            if not a or not c:
                continue
            kind = str(r[cols["kind"]]).strip() if "kind" in cols else "alias"
            note = str(r[cols["note"]]).strip() if "note" in cols else ""
            if path and Path(path) == p and not extra_path:
                table[a] = (c, kind or "alias", note or "自定义别名表")
            elif extra_path and Path(extra_path) == p:
                table[a] = (c, kind or "alias", note or "自定义别名表")
            else:
                table[a] = (c, kind or "alias", note)
    return table, _load_known_canonicals()


def load_overrides(path: Optional[str | Path]) -> Dict[str, Tuple[str, str]]:
    """人工修正表：列 raw_herb 或 alias, canonical_herb 或 canonical, processing(可选)。"""
    if not path:
        return {}
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"找不到人工修正表：{p}")
    df = pd.read_csv(p, dtype=str).fillna("")
    cols = {c.strip().lower(): c for c in df.columns}
    a_col = cols.get("raw_herb") or cols.get("alias") or cols.get("原词")
    c_col = cols.get("canonical_herb") or cols.get("canonical") or cols.get("正名")
    if not a_col or not c_col:
        raise ValueError("人工修正表需含列 raw_herb, canonical_herb[, processing]")
    p_col = cols.get("processing") or cols.get("炮制")
    out = {}
    for _, r in df.iterrows():
        a, c = str(r[a_col]).strip(), str(r[c_col]).strip()
        if a and c:
            out[a] = (c, str(r[p_col]).strip() if p_col else "")
    return out


# --------------------------------------------------------------------------- #
# 清洗
# --------------------------------------------------------------------------- #
def _to_simplified_char(ch: str) -> str:
    return _T2S.get(ch, ch)


def clean_with_offsets(raw: str) -> Tuple[str, List[int], str]:
    """清洗药名（去空白/括号注记/全半角/常见繁体异体），返回 (cleaned, 原字符下标, 煎服注记)。"""
    notes: List[str] = []
    if raw is None:
        return "", [], ""
    s = str(raw)
    m_note = _PAREN.search(s)
    while m_note:
        inner = m_note.group(0)
        for n in DECOCTION_NOTES:
            if n in inner and n not in notes:
                notes.append(n)
        m_note = _PAREN.search(s, m_note.end())
    depth = 0
    chars: List[str] = []
    idxs: List[int] = []
    for i, ch in enumerate(s):
        if ch in "（(":
            depth += 1
            continue
        if ch in "）)":
            depth = max(0, depth - 1)
            continue
        if depth > 0:
            continue
        if ch.isspace() or ch in "*＊,，;；":
            continue
        ch2 = unicodedata.normalize("NFKC", ch)
        if not ch2:
            continue
        ch2 = _to_simplified_char(ch2[0])
        chars.append(ch2)
        idxs.append(i)
    return "".join(chars), idxs, "、".join(notes)


def _split_raw_herb_dose(raw: object) -> Tuple[str, str]:
    """把 "黄芪30g"、"当归（2两）" 拆成 (药名原文, 剂量原文)；没有剂量返回 ("原文", "")。"""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return "", ""
    s = str(raw).replace("\u3000", " ").strip()
    if not s:
        return "", ""
    m = _DOSE_AT_END.search(s)
    if m and m.start() > 0:
        name = s[:m.start()].strip()
        # 去掉包住剂量的左括号/空白
        name = re.sub(r"[\s（(]+$", "", name)
        if re.search(r"[\u4e00-\u9fffA-Za-z]", name):
            return name, m.group(0).strip().strip("）)").strip()
    return s, ""


def _parse_dose_text(txt: str) -> Tuple[Optional[float], Optional[float], str]:
    """解析剂量字符串 → (low, high, unit)；无剂量或无法解析返回 (None, None, "")。"""
    if not txt:
        return None, None, ""
    s = str(txt).replace("\u3000", " ").strip()
    m = _DOSE_AT_END.search(s)
    if not m:
        # 允许 "30"（无单位）
        m2 = re.match(r"^\s*(\d+(?:\.\d+)?(?:\s*[-~～—至]\s*\d+(?:\.\d+)?)?)\s*$", s)
        if not m2:
            return None, None, ""
        dose_txt, unit = m2.group(1), ""
    else:
        dose_txt, unit = m.group("dose"), (m.group("unit") or "")
    parts = re.split(r"[-~～—至]", dose_txt)
    try:
        low = float(parts[0].strip())
        high = float(parts[1].strip()) if len(parts) > 1 and parts[1].strip() else low
    except (ValueError, IndexError):
        return None, None, unit
    unit = unit.strip()
    unit = _UNIT_NORM.get(unit, unit.lower() if unit.lower() in ("g", "mg", "kg", "ml", "ug") else unit)
    if unit == "ug":
        unit = "μg"
    return low, high, unit


def convert_dose(low: Optional[float], high: Optional[float], unit: str,
                 liang_grams: Optional[float] = None) -> Dict[str, object]:
    """剂量单位换算（不静默换算；返回 status/dose_g/换算说明）。"""
    if low is None:
        return {"dose_g": None, "dose_status": "missing", "dose_note": ""}
    is_range = high is not None and abs(high - low) > 1e-9
    if is_range:
        return {"dose_g": None, "dose_status": "range_not_converted",
                "dose_note": f"区间剂量 {low:g}–{high:g}{unit or ''}，未自动取中值"}
    u = unit or ""
    if u in ("", "g"):
        if u == "":
            return {"dose_g": float(low), "dose_status": "assumed_g",
                    "dose_note": "未注明单位，按 g 记录（已标注，需人工确认）"}
        return {"dose_g": float(low), "dose_status": "direct", "dose_note": ""}
    if u == "mg":
        return {"dose_g": float(low) / 1000.0, "dose_status": "converted", "dose_note": "1 mg = 0.001 g"}
    if u == "kg":
        return {"dose_g": float(low) * 1000.0, "dose_status": "converted", "dose_note": "1 kg = 1000 g"}
    if u == "μg":
        return {"dose_g": float(low) / 1e6, "dose_status": "converted", "dose_note": "1 μg = 1e-6 g"}
    if u in ("ml", "L"):
        return {"dose_g": None, "dose_status": "volume_not_converted",
                "dose_note": "体积单位不能直接换算为质量（需密度），保留原值"}
    if u in ("两", "钱", "分"):
        if liang_grams:
            factor = {"两": 1.0, "钱": 0.1, "分": 0.01}[u] * float(liang_grams)
            return {"dose_g": float(low) * factor, "dose_status": "converted",
                    "dose_note": f"按 1 两 = {liang_grams:g} g 折算（1 钱 = 1 两/10，1 分 = 1 两/100）"}
        return {"dose_g": None, "dose_status": "ambiguous_unit",
                "dose_note": f"“{u}”为古今/市制歧义单位，未换算；如确需换算请显式指定 --liang-grams"}
    if u == "斤":
        return {"dose_g": None, "dose_status": "ambiguous_unit",
                "dose_note": "“斤”古今差 10 两/16 两且非临床常用，未换算"}
    if u in _NONSTD_UNITS:
        return {"dose_g": None, "dose_status": "unconverted_nonstandard",
                "dose_note": f"非计量单位“{u}”，保留原文，未换算"}
    return {"dose_g": None, "dose_status": "unknown_unit", "dose_note": f"未知单位“{u}”，未换算"}


# --------------------------------------------------------------------------- #
# 单味药规范化
# --------------------------------------------------------------------------- #
def _processing_label(alias: str, canonical: str) -> str:
    if canonical and canonical in alias:
        i = alias.find(canonical)
        p = (alias[:i] + alias[i + len(canonical):]).strip()
        return p or "炮制"
    return alias


def normalize_herb(raw_cell: object, alias_map: Dict[str, Tuple[str, str, str]],
                   known: set, overrides: Optional[Dict[str, Tuple[str, str]]] = None,
                   raw_herb_override: Optional[str] = None,
                   raw_dose_override: Optional[str] = None) -> Dict[str, object]:
    """规范化单味药（药名 + 可选剂量原文），返回逐条审计所需的全部字段。"""
    raw_herb = str(raw_herb_override).strip() if raw_herb_override not in (None, "") else ""
    raw_dose = str(raw_dose_override).strip() if raw_dose_override not in (None, "") else ""
    if not raw_herb:
        raw_herb, dose_from_cell = _split_raw_herb_dose(raw_cell)
        if not raw_dose:
            raw_dose = dose_from_cell
    raw_cell_str = str(raw_cell) if raw_cell is not None else raw_herb
    cleaned, idxs, decoction_note = clean_with_offsets(raw_herb)
    span = f"{idxs[0]}-{idxs[-1] + 1}" if idxs else ""
    out = {
        "raw_cell": raw_cell_str, "raw_herb": raw_herb, "raw_span": span,
        "cleaned_herb": cleaned, "canonical_herb": cleaned, "processing": "",
        "match_type": "unmatched", "match_rule": "", "needs_review": True,
        "ambiguous_candidates": "", "decoction_note": decoction_note,
    }
    if not cleaned:
        out["match_type"] = "empty"
        return out
    # 人工修正优先
    if overrides and (raw_herb in overrides or cleaned in overrides):
        canon, proc = overrides.get(raw_herb) or overrides.get(cleaned)
        out.update({"canonical_herb": canon, "processing": proc, "match_type": "manual_override",
                    "match_rule": "人工修正表", "needs_review": False})
        return out
    # 1) 本身已是规范正名
    if cleaned in known and cleaned not in AMBIGUOUS:
        out.update({"canonical_herb": cleaned, "processing": "", "match_type": "exact",
                    "match_rule": "规范正名", "needs_review": False})
        return out
    # 2) 别名表（含炮制品映射）
    if cleaned in alias_map:
        canon, kind, note = alias_map[cleaned]
        proc = _processing_label(cleaned, canon) if kind == "processing" else ""
        out.update({"canonical_herb": canon, "processing": proc,
                    "match_type": "processing" if kind == "processing" else kind,
                    "match_rule": f"别名表[{kind}] {cleaned}→{canon}" + (f"；{note}" if note else ""),
                    "needs_review": False})
        return out
    # 3) 歧义名：不自动选择
    if cleaned in AMBIGUOUS:
        out.update({"canonical_herb": cleaned, "ambiguous_candidates": "|".join(AMBIGUOUS[cleaned]),
                    "match_type": "ambiguous", "match_rule": "歧义名，未自动归并",
                    "needs_review": True})
        return out
    # 4) 通用炮制前缀 + 已知正名：如 "蜜炒黄芪" → 黄芪 + 蜜炒
    for pref in _PROC_PREFIX:
        if cleaned.startswith(pref) and len(cleaned) > len(pref):
            rest = cleaned[len(pref):]
            if rest in known and rest not in AMBIGUOUS:
                out.update({"canonical_herb": rest, "processing": pref, "match_type": "processing",
                            "match_rule": f"炮制前缀[{pref}]+正名[{rest}]", "needs_review": False})
                return out
    # 5) 未匹配：保留清洗后原名，标 needs_review（不静默改名）
    out.update({"canonical_herb": cleaned, "match_type": "unmatched",
                "match_rule": "未收录于规范正名/别名表，保留原名", "needs_review": True})
    return out


# --------------------------------------------------------------------------- #
# 输入读取（支持契约长表、旧长表、宽表）
# --------------------------------------------------------------------------- #
def _read_table(p: Path) -> pd.DataFrame:
    if p.suffix.lower() in (".xlsx", ".xls", ".xlsm"):
        return pd.read_excel(p)
    last = None
    for enc in ("utf-8-sig", "gbk", "gb18030", "utf-8"):
        try:
            return pd.read_csv(p, sep=None, engine="python", encoding=enc)
        except (UnicodeDecodeError, LookupError) as e:
            last = e
    raise ValueError(f"无法读取 CSV（utf-8/gbk/gb18030 均失败）：{p} {last}")


def _header_herb_name(c: object) -> str:
    s = str(c).replace("\u3000", " ").strip()
    s = _PAREN.sub("", s)
    return re.sub(r"\s+", "", s)


def read_prescription_input(path: str | Path) -> pd.DataFrame:
    """统一读取为原始长表，至少含 formula_id, formula_name, raw_cell, raw_herb, raw_dose 等列。

    契约列：prescription_name, herb_name, dose, unit, processing, role, source_book,
    source_edition, notes；同时兼容旧长表（formula_id/formula_name/herb[/dose]）、
    组成字符串表（处方组成/药物组成/组成，一行一首方）与宽表。
    自动识别 Excel 多工作表、标题行前导、重复表头/合计行与中文列名。
    """
    from . import io as rxio

    p = Path(path).expanduser()
    if not p.exists():
        raise FileNotFoundError(f"找不到处方文件：{p}")
    df = rxio.read_table_auto(p)
    cm = rxio.classify_table(df)
    herb_col = cm.get("herb")
    comp_col = cm.get("composition")
    name_col = cm.get("name")
    id_col = cm.get("id")
    dose_col = cm.get("dose")
    unit_col = cm.get("unit")
    proc_col = cm.get("processing")
    role_col = cm.get("role")
    book_col = cm.get("source_book")
    ed_col = cm.get("source_edition")
    notes_col = cm.get("notes")

    rows: List[dict] = []
    id_counter = 0
    name_to_id: Dict[str, str] = {}
    last_fid = None

    def _resolve(r):
        nonlocal id_counter, last_fid
        fid = rxio.clean_id(r.get(id_col)) if id_col is not None else ""
        fname = rxio.cell_text(r.get(name_col)) if name_col is not None else ""
        if id_col is not None and rxio.is_header_value(fid):
            return None
        if name_col is not None and rxio.is_junk_formula_name(fname):
            return None
        if not fid:
            if fname:
                if fname not in name_to_id:
                    id_counter += 1
                    name_to_id[fname] = f"F{id_counter:03d}"
                fid = name_to_id[fname]
            else:
                id_counter += 1
                fid = f"F{id_counter:03d}"
        if not fname:
            fname = fid
        last_fid = fid
        return fid, fname

    def _common(r):
        proc = rxio.cell_text(r.get(proc_col)) if proc_col is not None else ""
        notes = rxio.cell_text(r.get(notes_col)) if notes_col is not None else ""
        if proc and rxio.is_decoction_note(proc):
            if proc not in notes:
                notes = (notes + "；" if notes else "") + proc
            proc = ""
        return {
            "processing_in": proc,
            "role": rxio.cell_text(r.get(role_col)) if role_col is not None else "",
            "source_book": rxio.cell_text(r.get(book_col)) if book_col is not None else "",
            "source_edition": rxio.cell_text(r.get(ed_col)) if ed_col is not None else "",
            "notes": notes,
        }

    def _dose_text(r) -> str:
        if dose_col is None:
            return ""
        d = rxio.cell_text(r.get(dose_col))
        if not d:
            return ""
        u = rxio.cell_text(r.get(unit_col)) if unit_col is not None else ""
        if u and re.fullmatch(r"\s*\d+(?:\.\d+)?(?:\s*[-~～—至]\s*\d+(?:\.\d+)?)?\s*", d):
            return d + u
        return d

    if herb_col is not None:
        # ---- 长表 / 输入契约 ----
        for _, r in df.iterrows():
            raw_cell = rxio.cell_text(r.get(herb_col))
            if not raw_cell or rxio.is_header_value(raw_cell):
                continue
            got = _resolve(r)
            if got is None:
                continue
            fid, fname = got
            rows.append({
                "formula_id": fid, "formula_name": fname,
                "raw_cell": raw_cell, "raw_herb": "", "raw_dose": _dose_text(r),
                **_common(r),
            })
    elif comp_col is not None:
        # ---- 组成字符串表：一行一首方，一列多味药 ----
        for _, r in df.iterrows():
            text = rxio.cell_text(r.get(comp_col))
            if not text or rxio.is_header_value(text):
                continue
            got = _resolve(r)
            if got is None:
                continue
            fid, fname = got
            toks = rxio.split_composition(text)
            if not toks:
                continue
            for hname, dose_txt in toks:
                if not hname or rxio.is_header_value(hname):
                    continue
                rows.append({
                    "formula_id": fid, "formula_name": fname,
                    "raw_cell": f"{hname}{dose_txt}" if dose_txt else hname,
                    "raw_herb": hname, "raw_dose": dose_txt,
                    **_common(r),
                })
    else:
        # ---- 宽表：每行一首方，列头为药名 ----
        cols = list(df.columns)
        if not cols:
            return pd.DataFrame(rows)
        if name_col is None and id_col is None:
            name_col = cols[0]
        skip = {c for c in (id_col, name_col) if c is not None}
        herb_cols = []
        for c in cols:
            if c in skip:
                continue
            f = rxio.match_field(c)
            if f is not None and f != "herb":
                continue
            if rxio.is_meta_header(c):
                continue
            herb_cols.append(c)
        for i, (_, r) in enumerate(df.iterrows(), start=1):
            fid = rxio.clean_id(r.get(id_col)) if id_col is not None else ""
            fname = rxio.cell_text(r.get(name_col)) if name_col is not None else ""
            if name_col is not None and rxio.is_junk_formula_name(fname):
                continue
            if id_col is not None and rxio.is_header_value(fid):
                continue
            if not fid:
                fid = f"F{i:03d}"
            if not fname:
                fname = fid
            for c in herb_cols:
                v = r.get(c)
                if rxio._is_empty(v):
                    continue
                txt = rxio.cell_text(v)
                hname_hdr = _header_herb_name(c)
                if rxio.is_dose_only_cell(txt):
                    if not hname_hdr:
                        continue
                    rows.append({
                        "formula_id": fid, "formula_name": fname,
                        "raw_cell": hname_hdr, "raw_herb": hname_hdr, "raw_dose": txt,
                        **_common(r),
                    })
                elif re.search(r"[\u4e00-\u9fff]", txt):
                    toks = rxio.split_composition(txt)
                    for hname, dose_txt in toks:
                        if not hname or rxio.is_header_value(hname):
                            continue
                        rows.append({
                            "formula_id": fid, "formula_name": fname,
                            "raw_cell": txt, "raw_herb": hname, "raw_dose": dose_txt,
                            **_common(r),
                        })
                else:
                    if not hname_hdr:
                        continue
                    rows.append({
                        "formula_id": fid, "formula_name": fname,
                        "raw_cell": hname_hdr, "raw_herb": hname_hdr, "raw_dose": txt,
                        **_common(r),
                    })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# 主流程：逐味规范化 + 整方禁忌判定
# --------------------------------------------------------------------------- #
def normalize_records(raw: pd.DataFrame, alias_path: Optional[str | Path] = None,
                      extra_alias_path: Optional[str | Path] = None,
                      overrides_path: Optional[str | Path] = None,
                      liang_grams: Optional[float] = None) -> Dict[str, object]:
    alias_map, known = load_alias_table(alias_path, extra_alias_path)
    overrides = load_overrides(overrides_path)
    records: List[dict] = []
    audit: List[dict] = []
    for i, r in raw.reset_index(drop=True).iterrows():
        row_id = f"R{i + 1:04d}"
        raw_cell = r.get("raw_cell", "")
        raw_herb_in = r.get("raw_herb", "")
        raw_dose_in = r.get("raw_dose", "")
        # 如果契约里 processing 单列给出，则尝试把 "炮制+药名" 组装后再规范化
        proc_in = str(r.get("processing_in", "") or "").strip()
        base_herb_in = raw_herb_in or str(raw_cell)
        # 炮制列与药名合并（甘草+炙→炙甘草）；煎服注记（后下/先煎）不并入药名
        from . import io as rxio
        raw_herb_for_norm = rxio.combine_processing(base_herb_in, proc_in) if proc_in else base_herb_in
        if proc_in and rxio.is_decoction_note(proc_in):
            proc_in = ""
        info = normalize_herb(raw_cell, alias_map, known, overrides,
                              raw_herb_override=raw_herb_for_norm if (raw_herb_in or proc_in) else None,
                              raw_dose_override=raw_dose_in if raw_dose_in else None)
        # 若 raw_dose 为空而 raw_cell 内带剂量，normalize_herb 已拆出；重新解析剂量原文
        _, dose_from_cell = _split_raw_herb_dose(raw_cell)
        dose_text = raw_dose_in or dose_from_cell
        low, high, unit = _parse_dose_text(dose_text)
        conv = convert_dose(low, high, unit, liang_grams=liang_grams)
        rec = {
            "row_id": row_id, "formula_id": str(r.get("formula_id", "")),
            "formula_name": str(r.get("formula_name", "")),
            **{k: info[k] for k in ("raw_cell", "raw_herb", "raw_span", "cleaned_herb", "canonical_herb",
                                     "processing", "match_type", "match_rule", "needs_review",
                                     "ambiguous_candidates", "decoction_note")},
            "raw_dose": dose_text, "dose_low": low, "dose_high": high, "unit": unit,
            "dose_g": conv["dose_g"], "dose_status": conv["dose_status"], "dose_note": conv["dose_note"],
            "role": str(r.get("role", "") or ""), "source_book": str(r.get("source_book", "") or ""),
            "source_edition": str(r.get("source_edition", "") or ""),
            "notes": str(r.get("notes", "") or ""),
        }
        rec["needs_review"] = bool(rec["needs_review"]) or str(rec["dose_status"]).startswith(
            ("ambiguous", "range", "unknown", "volume", "unconverted"))
        records.append(rec)
        if info["match_type"] != "exact":
            audit.append({"row_id": row_id, "formula_id": rec["formula_id"], "layer": "term",
                          "field": "herb", "from": info["raw_herb"], "to": info["canonical_herb"],
                          "detail": info["match_rule"], "processing": info["processing"],
                          "raw_span": info["raw_span"]})
        if dose_text:
            audit.append({"row_id": row_id, "formula_id": rec["formula_id"], "layer": "dose",
                          "field": "dose", "from": dose_text,
                          "to": ("" if rec["dose_g"] is None else f"{rec['dose_g']:g} g"),
                          "detail": rec["dose_status"] + (f"；{rec['dose_note']}" if rec["dose_note"] else ""),
                          "processing": "", "raw_span": ""})
    rec_df = pd.DataFrame(records)

    # ---- 整方禁忌判定 ----
    contra_rows: List[dict] = []
    warn_rows: List[dict] = []
    formula_ids = list(dict.fromkeys(rec_df["formula_id"].tolist())) if not rec_df.empty else []
    formula_status = {}
    for fid in formula_ids:
        sub = rec_df[rec_df["formula_id"] == fid]
        fname = str(sub["formula_name"].iloc[0])
        herbs = list(dict.fromkeys(sub["canonical_herb"].astype(str).tolist()))
        hset = set(herbs)
        hits: List[dict] = []
        for label, A, B in _EIGHTEEN:
            hitA, hitB = sorted(hset & A), sorted(hset & B)
            if hitA and hitB:
                hits.append({"formula_id": fid, "formula_name": fname, "rule_type": "EIGHTEEN_INCOMPATIBLE",
                             "rule_detail": label, "matched_herbs": " + ".join(hitA + hitB),
                             "action": "ROUTE_BLOCKED_CONTRAINDICATION"})
        for label, A, B in _NINETEEN:
            hitA, hitB = sorted(hset & A), sorted(hset & B)
            if hitA and hitB:
                hits.append({"formula_id": fid, "formula_name": fname, "rule_type": "NINETEEN_RESTRAINT",
                             "rule_detail": label, "matched_herbs": " + ".join(hitA + hitB),
                             "action": "ROUTE_BLOCKED_CONTRAINDICATION"})
        aa = sorted(hset & _AA_BLOCK)
        if aa:
            hits.append({"formula_id": fid, "formula_name": fname, "rule_type": "ARISTOLOCHIC_ACID",
                         "rule_detail": "含马兜铃酸风险药材（整方阻断）", "matched_herbs": "、".join(aa),
                         "action": "ROUTE_BLOCKED_CONTRAINDICATION"})
        # 仅警告项
        for h, msg in _AA_WARN.items():
            if h in hset:
                warn_rows.append({"formula_id": fid, "formula_name": fname, "warning_type": "AA_WARNING",
                                  "herb": h, "detail": msg})
        for h, msg in _OTHER_WARN.items():
            if h in hset:
                warn_rows.append({"formula_id": fid, "formula_name": fname, "warning_type": "TOXICITY_WARNING",
                                  "herb": h, "detail": msg})
        if hits:
            formula_status[fid] = "blocked"
            contra_rows.extend(hits)
        else:
            formula_status[fid] = "pass"
    rec_df["route_status"] = rec_df["formula_id"].map(formula_status).fillna("pass")
    contra_df = pd.DataFrame(contra_rows, columns=["formula_id", "formula_name", "rule_type", "rule_detail",
                                                    "matched_herbs", "action"])
    warn_df = pd.DataFrame(warn_rows, columns=["formula_id", "formula_name", "warning_type", "herb", "detail"])
    audit_df = pd.DataFrame(audit, columns=["row_id", "formula_id", "layer", "field", "from", "to",
                                             "detail", "processing", "raw_span"])
    return {"records": rec_df, "audit": audit_df, "contraindications": contra_df,
            "warnings": warn_df, "formula_status": formula_status}


def _status_counts(records: pd.DataFrame) -> Dict[str, int]:
    if records.empty:
        return {}
    return {str(k): int(v) for k, v in records["match_type"].value_counts().items()}


def _dose_counts(records: pd.DataFrame) -> Dict[str, int]:
    if records.empty:
        return {}
    return {str(k): int(v) for k, v in records["dose_status"].value_counts().items()}


def _write_report(out: Path, records: pd.DataFrame, audit: pd.DataFrame, contra: pd.DataFrame,
                  warn: pd.DataFrame, counts: dict) -> Path:
    lines = ["# 处方术语规范化与配伍禁忌审计报告", "",
             f"- 方剂数：{counts['n_formulas']}（放行 {counts['n_pass_formulas']}，阻断 {counts['n_blocked_formulas']}）",
             f"- 用药记录：{counts['n_records']}；规范正名/别名/炮制匹配："
             f"{counts['n_matched_records']}（{counts['match_rate']:.1%}）；待人工复核：{counts['n_needs_review']}",
             f"- 药名匹配类型：" + "、".join(f"{k} {v}" for k, v in _status_counts(records).items()),
             f"- 剂量状态：" + ("、".join(f"{k} {v}" for k, v in _dose_counts(records).items()) or "无剂量"),
             ""]
    if not contra.empty:
        lines += ["## 阻断方剂（ROUTE_BLOCKED_CONTRAINDICATION）", "",
                  "| 方剂 | 规则 | 依据 | 命中药物 |", "|---|---|---|---|"]
        for _, r in contra.iterrows():
            lines.append(f"| {r['formula_name']}（{r['formula_id']}） | {r['rule_type']} | {r['rule_detail']} | {r['matched_herbs']} |")
        lines += ["", "> 被阻断方剂不进入 `rx run --normalize-terms` 的后续分析；如临床确需使用（如经典反药同方），"
                      "请由医师双签字确认后，以人工修正/放行流程单独处理，本工具不自动放行。", ""]
    if not warn.empty:
        lines += ["## 安全警告（不阻断，但需复核）", ""]
        for _, r in warn.iterrows():
            lines.append(f"- {r['formula_name']}（{r['formula_id']}）：{r['herb']} — {r['detail']}")
        lines.append("")
    review = records[records["needs_review"].astype(bool)]
    if not review.empty:
        lines += ["## 待人工复核记录", "", "| 行号 | 方剂 | 原词 | 正名 | 类型 | 候选/说明 |", "|---|---|---|---|---|---|"]
        for _, r in review.head(200).iterrows():
            note = r["ambiguous_candidates"] or r["dose_note"] or r["match_rule"]
            lines.append(f"| {r['row_id']} | {r['formula_name']} | {r['raw_herb']} | {r['canonical_herb']} | "
                         f"{r['match_type']} | {note} |")
        if len(review) > 200:
            lines.append(f"| … | 其余 {len(review) - 200} 条见 normalized_records.csv | | | | |")
        lines.append("")
    unmatched = records[records["match_type"] == "unmatched"]["cleaned_herb"].value_counts()
    if len(unmatched):
        lines += ["## 未收录药名（按频次）", "", "、".join(f"{k}({v})" for k, v in unmatched.items()), ""]
    lines += ["## 方法与局限", "",
              "- 正名参照《中国药典》2020 一部与《中药学》教材通行名；别名表见 `lingshu/data/herb_aliases_cn.csv`，"
              "可追加自定义表（`--herb-aliases`）与人工修正表（`--overrides`）。",
              "- 炮制规格单独保存在 `processing` 列，不因归并正名而丢失（生熟异用不自动合并，如生地黄/熟地黄、生姜/干姜）。",
              "- 剂量仅换算无歧义单位；两/钱/分需显式 `--liang-grams`；枚/片/条等与区间剂量保留原文并标 unconverted，不静默换算。",
              "- 十八反/十九畏/马兜铃酸规则来自 2020 版《中国药典》一部【注意】项、北京市药监局《中药用药禁忌》、"
              "深圳市地方标准 DB4403/T 142—2021 附录 C 及国家药监局国食药监注〔2004〕379 号；"
              "**阻断只代表规则命中，不构成医疗建议，临床用药请以执业医师与药师审核为准**。",
              "- 本模块为规则+词表实现，不替代药师审方；未命中规则不等于绝对安全。"]
    p = out / "normalization_report.md"
    p.write_text("\n".join(lines) + "\n", "utf-8")
    return p


def normalize_file(input_path: str | Path, out_dir: str | Path,
                   alias_path: Optional[str | Path] = None,
                   extra_alias_path: Optional[str | Path] = None,
                   overrides_path: Optional[str | Path] = None,
                   liang_grams: Optional[float] = None) -> Dict[str, object]:
    """读取处方 → 规范化 → 写出审计表/分析输入/报告；返回统计与路径。"""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    raw = read_prescription_input(input_path)
    if raw.empty:
        raise ValueError(f"处方文件中没有解析到任何药味：{input_path}")
    res = normalize_records(raw, alias_path=alias_path, extra_alias_path=extra_alias_path,
                            overrides_path=overrides_path, liang_grams=liang_grams)
    records: pd.DataFrame = res["records"]
    audit: pd.DataFrame = res["audit"]
    contra: pd.DataFrame = res["contraindications"]
    warn: pd.DataFrame = res["warnings"]
    blocked = records[records["route_status"] == "blocked"]
    passed = records[records["route_status"] == "pass"].copy()

    records.to_csv(out / "normalized_records.csv", index=False, encoding="utf-8-sig")
    audit.to_csv(out / "normalization_audit.csv", index=False, encoding="utf-8-sig")
    contra.to_csv(out / "contraindication_audit.csv", index=False, encoding="utf-8-sig")
    warn.to_csv(out / "safety_warnings.csv", index=False, encoding="utf-8-sig")
    blocked.to_csv(out / "blocked_formulas.csv", index=False, encoding="utf-8-sig")

    # 分析输入：只放行 pass 的方剂；列兼容 rx.load_formulas
    analysis_cols = ["formula_id", "formula_name", "canonical_herb", "dose_g", "processing", "role",
                     "source_book", "source_edition", "notes"]
    analysis = passed[[c for c in analysis_cols if c in passed.columns]].copy()
    analysis = analysis.rename(columns={"canonical_herb": "herb", "dose_g": "dose"})
    analysis_path = out / "analysis_input.csv"
    analysis.to_csv(analysis_path, index=False, encoding="utf-8-sig")

    counts = {
        "n_formulas": int(records["formula_id"].nunique()),
        "n_records": int(len(records)),
        "n_pass_formulas": int(passed["formula_id"].nunique()),
        "n_blocked_formulas": int(blocked["formula_id"].nunique()) if not blocked.empty else 0,
        "n_matched_records": int((records["match_type"].isin(["exact", "alias", "variant", "processing",
                                                                 "manual_override"])).sum()),
        "match_rate": float((records["match_type"].isin(["exact", "alias", "variant", "processing",
                                                          "manual_override"])).mean()) if len(records) else 0.0,
        "n_needs_review": int(records["needs_review"].astype(bool).sum()),
        "n_unmatched": int((records["match_type"] == "unmatched").sum()),
        "n_ambiguous": int((records["match_type"] == "ambiguous").sum()),
        "n_dose_records": int((records["dose_status"] != "missing").sum()),
        "n_dose_converted": int((records["dose_status"].isin(["converted", "direct", "assumed_g"])).sum()),
        "n_contraindication_hits": int(len(contra)),
        "n_warnings": int(len(warn)),
    }
    (out / "normalization_summary.json").write_text(
        json.dumps(counts, ensure_ascii=False, indent=2), "utf-8")
    report = _write_report(out, records, audit, contra, warn, counts)
    return {"out": out, "records": records, "audit": audit, "contraindications": contra,
            "warnings": warn, "counts": counts, "analysis_path": analysis_path, "report": report}