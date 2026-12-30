"""中药处方分析（数据挖掘）：频次、药对/角药、关联规则、共现网络、聚类。

方法学对应中医药数据挖掘论文的通行五件套：
1. 药物频次统计（用药频率 = 出现次数 / 方剂数）
2. 高频药物 → 共现网络（复杂网络分析，度/介数中心性找核心药）
3. 关联规则（Apriori：支持度 / 置信度 / 提升度）
4. 聚类分析（Jaccard 距离 + 层次聚类，发现药组）
5. 性味归经统计（若数据包含属性列）
"""

from __future__ import annotations

import itertools
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd


# --------------------------------------------------------------------------- #
# 读取（兼容真实处方导出：长表/宽表、带剂量单元格、GBK 编码、中药炮制名）
# --------------------------------------------------------------------------- #
_CJK = re.compile(r"[\u4e00-\u9fff]")
_PAREN = re.compile(r"[（(][^（）()]*[）)]")
_DOSE_UNITS = r"(?:g|G|克|mg|MG|毫升|ml|mL|ML|枚|片|条|只|粒|钱|两|袋|包|丸|锭|朵|茎|叶|根)"
_DOSE_ONLY = re.compile(
    r"^\s*[（(]?\s*(\d+(?:\.\d+)?)\s*(?:[-~～—至]\s*\d+(?:\.\d+)?\s*)?"
    + _DOSE_UNITS + r"?\s*[）)]?\s*$"
)
_HERB_WITH_DOSE = re.compile(
    r"^(?P<name>[\u4e00-\u9fffA-Za-z·]{1,12})\s*[（(]?\s*(?P<dose>\d+(?:\.\d+)?)"
    r"(?:\s*[-~～—至]\s*\d+(?:\.\d+)?)?\s*" + _DOSE_UNITS + r"?\s*[）)]?$"
)
# 常见"炮制名 → 基原名"映射（仅在 --normalize-processing 时启用；生地黄/熟地黄等不同药材不合并）
PROCESSING_MAP = {
    "炒白术": "白术", "麸炒白术": "白术", "土炒白术": "白术", "焦白术": "白术",
    "炙甘草": "甘草", "蜜炙甘草": "甘草", "生甘草": "甘草",
    "炙黄芪": "黄芪", "蜜炙黄芪": "黄芪", "生黄芪": "黄芪",
    "炒山楂": "山楂", "焦山楂": "山楂", "炒神曲": "神曲", "焦神曲": "神曲",
    "炒酸枣仁": "酸枣仁", "炒枣仁": "酸枣仁", "枣仁": "酸枣仁",
    "炒麦芽": "麦芽", "炒谷芽": "谷芽", "炒莱菔子": "莱菔子",
    "酒当归": "当归", "酒炙当归": "当归", "全当归": "当归", "当归身": "当归",
    "醋柴胡": "柴胡", "醋香附": "香附", "醋延胡索": "延胡索", "醋元胡": "延胡索", "元胡": "延胡索",
    "煅牡蛎": "牡蛎", "煅龙骨": "龙骨", "煅赭石": "代赭石", "煅石膏": "石膏",
    "姜半夏": "半夏", "法半夏": "半夏", "清半夏": "半夏", "制半夏": "半夏", "半夏曲": "半夏",
    "制何首乌": "何首乌", "制首乌": "何首乌", "制附子": "附子", "淡附片": "附子", "炮附子": "附子",
    "酒白芍": "白芍", "炒白芍": "白芍", "焦栀子": "栀子", "炒栀子": "栀子",
    "盐杜仲": "杜仲", "盐知母": "知母", "盐黄柏": "黄柏", "酒黄芩": "黄芩",
    "炒黄连": "黄连", "姜黄连": "黄连", "酒黄连": "黄连", "萸黄连": "黄连",
    "炒桃仁": "桃仁", "燀桃仁": "桃仁", "炒杏仁": "杏仁", "苦杏仁": "杏仁", "燀杏仁": "杏仁",
    "炙远志": "远志", "蜜远志": "远志", "炒苍术": "苍术", "焦苍术": "苍术",
    "麸炒枳壳": "枳壳", "麸炒枳实": "枳实", "炒枳实": "枳实", "炒枳壳": "枳壳",
    "炒薏苡仁": "薏苡仁", "麸炒薏苡仁": "薏苡仁", "炒扁豆": "白扁豆", "炒白扁豆": "白扁豆",
    "炙黄芪片": "黄芪", "红参": "人参", "生晒参": "人参", "白参": "人参",
}
_GENERIC_HEADER = re.compile(r"^(药物|药|药味|药名|组成|处方|药物组成|方药|herb|herbs|drug|药物名称|中药|药材)?\s*[0-9一二三四五六七八九十]*$", re.I)


def _clean_herb_name(name: str) -> str:
    """去掉空白、括号注释（先煎/后下/包煎等）与末尾星号。"""
    s = str(name).replace("\u3000", " ").strip()
    s = _PAREN.sub("", s)
    s = re.sub(r"[\s*＊]+", "", s)
    return s


