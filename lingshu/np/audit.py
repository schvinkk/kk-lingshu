"""论文核验（audit）：把论文里的每个数字、基因、通路、成分逐条对回真实台账。

为什么需要它：通用大模型可以独立写出一篇结构完整、语气像模像样的网络药理学论文，
但其中的数字、基因清单、通路名称是不是从这批数据里算出来的，只有台账能回答。
本模块做四件事：

1. **数值核验**——论文中出现的每个数字，能否在 ``tables/*.csv`` 与 ``run_manifest.json``
   中找到（年份、图表编号、标准号等自动豁免）；
2. **实体核验**——论文提到的基因 / 通路 / 成分 / 药味，是否存在于本次结果；
3. **口径核验**——论文是否把「全量口径」与「剔除复核成分口径」的数字混用；
4. **红线扫描**——实验性表述、对接与验证声称等"工具没做却写进论文"的越界表述。

判定分级：🟢 可溯源 / 🟡 待核 / 🔴 红线。输出 ``论文核验报告.md`` 与 ``论文核验明细.csv``。

本模块只做比对，不改论文、不替作者下结论。
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------- #
# 正则与常量
# --------------------------------------------------------------------------- #
# 数字：不匹配紧跟在字母/小数点后的数字（避免把 IL6 的 6、版本号 0.19.8 拆碎）
_NUM_RE = re.compile(r"(?<![\w.\-])(\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)(?![\w.])")
_GENE_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,7}\b")
_EN_SEG_RE = re.compile(r"[A-Za-z][A-Za-z0-9 \-,'/()]{10,}[A-Za-z0-9)]")

# 明显不是基因的大写缩写（避免满屏误报）
_NOT_GENE = {
    "DNA", "RNA", "GO", "BP", "CC", "MF", "KEGG", "PPI", "OB", "DL", "TCMSP", "STRING",
    "SMILES", "CID", "PUBCHEM", "API", "CSV", "HTML", "JSON", "PDF", "DOCX", "XLSX",
    "MCODE", "MCC", "MNC", "DMNC", "EPC", "FDR", "BH", "TCM", "MAFLD", "NAFLD", "SARS",
    "COVID", "HIV", "ADME", "TCMNPAS", "HERBIV", "BATMAN", "SCM", "GB", "ISO", "CN",
    "USA", "WHO", "NMPA", "FDA", "EMA", "SD", "SE", "CI", "OR", "HR", "AUC", "ROC",
    "IL", "TNF", "MAPK", "STAT", "PPAR", "CASP", "MMP", "COL", "CCL", "CXCL", "JAK",
    "NOS", "SOD", "GST", "CYP", "UGT", "ABC", "SLC", "AKT", "HIF", "NF", "EGFR", "VEGF",
}

# 强基因特征词根：不含数字也能判断"这像基因"
_GENE_ROOTS = (
    "TNF", "TP53", "ALB", "INS", "CAT", "SOD", "NOS", "PPARG", "PTGS", "EGFR", "MAPK",
    "JAK", "STAT", "NFKB", "CASP", "BCL", "MYC", "VEGFA", "HIF1A", "TGFB1", "AKT1",
    "IL6", "IL1B", "IL10", "IL18", "CD14", "CD40LG", "ICAM1", "VCAM1", "SELE", "MMP1",
    "MMP2", "MMP9", "TLR2", "TLR4", "TLR6", "MYD88", "RELA", "CCND1", "CTNNB1", "GSK3B",
)

_PATHWAY_HINT = re.compile(
    r"pathway|signaling|cascade|transduction|differentiation|apoptosis|homeostasis|"
    r"metabolism|infection|cancer|disease|secretion|response|process|activity|regulation",
    re.I,
)

_LOCAL_CTX = re.compile(r"模块|极大团|子图|聚类|富集|通路|一个\s*$|[（(]\s*$|其中|每个|单个")

# 中文量词 → counts 键：让"132 个活性成分"直接比对 n_compounds，而不是撞上别处一个 132
_SEMANTIC: List[Tuple[str, str]] = [
    (r"个?C.?T.?P\s*节点|个?C.?T.?P\s*网络节点", "n_ctp_nodes"),
    (r"条?C.?T.?P\s*边|条?通路-成分边", "n_ctp_edges"),
    (r"条?成分.?靶点|条关系|条关联", "n_compound_targets"),
    (r"个?活性成分", "n_compounds"),
    (r"个?共同靶点|交集靶点|共有靶点", "n_shared"),
    (r"个?疾病靶点", "n_disease_targets"),
    (r"个?作用靶点|个?成分靶点|靶点基因|个?预测靶点", "n_target_genes"),
    (r"条?KEGG|条通路|个通路", "n_kegg_sig"),
    (r"个GO|条GO|个生物学过程", "n_go_sig"),
    (r"个模块|个MCODE", "n_modules"),
    (r"条边|条互作|条连接", "n_ppi_edges"),
    (r"个?节点", "n_ppi_nodes"),
    (r"个成分", "n_compounds"),
]

# 红线用词
_EXPERIMENT_WORDS = [
    "上调", "下调", "表达量", "蛋白表达", "基因表达", "Western blot", "Western印迹",
    "qPCR", "RT-PCR", "免疫组化", "免疫荧光", "ELISA", "细胞实验", "动物实验", "在体实验",
]
_DOCK_WORDS = ["分子对接", "结合能", "结合自由能", "kcal/mol", "docking", "Vina"]
_VERIFY_WORDS = ["实验验证", "体内验证", "体外验证", "临床验证", "药效学验证"]


# --------------------------------------------------------------------------- #
# 台账
# --------------------------------------------------------------------------- #
@dataclass
class Ledger:
    """一次分析结果的"事实台账"：所有可被论文引用的数字与实体。"""

    numbers: np.ndarray = field(default_factory=lambda: np.array([]))
    strong: np.ndarray = field(default_factory=lambda: np.array([]))
    counts: Dict[str, float] = field(default_factory=dict)
    genes: Set[str] = field(default_factory=set)
    pathways: Set[str] = field(default_factory=set)
    compounds: Set[str] = field(default_factory=set)
    herbs: Set[str] = field(default_factory=set)
    tables: Dict[str, Tuple[int, int]] = field(default_factory=dict)
    manifest: dict = field(default_factory=dict)
    dir: Path = Path(".")


_GENE_COLS = {"node", "gene", "gene_symbol", "symbol", "target", "genes"}
_PATHWAY_TABLES = {"kegg", "go_bp", "go_cc", "go_mf", "reactome", "enrichr_check"}
_MAX_NUMS = 300_000
_COUNT_COL = re.compile(r"(count|size|degree|number|nodes|edges|n_targets|rank|^n_|_n$)", re.I)


def _is_gene_like(tok: str) -> bool:
    if not tok or tok in _NOT_GENE:
        return False
    if any(ch.isdigit() for ch in tok):
        return True
    return any(tok.startswith(r) for r in _GENE_ROOTS)


def build_ledger(results_dir: str | Path, extras: Sequence[str | Path] = ()) -> Ledger:
    d = Path(results_dir)
    man_path = d / "run_manifest.json"
    man = json.loads(man_path.read_text("utf-8")) if man_path.exists() else {}
    counts = {k: float(v) for k, v in (man.get("counts") or {}).items()
              if isinstance(v, (int, float)) and not isinstance(v, bool)}

    led = Ledger(manifest=man, counts=counts, dir=d)
    nums: List[float] = list(counts.values())
    strong: List[float] = list(counts.values())

    # 主结果 + 严格口径子运行 + 用户额外指定的目录（如敏感性分析输出）
    dirs: List[Path] = [d]
    if (d / "review_strict" / "tables").exists():
        dirs.append(d / "review_strict")
    dirs.extend(Path(e) for e in extras if Path(e).exists())

    csvs: List[Path] = []
    for dd in dirs:
        for sub in ("tables", ""):
            t = dd / sub if sub else dd
            if t.exists():
                csvs.extend(sorted(t.glob("*.csv")))
        # 额外目录的 manifest 计数也算强台账（如敏感性/严格口径的关键数字）
        mp = dd / "run_manifest.json"
        if mp.exists() and dd != d:
            try:
                m2 = json.loads(mp.read_text("utf-8"))
                for k, v in (m2.get("counts") or {}).items():
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        strong.append(float(v))
                        counts.setdefault(k, float(v))
            except Exception:
                pass
    csvs = list(dict.fromkeys(csvs))  # 去重且保序

    for f in csvs:
        try:
            df = pd.read_csv(f, dtype=str, keep_default_na=False)
        except Exception:  # 单表异常不影响整体核验
            continue
        led.tables[f.name] = (len(df), int(df.shape[1]))
        nums.extend([float(len(df)), float(df.shape[1])])
        strong.extend([float(len(df)), float(df.shape[1])])

        stem = f.stem.lower()
        for col in df.columns:
            s = df[col]
            # 数值列：可解析比例 > 0.6 才算（避免把 ID 列当数值）
            v = pd.to_numeric(s, errors="coerce")
            if len(v) and v.notna().mean() > 0.6:
                vals = v.dropna().tolist()[:50_000]
                nums.extend(vals)
                # 计数型列（gene_count/size/degree/n_*…）的数值属于语义计数，可作为强台账
                if _COUNT_COL.search(str(col)):
                    strong.extend(vals)

            low = str(col).lower()
            if low in _GENE_COLS or (low == "genes" and stem in _PATHWAY_TABLES):
                for cell in s:
                    for g in str(cell).replace(";", "/").split("/"):
                        g = g.strip()
                        if 2 <= len(g) <= 12 and g.upper() == g and not g.isdigit():
                            led.genes.add(g)
        if stem in _PATHWAY_TABLES and "description" in df.columns:
            led.pathways.update(str(x).strip() for x in df["description"] if str(x).strip())
        if stem == "compounds" and "name" in df.columns:
            led.compounds.update(str(x).strip() for x in df["name"] if str(x).strip())
            if "name_cn" in df.columns:
                led.compounds.update(str(x).strip() for x in df["name_cn"] if str(x).strip())
            if "herb_cn" in df.columns:
                led.herbs.update(str(x).strip() for x in df["herb_cn"] if str(x).strip())

    arr = np.array([x for x in nums if np.isfinite(x)][:_MAX_NUMS], dtype=float)
    led.numbers = np.sort(arr) if arr.size else np.array([])
    sarr = np.array([x for x in strong if np.isfinite(x)], dtype=float)
    led.strong = np.sort(sarr) if sarr.size else np.array([])
    return led


# --------------------------------------------------------------------------- #
# 论文读取
# --------------------------------------------------------------------------- #
_PAPER_NAMES = ("论文.docx", "论文.md", "论文.txt", "manuscript.docx")


def read_paper(path: str | Path) -> Tuple[str, str]:
    p = Path(path)
    if p.is_dir():
        for name in _PAPER_NAMES:
            cand = p / name
            if cand.exists():
                p = cand
                break
        else:
            cands = sorted([*p.glob("*.docx"), *p.glob("*.md"), *p.glob("*.txt")])
            if not cands:
                raise SystemExit(f"目录里没有可读的论文文件：{p}")
            p = cands[0]

    suffix = p.suffix.lower()
    if suffix == ".docx":
        from docx import Document

        doc = Document(str(p))
        parts = [para.text for para in doc.paragraphs]
        for t in doc.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return p.name, "\n".join(parts)
    return p.name, p.read_text(encoding="utf-8", errors="ignore")


# --------------------------------------------------------------------------- #
# 数值匹配
# --------------------------------------------------------------------------- #
def _decimals(token: str) -> int:
    """token 的小数位数；整数返回 -1。"""
    if "." not in token:
        return -1
    frac = re.split(r"[eE]", token.split(".")[-1])[0]
    return len(frac)


def _num_equal(x: float, y: float) -> bool:
    if y == 0:
        return abs(x) < 1e-12
    return abs(x - y) <= abs(y) * 1e-6 or f"{x:.3g}" == f"{y:.3g}"


def _count_values(led: "Ledger") -> np.ndarray:
    if not led.counts:
        return np.array([])
    return np.sort(np.array(list(led.counts.values()), dtype=float))


def _hit_number(x: float, arr: np.ndarray, token: str = "") -> float | None:
    """返回命中的台账值，未命中返回 None。

    论文常把 96.2543 写成 96.25：按 token 的小数位数给出"四舍五入容差"；
    整数 token 不做容差匹配（否则 78 会命中任何 77.6~78.4 的无关数值）。
    """
    if arr.size == 0:
        return None
    d = _decimals(token)
    if d > 0:
        tol = min(0.5 * (10 ** -d) * 1.0001, abs(x) * 5e-4)
        if tol > 0:
            i = int(np.searchsorted(arr, x - tol))
            j = int(np.searchsorted(arr, x + tol, side="right"))
            if j > i:
                return float(arr[i])
    i = int(np.searchsorted(arr, x))
    for k in (i - 1, i, i + 1, i + 2):
        if 0 <= k < arr.size and _num_equal(x, float(arr[k])):
            return float(arr[k])
    return None


def _exempt(token: str, ctx: str, after: str = "") -> Optional[str]:
    """年份 / 图表编号 / 文献引用号 / 派生近似值等不参与核验的数字。"""
    v = float(token)
    if ctx.rstrip().endswith("[") and after.lstrip().startswith("]"):
        return "文献引用号"
    if re.search(r"(约|大约|近似|平均[度值]?为?|≈|~|均值)\s*$", ctx):
        return "派生/近似值"
    if re.search(r"\[\d+\]", after[:6]):
        return "引自文献"
    if re.search(r"(^|\n)[\s#]*$", ctx) and "." in token:
        return "章节/条目编号"
    if after.lstrip().startswith("%") and re.search(r"(占|比例|占比)", ctx):
        return "占比（派生值）"
    if token.isdigit() and len(token) == 4 and 1900 <= v <= 2100 and re.search(r"年|—|–|-", ctx + after):
        return "年份"
    if re.search(r"(图|表|Figure|Table|Fig\.?)\s*$", ctx, re.I):
        return "图表编号"
    if re.search(r"v(ersion)?\s*$", ctx, re.I) and "." in token:
        return "版本号"
    if re.search(r"(SCM|GB/T|ISO|\bNo\.|编号)\s*$", ctx, re.I):
        return "标准/编号"
    return None


@dataclass
class Item:
    kind: str      # 数字 / 基因 / 通路 / 成分 / 红线
    value: str
    context: str
    status: str    # 可溯源 / 待核 / 红线 / 豁免
    where: str = ""
    note: str = ""


_REF_HEAD = re.compile(r"^[#\s]*(参考文献|參考文獻|References|REFERENCES)[:：]?\s*$", re.M)


def split_refs(text: str) -> Tuple[str, str]:
    """把正文与参考文献分开；参考文献里的卷期页码不参与数值核验。"""
    ms = list(_REF_HEAD.finditer(text))
    if not ms:
        return text, ""
    cut = ms[-1].start()  # 标题整行独占，取最后一个即文献区起点
    tail = text[cut:]
    if not re.search(r"\[\d+\]|\d{4}", tail):
        return text, ""  # 结尾不像文献区，不做切分
    return text[:cut], tail


def audit_numbers(text: str, led: Ledger) -> List[Item]:
    items: List[Item] = []
    seen: Set[str] = set()
    for m in _NUM_RE.finditer(text):
        token = m.group(1)
        if token in seen and len(token) > 2:
            continue
        seen.add(token)
        ctx = text[max(0, m.start() - 24): m.start()]
        after = text[m.end(): m.end() + 12]
        try:
            x = float(token)
        except ValueError:
            continue
        ex = _exempt(token, ctx, after)
        if ex:
            items.append(Item("数字", token, ctx + token + after, "豁免", "", ex))
            continue
        # 1) 语义绑定：数字后的中文量词决定它该对哪个计数
        key = ""
        for pat, k in _SEMANTIC:
            if re.match(r"\s*" + pat, after):
                key = k
                break
        # 局部计数（模块内节点、通路内基因、括号里的靶点数）不对应全局 counts
        if key and _LOCAL_CTX.search(ctx[-24:]):
            key = ""
        if key and key in led.counts:
            want = led.counts[key]
            if _num_equal(x, want):
                items.append(Item("数字", token, ctx + token + after, "可溯源", f"counts.{key}", ""))
                continue
            # 其他口径（如剔除复核成分的严格口径）也算合法：只比对 counts 值本身
            if _hit_number(x, _count_values(led), token) is not None:
                items.append(Item("数字", token, ctx + token + after, "可溯源",
                                  f"其他口径（counts.{key}={want:g}）", "与本次主口径不同，请确认口径一致"))
                continue
            items.append(Item("数字", token, ctx + token + after, "红线",
                              f"counts.{key}={want:g}",
                              f"论文写「{token}」，本次结果为 {want:g}；属数值错误，不是来源缺失"))
            continue

        # 2) 普通匹配：整数只对"计数/结构"类数值匹配（67888 个数里撞上一个整数没有意义）
        pool = led.strong if _decimals(token) <= 0 else led.numbers
        hit = _hit_number(x, pool, token)
        if hit is None and _decimals(token) > 0:
            hit = _hit_number(x, led.strong, token)
        if hit is not None:
            key = next((k for k, v in led.counts.items() if _num_equal(x, v)), "")
            items.append(Item("数字", token, ctx + token + after, "可溯源",
                              f"counts.{key}" if key else "tables/*.csv", ""))
        else:
            items.append(Item("数字", token, ctx + token + after, "待核", "", "台账中未找到该数值"))
    return items


def audit_genes(text: str, led: Ledger) -> List[Item]:
    items: List[Item] = []
    seen: Set[str] = set()
    for m in _GENE_RE.finditer(text):
        tok = m.group(0)
        if tok in seen or not _is_gene_like(tok):
            continue
        seen.add(tok)
        ctx = text[max(0, m.start() - 20): m.end() + 20].replace("\n", " ")
        if re.search(r"被解析为|解析歧义|解析为", ctx):
            continue  # 论文在说明基因名映射歧义，不是把它当结果基因引用
        if (tok + "-") in text or ("-" + tok) in text:
            continue  # 属于通路名/复合词的一部分（如 PI3K-Akt、NF-κB）
        if tok in led.genes:
            items.append(Item("基因", tok, ctx, "可溯源", "tables/hub_genes|ppi_nodes|shared_targets", ""))
        else:
            items.append(Item("基因", tok, ctx, "待核", "", "论文提到的基因不在本次结果基因集中（可能是外部知识、拼写差异或臆造）"))
    return items


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def audit_pathways(text: str, led: Ledger) -> List[Item]:
    if not led.pathways:
        return []
    idx = {_norm(p): p for p in led.pathways}
    items: List[Item] = []
    seen: Set[str] = set()
    for m in _EN_SEG_RE.finditer(text):
        seg = m.group(0).strip(" -,'/()")
        if len(seg) < 12 or not _PATHWAY_HINT.search(seg):
            continue
        if len(seg.split()) > 12 or re.search(r"\b(the|of|to|and the|in the)\b", seg, re.I):
            continue  # 英文句子片段，不是通路名
        n = _norm(seg)
        if n in seen:
            continue
        seen.add(n)
        if n in idx:
            items.append(Item("通路", seg, text[max(0, m.start() - 12): m.end() + 12].replace("\n", " "),
                              "可溯源", "tables/kegg|go_*", ""))
            continue
        # 模糊匹配：论文写法与数据库名略有出入（大小写、连字符、简写）
        best, ratio = "", 0.0
        for k, orig in idx.items():
            if n and (n in k or k in n):
                best, ratio = orig, 1.0
                break
            r = SequenceMatcher(None, n, k).ratio()
            if r > ratio:
                best, ratio = orig, r
        if ratio >= 0.86:
            items.append(Item("通路", seg, text[max(0, m.start() - 12): m.end() + 12].replace("\n", " "),
                              "可溯源", f"≈ {best}", "写法与库名略有差异"))
        elif _PATHWAY_HINT.search(seg) and re.search(r"pathway|signaling", seg, re.I):
            items.append(Item("通路", seg, text[max(0, m.start() - 12): m.end() + 12].replace("\n", " "),
                              "待核", "", "结果表中无此通路（富集名或臆造，需回查 tables/kegg.csv、tables/go_*.csv）"))
    return items


def audit_compounds(text: str, led: Ledger) -> List[Item]:
    """正向覆盖：结果里的活性成分，论文提到了多少个（不追未命中，避免误报）。"""
    items: List[Item] = []
    hit = 0
    low = text.lower()
    for name in sorted(led.compounds, key=len, reverse=True):
        if len(name) < 3:
            continue
        if re.search(r"[\u4e00-\u9fff]", name):
            if name in text:
                hit += 1
        elif re.search(rf"\b{re.escape(name.lower())}\b", low):
            hit += 1
    items.append(Item("成分", f"{hit}/{len(led.compounds)}",
                      "结果中的活性成分在论文中出现的数量",
                      "可溯源" if hit else "待核",
                      "tables/compounds.csv",
                      "论文若一个成分都没提，讨论部分很难落到具体物质"))
    return items


def audit_herb_count(text: str, led: Ledger) -> List[Item]:
    items: List[Item] = []
    m = re.search(r"(\d+)\s*味", text)
    if m and led.herbs:
        n = int(m.group(1))
        ok = n == len(led.herbs)
        items.append(Item("药味数", m.group(0), text[max(0, m.start() - 16): m.end() + 16],
                          "可溯源" if ok else "红线",
                          f"herbs={len(led.herbs)}",
                          "论文写的药味数与结果药材数一致" if ok else f"论文写 {n} 味，结果里是 {len(led.herbs)} 味"))
    return items


# --------------------------------------------------------------------------- #
# 红线扫描
# --------------------------------------------------------------------------- #
_NEGATION = re.compile(r"未|不|无|缺乏|尚未|有待|需进一步|需要|没有|无法|不能|暂未|今后|下一步|建议")


def scan_redlines(text: str, led: Ledger, results_dir: Path) -> List[Item]:
    items: List[Item] = []

    def _add(value: str, note: str, status: str = "红线") -> None:
        i = text.find(value)
        ctx = text[max(0, i - 40): i + 50].replace("\n", " ") if i >= 0 else ""
        # 声明性表述（"本文未做实验验证""今后需开展动物实验"）是诚实的写法，不算红线
        if status in ("红线", "待核") and _NEGATION.search(ctx):
            status = "豁免"
            note = "声明性表述（已如实说明未做/待补充），无需处理"
        items.append(Item("红线", value, ctx, status, "", note))

    # 1) 实验性表述：网络药理学不产生实验数据
    for w in _EXPERIMENT_WORDS:
        if w not in text:
            continue
        if w == "上调" and re.search(r"(阈值|参数|剂量|浓度|温度|比例|cutoff)[^。；\n]{0,6}上调|上调(至|到)", text):
            # "OB 阈值上调至 40%" 是参数调整，不是基因表达
            if not re.search(r"(表达|水平|活性)[^。；\n]{0,6}上调", text):
                continue
        _add(w, "本工具不产生实验数据；此类表述必须来自你自己做的实验，并给出方法与结果，"
                "否则属于把计算预测写成实验结论", "红线")

    # 2) 对接声称但没跑对接
    dock_dir = results_dir / "docking"
    has_dock = dock_dir.exists() or (results_dir / "analysis" / "docking_results.csv").exists()
    if not has_dock:
        for w in _DOCK_WORDS:
            if w in text:
                _add(w, "结果目录里没有对接产物；若论文写了对接，需另跑 lingshu np dock 并附结果表", "待核")

    # 3) 验证声称
    for w in _VERIFY_WORDS:
        if w in text:
            _add(w, "实验验证是审稿硬要求，工具不能替代；请确认实验部分有真实数据", "待核")

    # 4) DL 阈值声称，但数据源没有 DL 字段
    has_dl = _has_dl_column(results_dir)
    if has_dl is False and re.search(r"DL\s*[≥>=]+\s*0?\.18|类药性.{0,6}0\.18", text):
        _add("DL ≥ 0.18", "本次数据源未提供 DL 字段，实际未做 DL 筛选；论文不得声称做过 DL 筛选 "
                          "（方法学文件里已如实写明）", "红线")

    # 5) 口径混用：全量与剔除复核口径的关键数字同时出现
    cmp_csv = results_dir / "tables" / "review_compare.csv"
    if cmp_csv.exists():
        try:
            df = pd.read_csv(cmp_csv)
            vals = {str(v) for v in df.astype(str).values.ravel()}
            both = [v for v in vals if v.isdigit() and len(v) >= 2 and re.search(rf"\b{v}\b", text)]
            if len(both) >= 4:
                _add("口径混用", "论文里同时出现全量口径与剔除复核口径的数字（如 78/49、339/101），"
                                 "同一段结论前后必须统一口径，并说明另一口径作为稳健性证据", "待核")
        except Exception:
            pass

    # 6) 无来源数字比例过高（只看正文，参考文献已剔除）
    body, _ = split_refs(text)
    num_items = [it for it in audit_numbers(body, led) if it.status in ("待核", "可溯源", "红线")]
    nums = [it for it in num_items if it.status in ("待核", "红线")]
    if num_items and len(nums) / len(num_items) > 0.25:
        _add(f"无来源数字 {len(nums)}/{len(num_items)}",
             "超过四分之一的数字在台账里找不到来源，优先怀疑是模型凭印象写的（而非本次计算得出）", "红线")
    return items


def _has_dl_column(results_dir: Path) -> Optional[bool]:
    f = results_dir / "tables" / "compounds.csv"
    if not f.exists():
        return None
    try:
        df = pd.read_csv(f, dtype=str, keep_default_na=False)
    except Exception:
        return None
    if "dl" not in df.columns:
        return False
    s = df["dl"].astype(str).str.strip()
    return bool(s[~s.isin(["", "nan", "None", "NaN"])].size)


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def run_audit(results: str | Path, paper: str | Path, out: str | Path | None = None,
             extra: Sequence[str | Path] = ()) -> dict:
    res_dir = Path(results)
    if not res_dir.exists():
        raise SystemExit(f"结果目录不存在：{res_dir}")
    out_dir = Path(out) if out else res_dir / "论文核验"
    out_dir.mkdir(parents=True, exist_ok=True)

    name, text = read_paper(paper)
    led = build_ledger(res_dir, extra)
    body, refs = split_refs(text)

    items: List[Item] = []
    items += scan_redlines(body, led, res_dir)
    items += audit_numbers(body, led)
    items += audit_genes(body, led)
    items += audit_pathways(body, led)
    items += audit_compounds(body, led)
    items += audit_herb_count(body, led)

    # —— 统计 ——
    def _count(status: str, kind: str | None = None) -> int:
        return sum(1 for i in items if i.status == status and (kind is None or i.kind == kind))

    n_green = _count("可溯源")
    n_yellow = _count("待核")
    n_red = _count("红线")
    n_exempt = _count("豁免")
    judged = n_green + n_yellow + n_red
    rate = (n_green / judged) if judged else 1.0

    if n_red:
        grade = "C" if rate < 0.9 else "B"
    elif rate >= 0.95:
        grade = "A"
    elif rate >= 0.85:
        grade = "B"
    else:
        grade = "C"

    # —— 明细 CSV ——
    csv_path = out_dir / "论文核验明细.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["类别", "内容", "上下文", "判定", "台账位置", "说明"])
        for it in items:
            w.writerow([it.kind, it.value, it.context.replace("\n", " ")[:200],
                        it.status, it.where, it.note])

    # —— 报告 ——
    md: List[str] = []
    md.append("# 论文核验报告\n")
    md.append(f"- 论文文件：`{name}`")
    md.append(f"- 结果目录：`{res_dir}`")
    md.append(f"- 台账规模：{len(led.tables)} 张表、{len(led.genes)} 个基因、{len(led.pathways)} 条通路名、"
              f"{len(led.compounds)} 个成分名、{led.numbers.size} 个可引用数值")
    md.append(f"- 核验结论：**{grade} 级**（可溯源 {n_green}／待核 {n_yellow}／红线 {n_red}／豁免 {n_exempt}，"
              f"可溯源率 {rate:.1%}）")
    if refs:
        md.append(f"- 已剔除参考文献区（{len(refs)} 字符），其中的卷期页码不参与核验")
    md.append("")

    if n_red or n_yellow:
        md.append("## 需要处理的问题\n")
        md.append("| 判定 | 类别 | 内容 | 说明 |")
        md.append("| --- | --- | --- | --- |")
        for it in items:
            if it.kind == "红线" and it.status in ("红线", "待核"):
                icon = "🔴" if it.status == "红线" else "🟡"
                md.append(f"| {icon} | {it.kind} | {it.value[:40]} | {it.note} |")
        md.append("")

    yellow_nums = [i for i in items if i.kind == "数字" and i.status == "待核"]
    if yellow_nums:
        md.append("## 台账中找不到来源的数字\n")
        md.append("这些数字不一定错——可能来自你的实验、临床样本或引文，但**必须逐条给出出处**；"
                  "若拿不出出处，就是模型凭印象写的。\n")
        md.append("| 数字 | 上下文 |")
        md.append("| --- | --- |")
        for it in yellow_nums[:40]:
            md.append(f"| {it.value} | {it.context.replace('|', ' ')[:60]} |")
        if len(yellow_nums) > 40:
            md.append(f"| …… | 另有 {len(yellow_nums) - 40} 条见明细 CSV |")
        md.append("")

    yellow_genes = [i for i in items if i.kind == "基因" and i.status == "待核"]
    if yellow_genes:
        md.append("## 论文提到、但不在本次结果基因集里的基因\n")
        md.append("| 基因 | 上下文 |")
        md.append("| --- | --- |")
        for it in yellow_genes[:40]:
            md.append(f"| {it.value} | {it.context.replace('|', ' ')[:60]} |")
        md.append("")

    yellow_paths = [i for i in items if i.kind == "通路" and i.status == "待核"]
    if yellow_paths:
        md.append("## 结果表中不存在的通路名\n")
        for it in yellow_paths[:20]:
            md.append(f"- {it.value}")
        md.append("")

    md.append("## 怎么用这份报告\n")
    md.append("1. 🔴 红线项逐条处理：要么补上真实数据，要么删掉该表述；论文里任何实验/对接结论都必须有对应结果。" \
              "\n2. 🟡 待核数字逐个标出来源（表几、第几行、哪次实验），标不出的改用台账里的真实数字。"
              "\n3. 修完再跑一次 `lingshu np audit`，可溯源率上去、红线清零，再交给导师或投稿。")
    md.append("")
    md.append("> 说明：本报告只比对「论文里写的」与「这次运行算出来的」，不判断学术价值；"
              "标为待核的项目也可能是你自己补充的真实数据，请以出处为准。")

    md_path = out_dir / "论文核验报告.md"
    md_path.write_text("\n".join(md), encoding="utf-8")

    return {
        "ok": n_red == 0,
        "grade": grade,
        "rate": rate,
        "n_green": n_green,
        "n_yellow": n_yellow,
        "n_red": n_red,
        "n_exempt": n_exempt,
        "report": str(md_path),
        "detail": str(csv_path),
        "paper": name,
        "ledger": {
            "tables": len(led.tables),
            "genes": len(led.genes),
            "pathways": len(led.pathways),
            "compounds": len(led.compounds),
        },
    }
