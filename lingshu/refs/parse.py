"""参考文献解析：.bib / .ris / .md / .txt / .docx / .csv / .xlsx → 结构化条目。

解析只做「把作者给的条目拆成字段」，绝不补全、不猜测缺失字段；
拆不出的字段留空并在备注中说明，由后续核验环节处理。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List

DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'<>，；、]+", re.I)
YEAR_RE = re.compile(r"(?<!\d)(19|20)\d{2}(?!\d)")
_NUM_LINE = re.compile(r"^\s*\[?(\d{1,3})[\].、)）]\s*(.*\S)\s*$")
_CJK = re.compile(r"[\u4e00-\u9fff]")
_PUNCT = re.compile(r"[\s\.\,\;\:\!\?\-—_\|\(\)（）\[\]【】「」《》\"'“”‘’/\\]+")

FIELD_ALIASES = {
    "title": ["title", "标题", "题目", "篇名", "文献标题"],
    "authors": ["author", "authors", "作者", "作者列表"],
    "journal": ["journal", "journal_title", "container", "container_title", "刊名", "期刊", "来源", "出处"],
    "year": ["year", "年份", "年", "出版年"],
    "doi": ["doi", "DOI"],
    "volume": ["volume", "卷", "卷期"],
    "pages": ["pages", "page", "页码", "页"],
}


def clean_text(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def title_similarity(a: str, b: str) -> float:
    """标题相似度 0–1：归一化（小写去标点）后的编辑相似度；CJK 用字符级。"""
    from difflib import SequenceMatcher
    na = _PUNCT.sub("", clean_text(a).lower())
    nb = _PUNCT.sub("", clean_text(b).lower())
    if not na or not nb:
        return 0.0
    return round(SequenceMatcher(None, na, nb).ratio(), 4)


def extract_doi(text: str) -> str:
    """从文本抽 DOI：允许括号（如 10.1016/S1875-5364(13)60037-0），只去掉尾部标点与不配对的闭括号。"""
    m = DOI_RE.search(str(text or ""))
    if not m:
        return ""
    doi = m.group(0)
    pairs = {")": "(", "]": "[", "）": "（", "】": "【"}
    while doi and doi[-1] in ".,;:，。；：）]】)":
        ch = doi[-1]
        if ch in pairs and doi.count(pairs[ch]) >= doi.count(ch):
            break
        doi = doi[:-1]
    return doi


def has_cjk(s: str) -> bool:
    return bool(_CJK.search(str(s or "")))


def _blank() -> Dict[str, str]:
    return {"title": "", "authors": "", "journal": "", "year": "", "doi": "", "volume": "", "pages": ""}


def _ref(idx: int, raw: str, fields: Dict[str, str] | None = None) -> Dict[str, Any]:
    r = {"index": idx, "raw": clean_text(raw)}
    r.update(_blank())
    if fields:
        for k, v in fields.items():
            if k in r and v:
                r[k] = clean_text(v)
    if not r["doi"]:
        r["doi"] = extract_doi(r["raw"])
    if not r["year"]:
        m = YEAR_RE.search(r["raw"])
        if m:
            r["year"] = m.group(0)
    return r


def _parse_bibtex(text: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    entries = re.split(r"\n(?=@)", "\n" + text)
    idx = 0
    for ent in entries:
        m = re.match(r"\s*@(\w+)\s*\{\s*([^,]*),", ent)
        if not m:
            continue
        kind = m.group(1).lower()
        fields: Dict[str, str] = {}
        for fm in re.finditer(r"(\w+)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|[\w\-\./]+)", ent, flags=re.S):
            key = fm.group(1).lower()
            val = fm.group(2).strip()
            if val.startswith("{") and val.endswith("}"):
                val = val[1:-1]
            elif val.startswith('"') and val.endswith('"'):
                val = val[1:-1]
            if key in ("title", "author", "journal", "booktitle", "year", "date", "doi", "volume", "pages"):
                fields[key] = clean_text(val)
        if not fields.get("title"):
            continue
        idx += 1
        f = _blank()
        f["title"] = fields.get("title", "")
        f["authors"] = fields.get("author", "").replace(" and ", "; ")
        f["journal"] = fields.get("journal") or fields.get("booktitle") or ""
        f["year"] = (fields.get("year") or fields.get("date", "")[:4] or "")
        f["doi"] = fields.get("doi", "")
        f["volume"] = fields.get("volume", "")
        f["pages"] = fields.get("pages", "")
        raw = f"{f['authors']}. {f['title']}[{kind}]. {f['journal']}, {f['year']}. doi:{f['doi']}"
        out.append(_ref(idx, raw, f))
    return out


def _parse_ris(text: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    cur: Dict[str, List[str]] = {}
    idx = 0

    def flush():
        nonlocal idx, cur
        if not cur:
            return
        f = _blank()
        f["title"] = " ".join(cur.get("TI") or cur.get("T1") or [])
        f["authors"] = "; ".join(cur.get("AU") or cur.get("A1") or [])
        f["journal"] = " ".join(cur.get("JO") or cur.get("JF") or cur.get("T2") or [])
        y = (cur.get("PY") or cur.get("Y1") or [""])[0]
        f["year"] = y[:4]
        f["doi"] = (cur.get("DO") or [""])[0]
        f["volume"] = (cur.get("VL") or [""])[0]
        f["pages"] = ((cur.get("SP") or [""])[0] + ("-" + cur["EP"][0] if cur.get("EP") else "")).strip("-")
        if f["title"]:
            idx += 1
            raw = f"{f['authors']}. {f['title']}. {f['journal']}, {f['year']}. doi:{f['doi']}"
            out.append(_ref(idx, raw, f))
        cur = {}

    for line in text.splitlines():
        line = line.rstrip()
        m = re.match(r"^([A-Z][A-Z0-9])\s{1,2}-\s?(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            flush()
        elif tag == "TY":
            cur = {}
        else:
            cur.setdefault(tag, []).append(val)
    flush()
    return out


_TYPE_MARK = re.compile(r"\[(J|M|D|C|N|R|S|P|A|G|Z|EB/OL|DB/OL|J/OL|M/OL)\]")


def _parse_text_entry(raw: str) -> Dict[str, str]:
    """从一条文本型参考文献里抽字段（GB/T 7714 风格优先，其次是「作者. 标题. 期刊, 年」）。"""
    f = _blank()
    raw = clean_text(raw)
    f["doi"] = extract_doi(raw)
    ym = YEAR_RE.search(raw)
    if ym:
        f["year"] = ym.group(0)
    m = _TYPE_MARK.search(raw)
    if m:
        before = raw[:m.start()]
        # 作者是「. 」之前的部分；标题是其后到 [J] 之前
        parts = re.split(r"\.\s+", before, maxsplit=1)
        if len(parts) == 2:
            f["authors"] = parts[0].strip()
            f["title"] = parts[1].strip(" .")
        else:
            f["title"] = before.strip(" .")
        rest = raw[m.end():].lstrip(". ")
        jm = re.match(r"^(.+?)(?:,\s*(?:19|20)\d{2}.*)?$", rest)
        if jm:
            j = jm.group(1).strip(" .,")
            if re.match(r"^(19|20)\d{2}(\b|\.)", j) or "doi" in j.lower():
                j = ""
            f["journal"] = j
        return f
    # 无 [J] 类型标识：尝试「作者. 标题. 期刊, 年.」
    parts = re.split(r"(?<=[a-zA-Z0-9\.])\s*\.\s+", raw)
    if len(parts) >= 2 and len(parts[1]) >= 8:
        f["authors"] = parts[0].strip()
        f["title"] = parts[1].strip(" .")
        if len(parts) >= 3:
            f["journal"] = re.split(r",\s*(?:19|20)\d{2}", parts[2])[0].strip(" .")
    return f


_DOI_LINE = re.compile(r"^\s*(?:https?://(?:dx\.)?doi\.org/|doi\s*[:：]\s*)?(10\.\d{4,9}/\S+)\s*$", re.I)


def is_doi_line(line: str) -> bool:
    """判断一行是否只是“裸 DOI”（支持 doi: 前缀与 doi.org 链接）。"""
    return bool(_DOI_LINE.match((line or "").strip()))


def _doi_line_value(line: str) -> str:
    m = _DOI_LINE.match((line or "").strip())
    if not m:
        return ""
    d = m.group(1).strip()
    while d and d[-1] in ".,;:，。；：）)":
        d = d[:-1]
    return d.lower()


def _parse_bibtex_or_lines(text: str) -> List[Dict[str, Any]]:
    if re.search(r"@\w+\s*\{", text):
        return _parse_bibtex(text)
    lines = [l.rstrip() for l in text.replace("\r\n", "\n").split("\n")]
    out: List[Dict[str, Any]] = []
    buf: List[str] = []
    cur_idx = 0
    started = False

    def flush():
        nonlocal buf, cur_idx, started
        if buf:
            raw = " ".join(x.strip() for x in buf if x.strip())
            if raw:
                out.append(_ref(cur_idx, raw, _parse_text_entry(raw)))
        buf = []

    for line in lines:
        if not line.strip():
            continue
        if re.match(r"^\s*#+\s*参考", line) or re.match(r"^\s*参考文献[:：]?\s*$", line.strip()):
            continue
        if is_doi_line(line):
            # 纯 DOI 清单（每行一个 DOI）：不能走“编号行”逻辑，否则 "10.1038/..." 会被当成第 10 条
            flush()
            out.append(_ref(len(out) + 1, _doi_line_value(line), {"doi": _doi_line_value(line)}))
            started = False
            continue
        m = _NUM_LINE.match(line)
        if m and (not started or True):
            flush()
            cur_idx = int(m.group(1))
            started = True
            buf = [m.group(2)]
        elif started:
            buf.append(line.strip())
        else:
            # 无编号的纯文本段落：整行/整段当一条
            out.append(_ref(len(out) + 1, line.strip()))
    flush()
    # 编号乱序时重排 index 为出现顺序
    for i, r in enumerate(out, 1):
        r["seq"] = i
    return out


def parse_reference_text(text: str) -> List[Dict[str, Any]]:
    t = (text or "").replace("\ufeff", "")
    if re.search(r"^TY\s{1,2}-", t, flags=re.M):
        return _parse_ris(t)
    if re.search(r"@\w+\s*\{", t):
        return _parse_bibtex(t)
    return _parse_bibtex_or_lines(t)


def _from_table(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    lowered = [{str(k).strip().lower(): v for k, v in row.items()} for row in rows]
    for i, row in enumerate(lowered, 1):
        f = _blank()
        for canon, aliases in FIELD_ALIASES.items():
            for al in aliases:
                if al.lower() in row and str(row[al.lower()]).strip() not in ("", "nan", "None"):
                    f[canon] = str(row[al.lower()]).strip()
                    break
        if not any(f.values()):
            continue
        raw = f"{f['authors']}. {f['title']}. {f['journal']}, {f['year']}. doi:{f['doi']}"
        out.append(_ref(i, raw, f))
    return out


def parse_references(path: str | Path) -> Dict[str, Any]:
    """读取参考文献文件，返回 {refs, format, source}。"""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"找不到参考文献文件：{p}")
    suf = p.suffix.lower()
    notes: List[str] = []
    if suf in (".bib", ".bibtex"):
        refs, fmt = _parse_bibtex(p.read_text(encoding="utf-8", errors="ignore")), "bibtex"
    elif suf == ".ris":
        refs, fmt = _parse_ris(p.read_text(encoding="utf-8", errors="ignore")), "ris"
    elif suf in (".md", ".markdown", ".txt"):
        refs, fmt = parse_reference_text(p.read_text(encoding="utf-8", errors="ignore")), "text"
    elif suf == ".docx":
        from docx import Document
        doc = Document(str(p))
        txt = "\n".join(par.text for par in doc.paragraphs)
        refs, fmt = parse_reference_text(txt), "docx"
    elif suf == ".csv":
        import pandas as pd
        refs, fmt = _from_table(pd.read_csv(p, dtype=str).fillna("").to_dict("records")), "csv"
        notes.append("若为纯编号文本请改用 .txt/.md/.bib；CSV 需含标题/作者/年份/期刊/DOI 等列")
    elif suf in (".xlsx", ".xls"):
        import pandas as pd
        refs, fmt = _from_table(pd.read_excel(p, dtype=str).fillna("").to_dict("records")), "xlsx"
    else:
        raise ValueError(f"不支持的参考文献格式：{suf}（支持 .bib/.ris/.md/.txt/.docx/.csv/.xlsx）")
    for i, r in enumerate(refs, 1):
        r.setdefault("seq", i)
    if not refs:
        notes.append("未解析出任何参考文献条目：请检查是否为编号列表（[1]/1.）、BibTeX 或 RIS 格式")
    return {"refs": refs, "format": fmt, "source": str(p), "notes": notes}


def extract_intext_citations(text: str) -> List[int]:
    """抽取正文里的方括号引用编号：[1]、[1,2]、[1-3]、[1–3]。"""
    nums: List[int] = []
    for m in re.finditer(r"\[([0-9０-９\s,，、\-–—~]+)\]", text or ""):
        body = m.group(1).strip()
        if not body:
            continue
        for part in re.split(r"[,，、]", body):
            part = part.strip().replace("—", "-").replace("–", "-").replace("~", "-")
            if re.fullmatch(r"\d+\s*-\s*\d+", part):
                a, b = [int(x) for x in part.split("-")]
                if 0 < a <= b and b - a < 500:
                    nums.extend(range(a, b + 1))
            elif part.isdigit():
                nums.append(int(part))
    return nums