def parse_herb_cell(raw) -> Tuple[str, Optional[float]]:
    """把单元格解析为 (药名, 剂量_克)。支持 '黄芪30g'、'黄芪 30 g'、'黄芪（30g）'、'30g'、纯药名。"""
    if raw is None:
        return "", None
    txt = str(raw).replace("\u3000", " ").strip()
    if not txt or txt.lower() == "nan":
        return "", None
    # 括号里写炮制：甘草(炙)6g → 炙甘草6g（先煎/后下等煎服注记仍按括号剔除）
    m_proc = re.match(r"^(?P<base>[\u4e00-\u9fff]{1,10})\s*[（(](?P<inner>[^（）()]{1,4})[）)](?P<rest>.*)$", txt)
    if m_proc:
        try:
            from . import io as rxio
            inner = m_proc.group("inner").strip()
            if rxio.is_processing_token(inner):
                base = m_proc.group("base")
                txt = (base if base.startswith(inner) else inner + base) + m_proc.group("rest").strip()
        except Exception:
            pass
    m_dose = _DOSE_ONLY.match(txt)
    if m_dose and not _CJK.search(txt):
        # 纯数字/带单位（g/枚/片…），没有药名
        return "", None
    if m_dose and _CJK.search(txt):
        # 如 "30克" 或 "10枚"：无可识别药名
        return "", None
    for candidate in (txt, _PAREN.sub("", txt).strip()):
        m = _HERB_WITH_DOSE.match(candidate)
        if m and _CJK.search(m.group("name")):
            name = _clean_herb_name(m.group("name"))
            try:
                dose = float(m.group("dose"))
            except ValueError:
                dose = None
            return name, dose
    # 空格拆开的药名（如 "黄 芪 30g"）也尝试识别剂量
    compact = re.sub(r"\s+", "", txt)
    if compact != txt:
        for candidate in (compact, _PAREN.sub("", compact).strip()):
            m = _HERB_WITH_DOSE.match(candidate)
            if m and _CJK.search(m.group("name")):
                name = _clean_herb_name(m.group("name"))
                try:
                    return name, float(m.group("dose"))
                except ValueError:
                    return name, None
    # 没有剂量单位，但形如 "黄芪30"：只有当药名后跟数字且药名段是汉字时拆开
    m2 = re.match(r"^(?P<name>[\u4e00-\u9fff]{1,10})\s+(?P<dose>\d+(?:\.\d+)?)$", txt)
    if m2:
        return _clean_herb_name(m2.group("name")), float(m2.group("dose"))
    return _clean_herb_name(txt), None


def normalize_processing(name: str) -> str:
    """按 PROCESSING_MAP 把炮制品名归一到使用生品/原药材（可选功能）。"""
    return PROCESSING_MAP.get(name, name)


def _read_formula_table(p: Path) -> pd.DataFrame:
    if p.suffix.lower() in (".xlsx", ".xls", ".xlsm"):
        return pd.read_excel(p)
    last_err = None
    for enc in ("utf-8-sig", "gbk", "gb18030", "utf-8"):
        try:
            return pd.read_csv(p, sep=None, engine="python", encoding=enc)
        except (UnicodeDecodeError, LookupError) as e:  # 编码不对换下一个
            last_err = e
            continue
    raise ValueError(f"无法读取 CSV（尝试 utf-8/gbk/gb18030 均失败）：{p} {last_err}")


