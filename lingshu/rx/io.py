"""处方文件鲁棒读取层（v0.19）。

真实世界的处方导出并不总是「干净的长表」：
- CSV 可能是 UTF-8 BOM / GBK，前面带标题行、空行、重复表头、合计/备注行；
- Excel 可能第一张 sheet 是「说明」，数据在第二张；表头前可能有一两行标题；
- 常见格式还有「一行一首方 + 处方组成字符串」（黄芪30g、当归10g…）；
- 中文列名写法不统一（方名/处方名称/方剂名称；药名/药物/药味；炮制/炮制规格…）。

本模块只负责把文件读成「带表头的 DataFrame」，并提供列名识别、组成字符串拆分、
炮制合并、剂量数字提取等共享工具；具体成药名/剂量由 `core.load_formulas` 与
`normalize.read_prescription_input` 完成，保证两条入口行为一致。
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd

# --------------------------------------------------------------------------- #
# 列名
# --------------------------------------------------------------------------- #
FIELD_ALIASES: Dict[str, set] = {
    "id": {"formula_id", "prescription_id", "prescriptionid", "处方编号", "方剂编号",
           "编号", "序号", "id", "no", "no.", "处方号", "病案号", "门诊号"},
    "name": {"formula_name", "prescription_name", "prescriptionname", "处方名称",
             "方剂名称", "方名", "处方名", "方剂名", "名称", "方剂", "处方"},
    "herb": {"herb", "herb_name", "herbname", "herbs", "药名", "药物", "药味",
             "药物名称", "中药", "中药名", "药材", "药材名", "单味药", "药",
             "drug", "drug_name", "drugname", "medicine", "medicine_name",
             "药品", "药品名", "药品名称", "处方药品", "处方药", "医嘱药品",
             "中药材", "中药饮片", "饮片", "药味名称"},
    "composition": {"composition", "处方组成", "药物组成", "药味组成", "方药组成",
                    "中药组成", "处方内容", "处方药物", "方药", "组成", "药物组成及剂量",
                    "中药处方", "药方", "处方成分", "方剂组成", "处方药味", "药味及剂量",
                    "处方药味组成", "处方药品使用情况", "药品使用情况", "处方用药情况",
                    "用药情况", "处方药品明细", "处方药品"},
    "dose": {"dose", "剂量", "用量", "克数", "单剂量", "每次量", "剂量(g)",
             "剂量（g）", "剂量g", "单次剂量", "单剂剂量", "药量", "每味剂量"},
    "unit": {"unit", "单位", "计量单位"},
    "processing": {"processing", "炮制", "炮制规格", "炮制方法", "制法", "炮制工艺"},
    "role": {"role", "君臣佐使", "角色", "方中作用", "作用"},
    "source_book": {"source_book", "出处", "典籍", "来源", "source", "方剂出处", "方源"},
    "source_edition": {"source_edition", "版本"},
    "notes": {"notes", "note", "备注", "说明"},
}

_META_WORDS = (
    "日期", "时间", "科室", "患者", "姓名", "性别", "年龄", "诊断", "证型", "主治",
    "功效", "用法", "服法", "煎法", "剂数", "金额", "价格", "费用", "医师", "医生",
    "备注", "说明", "住院号", "门诊号", "病案号", "电话", "地址", "床位", "病历号",
    "性别", "民族", "职业", "过敏", "主诉", "现病史", "既往史", "处方日期", "开方",
    "问题", "分析", "点评", "合理", "药师", "审核", "调配", "核对", "发药",
    "处方是否", "味数", "费别", "基本药物", "毒性", "贵重", "处方科室", "处方医生",
)

# 这些值如果出现在「药名」列里，说明读到了重复表头或脚注，应跳过
_HEADER_WORDS = {w for s in FIELD_ALIASES.values() for w in s} | {
    "方名", "处方名称", "处方编号", "药名", "药物", "药味", "剂量", "单位",
}
_JUNK_NAME_RE = re.compile(
    r"^(?:合计|小计|总计|平均|共计|合计[:：].*|小计[:：].*|总计[:：].*|"
    r"注[:：].*|备注[:：].*|说明[:：].*|数据来源.*|.*仅供参考.*)$"
)


def _norm_header(x) -> str:
    if x is None:
        return ""
    try:
        if isinstance(x, float) and pd.isna(x):
            return ""
    except Exception:
        pass
    s = unicodedata.normalize("NFKC", str(x)).replace("\u3000", " ").strip()
    s = re.sub(r"\s+", "", s)
    return s.lower()


def match_field(header) -> Optional[str]:
    """把列名归到标准字段；识别不了返回 None。"""
    h = _norm_header(header)
    if not h or h.startswith("unnamed") or h in ("nan", "none", "null"):
        return None
    for field in ("id", "name", "herb", "composition", "dose", "unit",
                  "processing", "role", "source_book", "source_edition", "notes"):
        if h in FIELD_ALIASES[field]:
            return field
    # 宽松匹配（列名带括号/后缀，例如「剂量（克）」「炮制规格」「药名原文」）
    if h.startswith("剂量") or h.startswith("用量") or h in ("克数",):
        return "dose"
    if "组成" in h or h in ("方药", "中药处方", "处方内容", "处方药物"):
        return "composition"
    if "药名" in h or "药物名称" in h or h in ("中药名", "药材名", "药味"):
        return "herb"
    if "炮制" in h or h == "制法":
        return "processing"
    if "出处" in h or h in ("方源", "来源"):
        return "source_book"
    if h in ("方名", "处方名", "方剂名", "名称"):
        return "name"
    if h.startswith("编号") or h in ("序号", "id", "no."):
        return "id"
    return None


def is_meta_header(header) -> bool:
    h = _norm_header(header)
    if not h or h.startswith("unnamed"):
        return False
    if match_field(header) is not None:
        return False
    return any(w in h for w in _META_WORDS)


def is_herb_like_header(header) -> bool:
    """判断一个表头是否像「药材名列头」（用于宽表表头识别与表头行打分）。"""
    h = _norm_header(header)
    if not h or match_field(header) is not None or is_meta_header(header):
        return False
    if not re.search(r"[\u4e00-\u9fff]", h):
        return False
    if len(h) > 10:
        return False
    # 带 ASCII 数字/字母/标点的通常是数据单元格（如 黄芪30g）或占位表头（药1）
    if re.search(r"[0-9A-Za-z,，、;；:：()（）/\-]", h):
        return False
    if any(w in h for w in ("汤", "方", "煎剂", "加减")):
        return False
    return True


def classify_columns(columns: Sequence) -> Dict[str, object]:
    """标准字段 → 实际列名。"""
    mapping: Dict[str, object] = {}
    for c in columns:
        f = match_field(c)
        if f and f not in mapping:
            mapping[f] = c
    return mapping


def _looks_like_composition(v) -> bool:
    txt = cell_text(v)
    if not txt:
        return False
    toks = split_composition(txt)
    if len(toks) >= 2:
        return True
    if len(toks) == 1 and toks[0][1]:
        return True
    return False


def classify_table(df: pd.DataFrame) -> Dict[str, object]:
    """列名归类 + 内容启发式修正。

    典型场景：文件只有一列叫「处方」或「中药处方」，每行是一首方的组成字符串；
    仅凭列名容易把「处方」当成方名列，这里结合单元格内容改判为组成列。
    """
    cm = classify_columns(df.columns)
    if "herb" in cm or "composition" in cm:
        return cm
    cols = list(df.columns)
    # 单列「处方」：内容像组成字符串 → 组成列，方名自动编号
    if len(cols) == 1 and match_field(cols[0]) in ("name", "composition", None):
        col = cols[0]
        sample = [v for v in df[col].tolist() if not _is_empty(v)][:20]
        if sample and sum(1 for v in sample if _looks_like_composition(v)) >= max(1, len(sample) // 2):
            if cm.get("name") == col:
                cm.pop("name", None)
            if cm.get("composition") == col:
                cm.pop("composition", None)
            cm["composition"] = col
        return cm
    # 有多列：如果已有方名列 + 另一列内容像组成字符串（如 方名 + 处方）
    for c in cols:
        if c in (cm.get("id"), cm.get("name")):
            continue
        if match_field(c) not in ("name", "composition", None):
            continue
        if is_meta_header(c):
            continue
        sample = [v for v in df[c].tolist() if not _is_empty(v)][:20]
        if not sample:
            continue
        # 多列时只把「多数单元格包含 ≥2 味药」的未知列判为组成字符串列，
        # 避免把宽表占位药列（药1/药2，每个单元格只有一味药）误判。
        multi = sum(1 for v in sample if len(split_composition(cell_text(v))) >= 2)
        if multi >= max(1, len(sample) // 2):
            cm["composition"] = c
            if cm.get("name") == c:
                cm.pop("name", None)
            break
    return cm


# --------------------------------------------------------------------------- #
# 炮制 / 煎服注记
# --------------------------------------------------------------------------- #
DECOCTION_NOTES = ("先煎", "后下", "包煎", "另煎", "烊化", "冲服", "泡服", "煎汤代水",
                   "打碎", "研末", "布包", "去渣", "兑服", "久煎", "文火", "武火", "单煎",
                   "同煎", "后入")
_PROC_TOKENS = {
    "炙", "蜜炙", "酒炙", "醋炙", "盐炙", "姜炙", "炒", "清炒", "麸炒", "土炒", "米炒",
    "砂炒", "蛤粉炒", "滑石粉炒", "蜜麸炒", "焦", "煅", "制", "醋", "酒", "盐", "姜",
    "蜜", "蒸", "煮", "燀", "生", "熟", "炭", "鲜", "法", "清", "酒蒸", "酒炖", "醋蒸",
    "酒洗", "姜汁", "萸", "砂",
}
_PROC_CHARS = "炙炒焦煅制醋盐酒姜蜜法清生熟炭燀蒸煮萸"


def is_decoction_note(text: object) -> bool:
    s = str(text or "").strip()
    if not s:
        return False
    return any(n in s for n in DECOCTION_NOTES)


def is_processing_token(text: object) -> bool:
    s = str(text or "").strip()
    if not s or len(s) > 4:
        return False
    if is_decoction_note(s):
        return False
    if s in _PROC_TOKENS:
        return True
    if any(w in s for w in ("煎", "服", "洗", "法", "用", "加")):
        return False
    return any(ch in _PROC_CHARS for ch in s)


def combine_processing(herb: str, proc: object) -> str:
    """把炮制列与药名合并（甘草 + 炙 → 炙甘草）；煎服注记/非法内容不合并。"""
    h = str(herb or "").strip()
    p = str(proc or "").strip()
    if not h or not p or p.lower() == "nan":
        return h
    if is_decoction_note(p) or not is_processing_token(p):
        return h
    if h.startswith(p):
        return h
    return p + h


# --------------------------------------------------------------------------- #
# 数字与剂量
# --------------------------------------------------------------------------- #
_DOSE_UNITS = r"(?:g|G|克|mg|MG|kg|KG|μg|ug|微克|毫克|千克|毫升|ml|mL|ML|枚|片|条|只|粒|钱|两|分|斤|袋|包|丸|锭|朵|茎|叶|根|支|个|对|升|L)"
_NUM = r"\d+(?:\.\d+)?"
_RANGE = rf"{_NUM}(?:\s*[-~～—至]\s*{_NUM})?"
_NUM_DOSE_RE = re.compile(rf"^\s*(?P<dose>{_RANGE})\s*(?P<unit>{_DOSE_UNITS})?\s*$")
_EMBEDDED_DOSE_RE = re.compile(rf"(?P<dose>{_RANGE})\s*(?P<unit>{_DOSE_UNITS})?$")


def parse_dose_amount(text: object, unit_col: object = "") -> Tuple[Optional[float], str]:
    """解析单元格剂量为 (数值_克, 原单位)。

    - 支持 "30"、"30g"、"30 g"、"30克"、"500mg"、"3枚"、"10-15g"；
    - 计量单位列 `unit_col` 在文本自身没有单位时补足；
    - 区间剂量不取中值、返回 None（不编造单一剂量）；
    - 非克单位（枚/片/两/钱…）不换算为克、返回 (None, 原单位)。
    """
    if text is None:
        return None, ""
    try:
        if isinstance(text, float) and pd.isna(text):
            return None, ""
    except Exception:
        pass
    s = unicodedata.normalize("NFKC", str(text)).replace("\u3000", " ").strip()
    if not s or s.lower() == "nan":
        return None, ""
    m = _NUM_DOSE_RE.match(s)
    unit = ""
    if m:
        dose_txt = m.group("dose")
        unit = (m.group("unit") or "").strip()
        rest = s[m.end():].strip()
        if rest:
            return None, ""
    else:
        m2 = _EMBEDDED_DOSE_RE.search(s)
        if not m2:
            return None, ""
        dose_txt = m2.group("dose")
        unit = (m2.group("unit") or "").strip()
        # 前面残留汉字（例如把药名误放进剂量列）则放弃
        if s[:m2.start()].strip():
            return None, ""
    ucol = str(unit_col or "").strip()
    if ucol.lower() == "nan":
        ucol = ""
    if not unit and ucol:
        unit = ucol
    if re.search(r"[-~～—至]", dose_txt):
        return None, unit
    try:
        val = float(re.sub(r"\s+", "", dose_txt))
    except ValueError:
        return None, unit
    un = unicodedata.normalize("NFKC", unit).lower()
    if un in ("", "g", "克"):
        return val, unit
    if un in ("mg", "毫克"):
        return val / 1000.0, unit
    if un in ("kg", "千克"):
        return val * 1000.0, unit
    if un in ("ug", "μg", "微克"):
        return val / 1e6, unit
    # 非质量单位或未知单位：不换算
    return None, unit or ucol


def extract_dose_number(text: object) -> Optional[float]:
    """宽表剂量单元格 → 数值（用于表格里只写数字或 "30g"/"3枚" 的情况）。"""
    if text is None:
        return None
    try:
        if isinstance(text, float) and pd.isna(text):
            return None
    except Exception:
        pass
    s = unicodedata.normalize("NFKC", str(text)).replace("\u3000", " ").strip()
    if not s or s.lower() == "nan":
        return None
    if re.search(r"[-~～—至]", s):
        return None
    # 纯数字或 数字+任意常见单位（含片/枚/两等；宽表剂量统计沿用数值、不做克换算）
    m = re.match(rf"^\s*(?P<d>{_NUM})\s*(?:{_DOSE_UNITS})?\s*$", s)
    if m:
        try:
            return float(m.group("d"))
        except ValueError:
            return None
    m2 = re.match(r"^\s*(\d+(?:\.\d+)?)\s*$", s)
    return float(m2.group(1)) if m2 else None


def is_dose_only_cell(text: object) -> bool:
    """单元格是不是「只有剂量」（30 / 30g / 3枚 / 10-15g）。"""
    if text is None:
        return False
    try:
        if isinstance(text, float) and pd.isna(text):
            return False
    except Exception:
        pass
    s = unicodedata.normalize("NFKC", str(text)).replace("\u3000", " ").strip()
    if not s:
        return False
    return bool(_NUM_DOSE_RE.match(s))


# --------------------------------------------------------------------------- #
# 组成字符串拆分
# --------------------------------------------------------------------------- #
_COMPOSITION_STOPWORDS = {
    "水煎服", "水煎", "煎服", "每日", "一日", "日一剂", "分服", "温服", "饭后", "饭前",
    "早晚", "睡前", "加减", "随症加减", "方", "剂", "服", "水煎温服", "水煎服，每日1剂",
}
_INSTRUCTION_SPLIT_RE = re.compile(
    r"(?:水煎服|水煎温服|水煎|煎服|每日\s*\d*\s*剂?|一日\s*\d*\s*剂?|日一剂|"
    r"分\s*\d+\s*次|温服|饭后|饭前|早晚|睡前|冲服|另煎|烊化)"
)
_COMPOSITION_TOKEN_RE = re.compile(
    r"(?P<name>[\u4e00-\u9fff·]{1,12})\s*"
    r"(?P<dose>" + _RANGE + r"(?:\s*" + _DOSE_UNITS + r")?)?"
)
_PROCESSING_PAREN_RE = re.compile(
    r"([\u4e00-\u9fff]{1,10})[（(]([^（）()]{1,6})[）)]"
)


def _preprocess_composition(text: str) -> str:
    s = text.replace("\u3000", " ").strip()
    if not s:
        return ""
    # 去掉煎服注记括号（先煎/后下/包煎…）与括号内剂量保留数值
    def _paren(m):
        base, inner = m.group(1), m.group(2).strip()
        if is_decoction_note(inner):
            return base
        if is_processing_token(inner):
            return inner + base
        if re.fullmatch(rf"{_RANGE}\s*{_DOSE_UNITS}?", inner):
            return base + inner
        return base
    # 去掉括号内的煎服注记（薄荷3g（后下）→ 薄荷3g）
    s = re.sub(
        r"[（(][^（）()]*(?:" + "|".join(DECOCTION_NOTES) + r")[^（）()]*[）)]",
        "", s)
    # 剂量后括号写炮制：甘草6g（炙）→ 炙甘草6g
    def _dose_then_proc(m):
        base, dose, inner = m.group(1), m.group(2), m.group(3).strip()
        if is_processing_token(inner):
            return inner + base + dose
        return base + dose
    s = re.sub(
        r"([\u4e00-\u9fff]{1,10})(\s*" + _RANGE + r"\s*" + _DOSE_UNITS + r"?)[（(]([^（）()]{1,4})[）)]",
        _dose_then_proc, s)
    s = _PROCESSING_PAREN_RE.sub(_paren, s)
    # 截断服用说明
    m = _INSTRUCTION_SPLIT_RE.search(s)
    if m and m.start() > 0:
        s = s[:m.start()]
    return s


def split_composition(text: object) -> List[Tuple[str, str]]:
    """把「黄芪30g、当归10g、川芎6g」拆成 [(药名, 剂量原文), …]。

    支持顿号/逗号/分号/空格/斜杠分隔、连写（黄芪30g当归10g）、括号炮制或煎服注记、
    带单位剂量（g/mg/克/枚/片/两…）与带范围剂量；没有剂量时返回空字符串。
    无法识别的煎服说明词会被跳过。
    """
    if text is None:
        return []
    try:
        if isinstance(text, float) and pd.isna(text):
            return []
    except Exception:
        pass
    raw = unicodedata.normalize("NFKC", str(text)).replace("\u3000", " ").strip()
    if not raw or raw.lower() == "nan":
        return []
    s = _preprocess_composition(raw)
    out: List[Tuple[str, str]] = []
    for m in _COMPOSITION_TOKEN_RE.finditer(s):
        name = (m.group("name") or "").strip()
        # 医院处方导出常见「XX配方颗粒」「XX免煎颗粒」「XX中药饮片」等剂型后缀：
        # 仅去掉剂型后缀，保留炮制前缀（盐知母、麸炒苍术、燀桃仁等）与「甘草片」等药名。
        name = re.sub(r"(?:中药)?(?:配方|免煎)?(?:颗粒剂?|饮片)$", "", name).strip()
        if not name or len(name) < 2 or name in _COMPOSITION_STOPWORDS or any(n == name for n in DECOCTION_NOTES):
            continue
        # 纯语气/用法说明词过滤（如 蜈蚣3条(炒，研磨分次服) 被拆出的「炒」「研磨分次服」）
        if any(w in name for w in ("水煎服", "煎服", "研磨", "分次", "每日", "一日", "分服", "温服",
                                   "空腹", "饭前", "饭后", "冲服", "先煎", "后下", "包煎")):
            continue
        dose = re.sub(r"\s+", "", (m.group("dose") or ""))
        out.append((name, dose))
    return out


# --------------------------------------------------------------------------- #
# 表格自动读取：编码 / 分隔符 / 表头行 / 多工作表
# --------------------------------------------------------------------------- #
def _is_empty(v) -> bool:
    if v is None:
        return True
    try:
        if isinstance(v, float) and pd.isna(v):
            return True
    except Exception:
        pass
    return str(v).strip() == "" or str(v).strip().lower() == "nan"


def header_score(cells: Sequence) -> float:
    raw = list(cells)
    nonempty = [i for i, v in enumerate(raw) if not _is_empty(v)]
    if len(nonempty) < 2:
        return 0.0
    score = 0.0
    fields = [match_field(v) for v in raw if not _is_empty(v)]
    for f in set(fields):
        if f is not None:
            score += 2.0
    # 第 2 列起像药名的列头（第一列表头可能为空或「方名/序号」）
    herb_like = sum(1 for i, v in enumerate(raw) if i > 0 and is_herb_like_header(v))
    # 占位药列（药1/药2…）也算宽表表头线索
    slots = sum(1 for i, v in enumerate(raw) if i > 0 and re.match(
        r"^(?:药|药物|药味|herb|drug)\d+$", _norm_header(v)))
    if herb_like or slots:
        score += 0.5 * min(herb_like + slots, 10)
    first_val = next((str(raw[i]).strip() for i in range(len(raw)) if not _is_empty(raw[i])), "")
    if raw and not _is_empty(raw[0]) and match_field(raw[0]) in ("name", "id", "herb", "composition"):
        score += 0.5
    return score


def find_header_row(raw: pd.DataFrame) -> Optional[int]:
    best_i, best_s = None, 0.0
    for i in range(min(len(raw), 40)):
        s = header_score(raw.iloc[i].tolist())
        if s > best_s:
            best_i, best_s = i, s
    return best_i if best_s >= 1.0 else None


def _unique_columns(cells: Sequence) -> List[str]:
    cols: List[str] = []
    seen: Dict[str, int] = {}
    for j, c in enumerate(cells):
        name = "" if _is_empty(c) else str(c).replace("\u3000", " ").strip()
        if not name:
            name = f"列{j + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 1
        cols.append(name)
    return cols


def _frame_from_header(raw: pd.DataFrame, hdr: int) -> pd.DataFrame:
    raw = raw.reset_index(drop=True)
    cols = _unique_columns(raw.iloc[hdr].tolist())
    df = raw.iloc[hdr + 1:].copy().reset_index(drop=True)
    df.columns = cols
    # 丢掉全空行/全空列
    df = df.dropna(how="all").reset_index(drop=True)
    keep = [c for c in df.columns if not df[c].apply(_is_empty).all()]
    df = df[keep]
    return df


def _read_csv_raw(p: Path) -> pd.DataFrame:
    last = None
    for enc in ("utf-8-sig", "gbk", "gb18030", "utf-8"):
        for sep in (None, ",", "\t", ";"):
            try:
                raw = pd.read_csv(p, header=None, sep=sep, engine="python",
                                  encoding=enc, dtype=object)
                if raw is None or raw.empty:
                    continue
                return raw
            except (UnicodeDecodeError, LookupError) as e:
                last = e
                break
            except Exception as e:  # ParserError 等：换分隔符
                last = e
                continue
    raise ValueError(f"无法读取 CSV（尝试 utf-8/gbk/gb18030 等编码与分隔符均失败）：{p} {last}")


def _read_excel_raw(p: Path) -> List[Tuple[str, pd.DataFrame]]:
    try:
        xl = pd.ExcelFile(p)
    except Exception as exc:
        hint = ""
        if p.suffix.lower() == ".xls":
            hint = "（旧版 .xls 需要 xlrd；请在 Excel/WPS 中另存为 .xlsx 后重试）"
        raise ValueError(f"无法读取 Excel 文件 {p}：{exc}{hint}") from exc
    out: List[Tuple[str, pd.DataFrame]] = []
    for sheet in xl.sheet_names:
        try:
            raw = pd.read_excel(xl, sheet_name=sheet, header=None, dtype=object)
        except Exception:
            continue
        if raw is None or raw.empty:
            continue
        out.append((str(sheet), raw))
    return out


def read_table_auto(path: str | Path) -> pd.DataFrame:
    """自动识别表头行与工作表，读取处方表为 DataFrame（列名已归位）。"""
    p = Path(path).expanduser()
    if not p.exists():
        raise FileNotFoundError(f"找不到处方文件：{p}")
    suffix = p.suffix.lower()
    if suffix in (".xlsx", ".xls", ".xlsm"):
        sheets = _read_excel_raw(p)
        if not sheets:
            raise ValueError(f"Excel 文件为空或没有可读工作表：{p}")
        best = None
        best_rank = -1.0
        best_hdr = None
        for sheet, raw in sheets:
            hdr = find_header_row(raw)
            if hdr is None:
                continue
            n_rows = len(raw) - hdr - 1
            if n_rows <= 0:
                continue
            score = header_score(raw.iloc[hdr].tolist()) + min(n_rows, 500) * 0.001
            if score > best_rank:
                best, best_rank, best_hdr = (sheet, raw), score, hdr
        if best is None:
            # 没有识别到表头：退回第一张非空表 header=0（保持旧行为）
            sheet, raw = sheets[0]
            return _frame_from_header(raw, 0)
        sheet, raw = best
        return _frame_from_header(raw, best_hdr)
    raw = _read_csv_raw(p)
    raw = raw.dropna(how="all").reset_index(drop=True)
    if raw.empty:
        raise ValueError(f"处方文件为空：{p}")
    hdr = find_header_row(raw)
    if hdr is None:
        # 旧行为：默认第一行是表头
        return _frame_from_header(raw, 0)
    if hdr >= len(raw) - 1:
        raise ValueError(f"处方文件只有表头、没有数据行：{p}")
    return _frame_from_header(raw, hdr)


def is_junk_formula_name(name: object) -> bool:
    s = str(name or "").strip()
    if not s or s.lower() == "nan":
        return True
    if s in _HEADER_WORDS:
        return True
    if _JUNK_NAME_RE.match(s):
        return True
    return False


def is_header_value(v: object) -> bool:
    s = str(v or "").strip()
    return s in _HEADER_WORDS


def clean_id(v: object) -> str:
    if _is_empty(v):
        return ""
    if isinstance(v, float) and float(v).is_integer():
        return str(int(v))
    s = str(v).strip()
    if re.fullmatch(r"\d+\.0", s):
        return s[:-2]
    return s


def cell_text(v: object) -> str:
    if _is_empty(v):
        return ""
    return str(v).replace("\u3000", " ").strip()