def load_formulas(path: str | Path, normalize: bool = False) -> pd.DataFrame:
    """读取方剂数据，统一成长表 (formula_id, formula_name, herb[, dose])。

    支持：
    * 输入契约长表：prescription_id, prescription_name, herb_name, dose, unit, processing…
    * 旧长表：formula_id, formula_name, herb（可选 dose/剂量/用量 列，药名可带剂量）
    * 组成字符串表：一行一首方，一列为「处方组成/药物组成/组成」等（如 黄芪30g、当归10g）
    * 宽表：每行一个方剂，每列一味药；单元格可为空、数字剂量或 "黄芪30g"

    自动处理：UTF-8/GBK 编码、Excel 多工作表与表头前标题行、重复表头/合计行、中文列名、
    药名后带剂量（黄芪30g、黄芪 30 g、黄芪（30g）、甘草(炙)6g）、括号煎服注释、炮制列合并。
    ``normalize=True`` 时再按 PROCESSING_MAP 合并炮制品名（炙甘草→甘草 等）。
    """
    from . import io as rxio

    p = Path(path).expanduser()
    if not p.exists():
        raise FileNotFoundError(f"找不到处方文件：{p}")
    tbl = rxio.read_table_auto(p)
    cm = rxio.classify_table(tbl)
    id_col, name_col = cm.get("id"), cm.get("name")
    herb_col, comp_col = cm.get("herb"), cm.get("composition")
    dose_col, unit_col, proc_col = cm.get("dose"), cm.get("unit"), cm.get("processing")

    rows: List[Dict] = []
    auto_i = 0
    name_to_id: Dict[str, str] = {}

    def _ids(r) -> Optional[Tuple[str, str]]:
        nonlocal auto_i
        fid = rxio.clean_id(r.get(id_col)) if id_col is not None else ""
        fname = rxio.cell_text(r.get(name_col)) if name_col is not None else ""
        if id_col is not None and io_is_junk(io=rxio, v=fid):
            return None
        if name_col is not None and rxio.is_junk_formula_name(fname):
            return None
        if not fid:
            if fname:
                if fname not in name_to_id:
                    auto_i += 1
                    name_to_id[fname] = f"F{auto_i:03d}"
                fid = name_to_id[fname]
            else:
                auto_i += 1
                fid = f"F{auto_i:03d}"
        if not fname:
            fname = fid
        return fid, fname

    def io_is_junk(io, v):
        return io.is_header_value(v)

    # ---- 长表（契约 / 旧长表） ----
    if herb_col is not None:
        for _, r in tbl.iterrows():
            raw_h = rxio.cell_text(r.get(herb_col))
            if not raw_h or rxio.is_header_value(raw_h):
                continue
            fid_fname = _ids(r)
            if fid_fname is None:
                continue
            fid, fname = fid_fname
            h, dose_from_cell = parse_herb_cell(raw_h)
            if dose_from_cell is not None and re.search(
                    r"\d+(?:\.\d+)?\s*(?:枚|片|条|只|粒|钱|两|袋|包|丸|锭|朵|茎|叶|根)", str(raw_h)):
                dose_from_cell = None
            if not h:
                continue
            if proc_col is not None:
                h = rxio.combine_processing(h, r.get(proc_col))
            dose = None
            if dose_col is not None and not rxio._is_empty(r.get(dose_col)):
                dose, _u = rxio.parse_dose_amount(r.get(dose_col),
                                                  r.get(unit_col) if unit_col is not None else "")
            if dose is None:
                dose = dose_from_cell
            if normalize:
                h = normalize_processing(h)
            rows.append({"formula_id": fid, "formula_name": fname, "herb": h, "dose": dose})
    # ---- 组成字符串表 ----
    elif comp_col is not None:
        for _, r in tbl.iterrows():
            text = rxio.cell_text(r.get(comp_col))
            if not text or rxio.is_header_value(text):
                continue
            fid_fname = _ids(r)
            if fid_fname is None:
                continue
            fid, fname = fid_fname
            for h, dose_txt in rxio.split_composition(text):
                if not h or rxio.is_header_value(h):
                    continue
                dose = None
                if dose_txt:
                    dose, _u = rxio.parse_dose_amount(dose_txt)
                if normalize:
                    h = normalize_processing(h)
                rows.append({"formula_id": fid, "formula_name": fname, "herb": h, "dose": dose})
    # ---- 宽表 ----
    else:
        cols = list(tbl.columns)
        if not cols:
            raise ValueError(f"处方文件没有可用列：{p}")
        # 没有显式方名列时把第一列当方名（兼容旧宽表）
        if name_col is None and id_col is None:
            name_col = cols[0]
        skip_cols = {c for c in (id_col, name_col) if c is not None}
        herb_cols = []
        for c in cols:
            if c in skip_cols:
                continue
            f = rxio.match_field(c)
            if f is not None and f != "herb":
                continue
            if rxio.is_meta_header(c):
                continue
            herb_cols.append(c)

        for i, (_, row) in enumerate(tbl.iterrows(), start=1):
            fid = rxio.clean_id(row.get(id_col)) if id_col is not None else ""
            fname = rxio.cell_text(row.get(name_col)) if name_col is not None else ""
            if name_col is not None and rxio.is_junk_formula_name(fname):
                continue
            if id_col is not None and rxio.is_header_value(fid):
                continue
            if not fid:
                fid = f"F{i:03d}"
            if not fname:
                fname = fid
            for c in herb_cols:
                v = row.get(c)
                if rxio._is_empty(v):
                    continue
                txt = rxio.cell_text(v)
                header_ok = rxio.is_herb_like_header(c) or rxio.match_field(c) == "herb"
                if rxio.is_dose_only_cell(txt):
                    # 列头是药名、单元格是剂量（30 / 30g / 3枚）
                    if not header_ok:
                        continue
                    h2 = _clean_herb_name(str(c))
                    if not h2:
                        continue
                    if normalize:
                        h2 = normalize_processing(h2)
                    rows.append({"formula_id": fid, "formula_name": fname, "herb": h2,
                                 "dose": rxio.extract_dose_number(txt)})
                elif _CJK.search(txt):
                    # 单元格里写了药名（可能带剂量，甚至是多个药）
                    toks = rxio.split_composition(txt)
                    if not toks:
                        h2, d2 = parse_herb_cell(txt)
                        toks = [(h2, "")] if h2 else []
                        if toks and d2 is not None:
                            rows.append({"formula_id": fid, "formula_name": fname,
                                         "herb": normalize_processing(h2) if normalize else h2,
                                         "dose": d2})
                            continue
                    for h2, dose_txt in toks:
                        if not h2 or rxio.is_header_value(h2):
                            continue
                        d2 = None
                        if dose_txt:
                            d2, _u = rxio.parse_dose_amount(dose_txt)
                            if d2 is None:
                                d2 = rxio.extract_dose_number(dose_txt)
                        if normalize:
                            h2 = normalize_processing(h2)
                        rows.append({"formula_id": fid, "formula_name": fname,
                                     "herb": h2, "dose": d2})
                else:
                    # 纯数字：列头是药名
                    if not header_ok:
                        continue
                    h2 = _clean_herb_name(str(c))
                    if not h2:
                        continue
                    if normalize:
                        h2 = normalize_processing(h2)
                    rows.append({"formula_id": fid, "formula_name": fname, "herb": h2,
                                 "dose": rxio.extract_dose_number(txt)})
        # 合并同一方重复药名（取最大剂量）
        if rows:
            tmp = pd.DataFrame(rows)
            agg = tmp.groupby(["formula_id", "formula_name", "herb"], as_index=False)["dose"].max()
            rows = agg.to_dict("records")

    out = pd.DataFrame(rows, columns=["formula_id", "formula_name", "herb", "dose"])
    out["herb"] = out["herb"].astype(str).str.strip()
    out = out[(out["herb"] != "") & (out["herb"].str.lower() != "nan")]
    out = out.drop_duplicates(subset=["formula_id", "herb"]).reset_index(drop=True)
    if out.empty:
        raise ValueError(f"没有解析出任何方剂-药物记录：{p}")
    # 没有任何剂量信息时去掉 dose 列，保持下游兼容
    if out["dose"].isna().all():
        out = out.drop(columns=["dose"])
    return out


def herb_dose_stats(df: pd.DataFrame) -> pd.DataFrame:
    """若表里有 dose 列，统计每味药的剂量（均值/中位数/最小/最大/样本数）。"""
    if "dose" not in df.columns:
        return pd.DataFrame()
    d = df.dropna(subset=["dose"]).copy()
    if d.empty:
        return pd.DataFrame()
    return (
        d.groupby("herb")["dose"]
        .agg(n="count", mean="mean", median="median", min="min", max="max")
        .reset_index()
        .sort_values(["mean", "n"], ascending=[False, False])
        .round(2)
    )


def transactions(df: pd.DataFrame) -> List[set]:
    return [set(g["herb"]) for _, g in df.groupby("formula_id")]


# --------------------------------------------------------------------------- #
# 频次
# --------------------------------------------------------------------------- #
def herb_frequency(df: pd.DataFrame, top: Optional[int] = None) -> pd.DataFrame:
    n_formula = df["formula_id"].nunique()
    vc = df["herb"].value_counts()
    out = pd.DataFrame({"herb": vc.index, "count": vc.values})
    out["freq"] = out["count"] / max(n_formula, 1)
    out = out.sort_values(["count", "herb"], ascending=[False, True]).reset_index(drop=True)
    out.insert(0, "rank", range(1, len(out) + 1))
    return out.head(top) if top else out


# --------------------------------------------------------------------------- #
# Apriori
# --------------------------------------------------------------------------- #
def _support_map(trans: List[set], itemsets: Iterable[frozenset]) -> Dict[frozenset, int]:
    return {s: sum(1 for t in trans if s <= t) for s in itemsets}


def apriori(
    trans: List[set],
    min_support: float = 0.1,
    max_len: int = 3,
) -> Dict[int, pd.DataFrame]:
    """频繁项集挖掘（逐层候选生成 + 子集剪枝）。返回 {长度: 频繁项集表}。"""
    n = len(trans)
    min_count = max(1, int(np.ceil(min_support * n)))
    items = sorted({i for t in trans for i in t})
    freq: Dict[int, pd.DataFrame] = {}

    counts = {frozenset([i]): sum(1 for t in trans if i in t) for i in items}
    current = {k: v for k, v in counts.items() if v >= min_count}
    freq[1] = _to_frame(current, n)
    k = 2
    while current and k <= max_len:
        prev = list(current.keys())
        candidates = set()
        for a, b in itertools.combinations(prev, 2):
            union = a | b
            if len(union) != k:
                continue
            if all(frozenset(sub) in current for sub in itertools.combinations(union, k - 1)):
                candidates.add(union)
        if not candidates:
            break
        cnt = _support_map(trans, candidates)
        current = {s: c for s, c in cnt.items() if c >= min_count}
        if current:
            freq[k] = _to_frame(current, n)
        k += 1
    return freq


def _to_frame(counts: Dict[frozenset, int], n: int) -> pd.DataFrame:
    cols = ["items", "size", "count", "support"]
    rows: List[dict] = []
    for s, c in counts.items():
        items = sorted(s)
        rows.append(
            {
                "items": "+".join(items),
                "size": len(items),
                "count": c,
                "support": c / n,
            }
        )
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(rows).sort_values(["count", "items"], ascending=[False, True]).reset_index(drop=True)
    return df


def association_rules(
    trans: List[set],
    min_support: float = 0.1,
    min_confidence: float = 0.5,
    min_lift: float = 1.0,
    max_len: int = 3,
) -> pd.DataFrame:
    """由频繁项集生成规则（单后件），并计算支持度/置信度/提升度。

    为方便调用，trans 既可以是"事务列表"，也可以直接传长表 DataFrame。
    """
    if isinstance(trans, pd.DataFrame):
        trans = transactions(trans)
    n = len(trans)
    if n == 0:
        return pd.DataFrame(columns=["antecedent", "consequent", "support", "confidence", "lift", "count"])
    freq = apriori(trans, min_support=min_support, max_len=max_len)
    if not freq:
        return pd.DataFrame(columns=["antecedent", "consequent", "support", "confidence", "lift", "count"])
    supp = {}
    for k, df in freq.items():
        for _, r in df.iterrows():
            supp[frozenset(r["items"].split("+"))] = r["count"]

    rows = []
    for k in range(2, max_len + 1):
        if k not in freq:
            continue
        for _, r in freq[k].iterrows():
            items = frozenset(r["items"].split("+"))
            for cons in items:
                ante = items - {cons}
                c_cnt = supp.get(ante, 0)
                if c_cnt == 0:
                    continue
                conf = r["count"] / c_cnt
                lift = conf / (supp[frozenset([cons])] / n) if supp.get(frozenset([cons])) else np.nan
                if conf >= min_confidence and (np.isnan(lift) or lift >= min_lift):
                    rows.append(
                        {
                            "antecedent": "+".join(sorted(ante)),
                            "consequent": cons,
                            "support": r["support"],
                            "confidence": conf,
                            "lift": lift,
                            "count": int(r["count"]),
                            "rule": f"{'+'.join(sorted(ante))} → {cons}",
                        }
                    )
    if not rows:
        return pd.DataFrame(columns=["antecedent", "consequent", "support", "confidence", "lift", "count", "rule"])
    return (
        pd.DataFrame(rows)
        .drop_duplicates(subset=["antecedent", "consequent"])
        .sort_values(["lift", "confidence"], ascending=False)
        .reset_index(drop=True)
    )


# --------------------------------------------------------------------------- #
# 共现网络
# --------------------------------------------------------------------------- #
def cooccurrence(
    df: pd.DataFrame,
    min_count: int = 2,
    top: int = 60,
) -> Tuple[pd.DataFrame, "object"]:
    """高频药物共现网络：返回 (边表, networkx.Graph)。"""
    import networkx as nx

    trans = transactions(df)
    freq = herb_frequency(df)
    keep = set(freq.head(top)["herb"])
    pair_counts: Dict[Tuple[str, str], int] = {}
    for t in trans:
        items = sorted(t & keep)
        for a, b in itertools.combinations(items, 2):
            pair_counts[(a, b)] = pair_counts.get((a, b), 0) + 1

    G = nx.Graph()
    for h, c in freq.set_index("herb")["count"].items():
        if h in keep:
            G.add_node(h, count=int(c))
    for (a, b), c in pair_counts.items():
        if c >= min_count:
            G.add_edge(a, b, weight=c, count=c)

    if G.number_of_edges():
        edges = pd.DataFrame(
            [
                {"source": u, "target": v, "count": d["count"], "weight": d["count"]}
                for u, v, d in G.edges(data=True)
            ]
        ).sort_values("count", ascending=False).reset_index(drop=True)
    else:
        edges = pd.DataFrame(columns=["source", "target", "count", "weight"])
    return edges, G


# --------------------------------------------------------------------------- #
# 聚类
# --------------------------------------------------------------------------- #
def cluster_herbs(
    df: pd.DataFrame,
    top: int = 40,
    method: str = "average",
    metric: str = "jaccard",
) -> Tuple[np.ndarray, List[str]]:
    """基于 Jaccard 距离的层次聚类（药物组合规律）。"""
    from scipy.cluster.hierarchy import linkage

    trans = transactions(df)
    freq = herb_frequency(df)
    herbs = freq.head(top)["herb"].tolist()
    herbs = [h for h in herbs if h]
    if len(herbs) < 3:
        raise ValueError("药物数量不足，无法聚类（至少 3 味高频药）")
    sets = {h: {i for i, t in enumerate(trans) if h in t} for h in herbs}
    n = len(herbs)
    dist = np.zeros((n, n))
    for i in range(n):
        for j in range(i + 1, n):
            a, b = sets[herbs[i]], sets[herbs[j]]
            inter, union = len(a & b), len(a | b)
            d = 1 - (inter / union if union else 0)
            dist[i, j] = dist[j, i] = d
    condensed = dist[np.triu_indices(n, k=1)]
    Z = linkage(condensed, method=method, metric="euclidean")
    return Z, herbs


# --------------------------------------------------------------------------- #
# 属性统计（性味归经）
# --------------------------------------------------------------------------- #
def _canonical_attr_names(h: str, alias_map: Optional[Dict] = None) -> List[str]:
    """属性表查找候选：原药名 → 炮制归原 → 别名表正名（用于 炙甘草→甘草 等）。"""
    out = [str(h)]
    try:
        p = normalize_processing(str(h))
        if p and p not in out:
            out.append(p)
    except Exception:
        pass
    if alias_map:
        for cand in list(out):
            if cand in alias_map:
                c = alias_map[cand][0]
                if c and c not in out:
                    out.append(c)
    return out


def _attr_lookup(attrs: pd.DataFrame, h: str, alias_map: Optional[Dict] = None):
    """返回属性行（按原药名、炮制原名、别名正名依次回退）；都找不到返回 None。"""
    for cand in _canonical_attr_names(h, alias_map):
        if cand in attrs.index:
            row = attrs.loc[cand]
            if isinstance(row, pd.DataFrame):
                row = row.iloc[0]
            return row
    return None


def _default_alias_map() -> Dict:
    try:
        from .normalize import load_alias_table
        am, _ = load_alias_table()
        return am
    except Exception:
        return {}


def attribute_stats(df: pd.DataFrame, herbs: pd.DataFrame) -> pd.DataFrame:
    """按高频药物的性味/归经/功效分类做分布统计。"""
    if herbs is None or herbs.empty:
        return pd.DataFrame()
    key = "herb_cn" if "herb_cn" in herbs.columns else "herb"
    attrs = herbs.drop_duplicates(key).set_index(key)
    alias_map = _default_alias_map()
    freq = herb_frequency(df)
    rows = []
    for _, r in freq.iterrows():
        h = r["herb"]
        row = _attr_lookup(attrs, h, alias_map)
        if row is None:
            continue
        for col, label in (("class_cn", "功效分类"), ("meridian", "归经"), ("properties", "性味")):
            if col in attrs.columns and isinstance(row.get(col), str):
                for v in str(row.get(col)).replace("，", ",").replace("、", ",").split(","):
                    v = v.strip()
                    if v and v.lower() != "nan":
                        rows.append({"dimension": label, "value": v, "count": int(r["count"]), "herbs": h})
    if not rows:
        return pd.DataFrame()
    matched = sorted({r["herbs"] for r in rows})
    out = (
        pd.DataFrame(rows)
        .groupby(["dimension", "value"])
        .agg(count=("count", "sum"), n_herbs=("herbs", "nunique"))
        .reset_index()
        .sort_values(["dimension", "count"], ascending=[True, False])
    )
    out.attrs["matched_herbs"] = matched
    return out


# --------------------------------------------------------------------------- #
# 性-味-归经组合（PCCMM：中药药性组合）统计
# --------------------------------------------------------------------------- #
_NATURE_TOKENS = {
    "寒", "微寒", "大寒", "热", "微热", "大热", "温", "微温", "大温",
    "凉", "微凉", "大凉", "平",
}


def split_property_tokens(raw) -> Tuple[List[str], List[str]]:
    """把 "甘、微苦、微温" 拆成 (性=[微温], 味=[甘, 微苦])。

    判别规则：以 寒/热/温/凉 结尾或等于"平"的是药性，其余（辛甘酸苦咸淡涩及"微X"）是药味。
    """
    natures: List[str] = []
    flavors: List[str] = []
    if not isinstance(raw, str):
        return natures, flavors
    for tok in raw.replace("，", "、").replace(",", "、").split("、"):
        t = tok.strip()
        if not t or t.lower() == "nan":
            continue
        if t in _NATURE_TOKENS or t[-1] in "寒热温凉":
            natures.append(t)
        else:
            flavors.append(t)
    return list(dict.fromkeys(natures)), list(dict.fromkeys(flavors))


def attribute_combos(df: pd.DataFrame, herbs: pd.DataFrame, top: int = 40) -> pd.DataFrame:
    """性味归经组合（PCCMM 思路）的方剂层面统计。

    对每味已匹配属性的药物拆出 性/味/归经，生成两类组合：
    - ``性-味``（如 甘-温）：药性与药味的搭配；
    - ``性-味-归经``（如 甘-温-脾）：药性-药味-归经的完整属性组合（PCCMM）。

    统计口径为**方剂层面**：某首方中只要含有该组合的药物即计 1 次（避免大方剂重复计数），
    同时给出方剂频率、药物使用频次合计与代表药物。
    """
    if df is None or df.empty or herbs is None or herbs.empty:
        return pd.DataFrame(columns=["dimension", "combo", "n_herbs", "n_formulas",
                                     "formula_freq", "herb_freq", "herbs"])
    key = "herb_cn" if "herb_cn" in herbs.columns else "herb"
    attrs = herbs.drop_duplicates(key).set_index(key)
    alias_map = _default_alias_map()
    n_formulas = int(df["formula_id"].nunique())
    if n_formulas == 0:
        return pd.DataFrame(columns=["dimension", "combo", "n_herbs", "n_formulas",
                                     "formula_freq", "herb_freq", "herbs"])
    herb_freq = herb_frequency(df).set_index("herb")["count"].to_dict()
    f_sets = df.groupby("formula_id")["herb"].apply(set).to_dict()

    # combo -> {"herbs": set, "formulas": set}
    buckets: Dict[Tuple[str, str], Dict[str, set]] = {}
    for h in df["herb"].dropna().unique():
        row = _attr_lookup(attrs, h, alias_map)
        if row is None:
            continue
        natures, flavors = split_property_tokens(row.get("properties"))
        meridian_raw = row.get("meridian")
        meridians = []
        if isinstance(meridian_raw, str):
            meridians = [m.strip() for m in meridian_raw.replace("，", "、").replace(",", "、").split("、")
                         if m.strip() and m.strip().lower() != "nan"]
        if not natures or not flavors:
            continue
        combos: List[Tuple[str, str]] = []
        for f in flavors:
            for n in natures:
                combos.append(("性-味", f"{f}-{n}"))
                for m in meridians:
                    combos.append(("性-味-归经", f"{f}-{n}-{m}"))
        # 同药去重
        for dim, combo in dict.fromkeys(combos):
            b = buckets.setdefault((dim, combo), {"herbs": set(), "formulas": set()})
            b["herbs"].add(h)

    if not buckets:
        return pd.DataFrame(columns=["dimension", "combo", "n_herbs", "n_formulas",
                                     "formula_freq", "herb_freq", "herbs"])

    # 方剂层面匹配：对每首方直接看它的药集合是否与组合的药物集合相交
    formula_herbs = {fid: set(hs) for fid, hs in f_sets.items()}
    rows = []
    for (dim, combo), b in buckets.items():
        hset = b["herbs"]
        n_f = sum(1 for hs in formula_herbs.values() if hs & hset)
        herbs_sorted = sorted(hset, key=lambda h: (-int(herb_freq.get(h, 0)), h))
        rows.append({
            "dimension": dim,
            "combo": combo,
            "n_herbs": len(hset),
            "n_formulas": int(n_f),
            "formula_freq": round(n_f / n_formulas, 4),
            "herb_freq": int(sum(int(herb_freq.get(h, 0)) for h in hset)),
            "herbs": "、".join(herbs_sorted[:8]),
        })
    out = pd.DataFrame(rows).sort_values(
        ["dimension", "n_formulas", "herb_freq", "n_herbs"], ascending=[True, False, False, False]
    )
    out = out.groupby("dimension", group_keys=False).head(top).reset_index(drop=True)
    return out


# --------------------------------------------------------------------------- #
# 复杂网络：社团发现（Louvain）与 k-core
# --------------------------------------------------------------------------- #
def communities(G, seed: int = 42, min_size: int = 3) -> pd.DataFrame:
    """共现网络社团发现（Louvain 模块度优化，权重=共现次数）。

    返回 herb / community / degree；``df.attrs["modularity"]`` 存模块度 Q。
    等价于中医数据挖掘里"核心药组/药群"的算法化表达（与熵聚类的思路同类，但完全公开可复现）。
    规模 < ``min_size`` 的社团并入 community=0（"未成团"），避免一堆 1–2 味药的碎片。
    """
    import networkx as nx

    if G.number_of_nodes() == 0 or G.number_of_edges() == 0:
        return pd.DataFrame(columns=["community", "herb", "degree"])

    parts = None
    try:  # networkx >= 3.0 有 Louvain
        parts = nx.community.louvain_communities(G, weight="weight", seed=seed)
    except Exception:
        parts = None
    if not parts:
        parts = nx.community.greedy_modularity_communities(G, weight="weight")
    parts = sorted([set(p) for p in parts], key=len, reverse=True)
    rows = []
    cid = 0
    for part in parts:
        if len(part) >= min_size:
            cid += 1
            for h in sorted(part):
                rows.append({"community": cid, "herb": h, "degree": int(G.degree(h))})
        else:
            for h in sorted(part):
                rows.append({"community": 0, "herb": h, "degree": int(G.degree(h))})
    df = pd.DataFrame(rows).sort_values(["community", "degree"], ascending=[True, False]).reset_index(drop=True)
    try:
        df.attrs["modularity"] = float(nx.community.modularity(G, parts, weight="weight"))
    except Exception:
        df.attrs["modularity"] = None
    return df


def k_core_table(G) -> pd.DataFrame:
    """k-core 分解：每个药物的 core 数（核心药组 = 高 core 层）。"""
    import networkx as nx

    if G.number_of_nodes() == 0:
        return pd.DataFrame(columns=["herb", "k_core", "degree"])
    core = nx.core_number(G)
    df = pd.DataFrame({
        "herb": list(core.keys()),
        "k_core": list(core.values()),
        "degree": [int(G.degree(n)) for n in core],
    }).sort_values(["k_core", "degree"], ascending=False).reset_index(drop=True)
    return df


def default_properties_path():
    """内置中药性味归经属性表路径（lingshu/data/herb_properties_cn.csv）。"""
    from pathlib import Path

    return Path(__file__).resolve().parent.parent / "data" / "herb_properties_cn.csv"


def load_herb_properties(path: str | Path | None = None) -> pd.DataFrame:
    """读取性味归经属性表；path 为空时用内置表，并合并 demo 数据包里已有的 herbs.csv。"""
    p = Path(path) if path else default_properties_path()
    if not p.exists():
        return pd.DataFrame(columns=["herb", "properties", "meridian", "class_cn"])
    df = pd.read_csv(p, dtype=str)
    if "herb" not in df.columns and "herb_cn" in df.columns:
        df = df.rename(columns={"herb_cn": "herb"})
    if "herb" not in df.columns:
        return pd.DataFrame(columns=["herb", "properties", "meridian", "class_cn"])
    df["herb"] = df["herb"].astype(str).str.strip()
    return df.drop_duplicates("herb").reset_index(drop=True)


def herb_pmi(df: pd.DataFrame, top: Optional[int] = None, min_count: int = 1) -> pd.DataFrame:
    """药对点互信息（PMI）与归一化 PMI（NPMI）。

    PMI(a,b) = log2[ P(a,b) / (P(a)·P(b)) ]，N = 方剂总数；
    NPMI = PMI / (−log2 P(a,b))，取值 [−1, 1]，便于跨数据集比较。
    正值表示两药同现频率高于独立假设（协同用药倾向），负值表示相互回避。
    """
    import math
    from collections import Counter
    from itertools import combinations

    trans = transactions(df)
    n = len(trans)
    if n == 0:
        return pd.DataFrame(columns=["herb_a", "herb_b", "cooccur", "support", "pmi", "npmi"])
    c1: Counter = Counter()
    c2: Counter = Counter()
    for t in trans:
        items = sorted(t)
        for h in items:
            c1[h] += 1
        for a, b in combinations(items, 2):
            c2[(a, b)] += 1
    keep = {h for h, _ in c1.most_common(top)} if top else set(c1)
    rows = []
    for (a, b), c in c2.items():
        if a not in keep or b not in keep or c < min_count:
            continue
        p_ab = c / n
        pmi = math.log2(p_ab / ((c1[a] / n) * (c1[b] / n)))
        npmi = pmi / (-math.log2(p_ab)) if 0 < p_ab < 1 else 0.0
        rows.append({"herb_a": a, "herb_b": b, "cooccur": int(c),
                     "support": round(p_ab, 4), "pmi": round(pmi, 3), "npmi": round(npmi, 3)})
    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values(["pmi", "cooccur"], ascending=[False, False]).reset_index(drop=True)
    return out


def check_formulas(path: str | Path, normalize: bool = False,
                   props_path: str | Path | None = None) -> Dict:
    """处方数据体检：解析是否干净、是否带剂量、哪些药名可疑/属性表未收录。"""
    p = Path(path).expanduser()
    df = load_formulas(p, normalize=normalize)
    herbs = df["herb"].astype(str)
    props = load_herb_properties(props_path)
    known = set(props["herb"].astype(str)) if not props.empty else set()
    alias_map = _default_alias_map()
    freq = herbs.value_counts()
    suspicious = sorted({h for h in freq.index
                         if len(h) <= 1 or re.search(r"[0-9A-Za-z０-９]", h) or len(h) > 10})
    if known:
        matched_attr = {h for h in freq.index if any(c in known for c in _canonical_attr_names(h, alias_map))}
        missing_attr = sorted(set(freq.index) - matched_attr)
    else:
        matched_attr = set()
        missing_attr = []
    fmt = "长表 (formula_id/formula_name/herb)" if {"formula_id", "formula_name"} & set(df.columns) else "宽表（每行一方，每列一药）"
    return {
        "path": str(p),
        "n_formulas": int(df["formula_id"].nunique()),
        "n_herbs": int(df["herb"].nunique()),
        "n_records": int(len(df)),
        "avg_herbs_per_formula": round(len(df) / max(df["formula_id"].nunique(), 1), 2),
        "has_dose": bool("dose" in df.columns and df["dose"].notna().any()),
        "n_dose_records": int(df["dose"].notna().sum()) if "dose" in df.columns else 0,
        "suspicious_herbs": suspicious,
        "missing_in_attr_table": missing_attr,
        "n_attr_matched": int(len(matched_attr)),
        "top10": freq.head(10).to_dict(),
        "herbs": sorted(freq.index.tolist()),
        "df": df,
    }


# --------------------------------------------------------------------------- #
# 方剂相似度与"类方"聚类（Jaccard）
# --------------------------------------------------------------------------- #
def formula_similarity(df: pd.DataFrame, distance_threshold: float = 0.6) -> Dict:
    """计算方剂两两 Jaccard 相似度并做层次聚类（识别类方/同方加减）。

    Jaccard(A,B) = |A∩B| / |A∪B|；距离 = 1 − Jaccard；average linkage；
    以 ``distance_threshold`` 切树（默认 0.6，即相似度 ≥ 0.4 归为一类）。
    返回：matrix(方剂×方剂相似度 DataFrame)、clusters、pairs(最近邻与最近相似方)、
    linkage、order(聚类树顺序)、labels。
    """
    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial.distance import squareform

    groups = [(fid, set(g["herb"])) for fid, g in df.groupby("formula_id")]
    fids = [f for f, _ in groups]
    sets = [s for _, s in groups]
    n = len(fids)
    name_map = df.drop_duplicates("formula_id").set_index("formula_id")["formula_name"].to_dict()
    labels = [str(name_map.get(f, f)) for f in fids]
    # 重名加序号
    seen: Dict[str, int] = {}
    uniq_labels = []
    for lab in labels:
        if lab in seen:
            seen[lab] += 1
            uniq_labels.append(f"{lab}({seen[lab]})")
        else:
            seen[lab] = 1
            uniq_labels.append(lab)
    labels = uniq_labels

    sim = np.ones((n, n), dtype=float)
    for i in range(n):
        for j in range(i + 1, n):
            union = len(sets[i] | sets[j])
            v = len(sets[i] & sets[j]) / union if union else 0.0
            sim[i, j] = sim[j, i] = v
    matrix = pd.DataFrame(sim, index=fids, columns=fids)
    matrix.attrs["labels"] = labels

    if n >= 2:
        dist = np.clip(1.0 - sim, 0.0, 1.0)
        np.fill_diagonal(dist, 0.0)
        condensed = squareform(dist, checks=False)
        Z = linkage(condensed, method="average")
        cl = fcluster(Z, t=distance_threshold, criterion="distance")
        # 按簇大小重编号（大簇为 1）
        sizes = pd.Series(cl).value_counts()
        order_map = {old: k + 1 for k, old in enumerate(sizes.index)}
        cl = [order_map[c] for c in cl]
    else:
        Z = None
        cl = [1] * n

    rows = []
    pairs = []
    for i, fid in enumerate(fids):
        others = [(sim[i, j], j) for j in range(n) if j != i]
        if others:
            best_sim, bj = max(others, key=lambda x: x[0])
            nearest, nearest_sim = labels[bj], round(float(best_sim), 3)
        else:
            nearest, nearest_sim = "", None
        rows.append({
            "formula_id": fid, "formula_name": str(name_map.get(fid, fid)),
            "n_herbs": len(sets[i]), "cluster": int(cl[i]),
            "nearest_formula": nearest, "nearest_similarity": nearest_sim,
        })
        for j in range(i + 1, n):
            pairs.append({"formula_a": labels[i], "formula_b": labels[j],
                          "jaccard": round(float(sim[i, j]), 3)})
    clusters = pd.DataFrame(rows).sort_values(["cluster", "nearest_similarity"], ascending=[True, False]).reset_index(drop=True)
    pairs_df = pd.DataFrame(pairs).sort_values("jaccard", ascending=False).reset_index(drop=True) if pairs else pd.DataFrame(columns=["formula_a", "formula_b", "jaccard"])
    return {"matrix": matrix, "clusters": clusters, "pairs": pairs_df,
            "linkage": Z, "labels": labels, "threshold": distance_threshold}
