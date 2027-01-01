"""参考文献多格式导出（BibTeX → GB/T 7714 / Vancouver / APA 7 / AMA 11）。

只做确定性的字段重排，不调用任何外部服务，也不补写缺失字段；
缺失字段以空值省略而非编造。适用于方法学引用清单投稿前的快速转换，
最终仍需按目标期刊作者指南核对。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

_FIELD_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_\-]*)\s*=\s*")


def _read_value(text: str, i: int) -> tuple:
    """读取 BibTeX 字段值（{...} 或 "..." 或裸词），返回 (value, next_index)。"""
    n = len(text)
    while i < n and text[i].isspace():
        i += 1
    if i >= n:
        return "", i
    if text[i] == "{":
        depth, j, buf = 1, i + 1, []
        while j < n and depth > 0:
            ch = text[j]
            if ch == "{":
                depth += 1
                buf.append(ch)
            elif ch == "}":
                depth -= 1
                if depth > 0:
                    buf.append(ch)
            else:
                buf.append(ch)
            j += 1
        return "".join(buf).strip(), j
    if text[i] == '"':
        j = i + 1
        buf = []
        while j < n and text[j] != '"':
            buf.append(text[j]); j += 1
        return "".join(buf).strip(), j + 1
    j = i
    while j < n and text[j] not in ",\n}":
        j += 1
    return text[i:j].strip(), j


def parse_bib(text: str) -> List[Dict[str, Any]]:
    """极简 BibTeX 解析：返回 [{key, type, fields}]，支持花括号嵌套与字符串值。"""
    entries: List[Dict[str, Any]] = []
    for m in re.finditer(r"@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,", text or ""):
        etype, key = m.group(1).lower(), m.group(2).strip()
        i = m.end()
        n = len(text)
        fields: Dict[str, str] = {}
        while i < n:
            while i < n and text[i] in " \t\r\n,":
                i += 1
            if i >= n or text[i] == "}":
                break
            fm = _FIELD_RE.match(text, i)
            if not fm:
                break
            name = fm.group(1).lower()
            val, j = _read_value(text, fm.end())
            fields[name] = val
            i = j
        entries.append({"key": key, "type": etype, "fields": fields})
    return entries


def _authors_list(field: str) -> List[tuple]:
    """把 BibTeX author 字段转为 [(姓, 名缩写)] 列表；遇到 'others' 单独标记。"""
    out: List[tuple] = []
    for raw in re.split(r"\s+and\s+", field or ""):
        raw = raw.strip()
        if not raw:
            continue
        if raw.lower() in ("others", "et al", "et al."):
            out.append(("__others__", ""))
            continue
        if "," in raw:
            last, first = [x.strip() for x in raw.split(",", 1)]
        else:
            parts = raw.split()
            last, first = parts[-1], " ".join(parts[:-1])
        initials = "".join(p[0] for p in re.split(r"[\s\-]+", first) if p)
        out.append((last, initials))
    return out


def _split_authors(entries_field: str) -> tuple:
    items = _authors_list(entries_field)
    has_others = any(a[0] == "__others__" for a in items)
    items = [a for a in items if a[0] != "__others__"]
    return items, has_others


def _clean_pages(p: str) -> str:
    return re.sub(r"-{1,3}", "-", (p or "").replace("–", "-").strip())


def fmt_gbt(entry: Dict[str, Any]) -> str:
    f = entry["fields"]
    authors, others = _split_authors(f.get("author", ""))
    names = [f"{last.upper()} {ini}" for last, ini in authors]
    if len(names) > 3 or others:
        a = ", ".join(names[:3]) + ", et al"
    elif names:
        a = ", ".join(names)
    else:
        a = "Anon"
    journal = f.get("journal", "") or f.get("booktitle", "")
    year = f.get("year", "")
    vol = f.get("volume", "")
    num = f.get("number", "")
    pages = _clean_pages(f.get("pages", ""))
    tail = f"{journal}, {year}" if journal else f"{year}"
    if vol:
        tail += f", {vol}"
        if num:
            tail += f"({num})"
    if pages:
        tail += f": {pages}"
    doi = f.get("doi", "")
    s = f"{a}. {f.get('title', '')}[J]. {tail}."
    if doi:
        s += f" DOI: {doi}."
    return s


def fmt_vancouver(entry: Dict[str, Any]) -> str:
    f = entry["fields"]
    authors, others = _split_authors(f.get("author", ""))
    names = [f"{last} {ini}" for last, ini in authors]
    if len(names) > 6 or others:
        a = ", ".join(names[:6]) + ", et al"
    else:
        a = ", ".join(names)
    journal = f.get("journal", "")
    year, vol, num, pages = f.get("year", ""), f.get("volume", ""), f.get("number", ""), _clean_pages(f.get("pages", ""))
    s = f"{a}. {f.get('title', '')}. {journal}. {year}"
    if vol:
        s += f";{vol}"
        if num:
            s += f"({num})"
    if pages:
        s += f":{pages}"
    s = s.rstrip() + "."
    if f.get("doi"):
        s += f" doi:{f['doi']}."
    return s


def fmt_apa(entry: Dict[str, Any]) -> str:
    f = entry["fields"]
    authors, others = _split_authors(f.get("author", ""))
    names = []
    for last, ini in authors:
        initials = " ".join(f"{ch}." for ch in ini)
        names.append(f"{last}, {initials}" if initials else last)
    if others or len(names) > 20:
        a = ", ".join(names[:19]) + ", et al."
    elif len(names) > 1:
        a = ", ".join(names[:-1]) + ", & " + names[-1]
    elif names:
        a = names[0]
    else:
        a = "Anonymous"
    journal = f.get("journal", "") or f.get("booktitle", "")
    year = f.get("year", "")
    vol, num, pages = f.get("volume", ""), f.get("number", ""), _clean_pages(f.get("pages", ""))
    title = f.get("title", "").rstrip(".")
    s = f"{a} ({year}). {title}."
    if journal:
        s += f" {journal}"
        if vol:
            s += f", {vol}"
            if num:
                s += f"({num})"
        if pages:
            s += f", {pages}"
        s = s.rstrip() + "."
    else:
        if pages:
            s += f" {pages}."
    if f.get("doi"):
        s += f" https://doi.org/{f['doi']}"
    return re.sub(r"\s+", " ", s).strip()


def fmt_ama(entry: Dict[str, Any]) -> str:
    f = entry["fields"]
    authors, others = _split_authors(f.get("author", ""))
    names = [f"{last} {ini}" for last, ini in authors]
    if len(names) > 6 or others:
        a = ", ".join(names[:3]) + ", et al"
    else:
        a = ", ".join(names)
    journal = f.get("journal", "")
    year, vol, num, pages = f.get("year", ""), f.get("volume", ""), f.get("number", ""), _clean_pages(f.get("pages", ""))
    title = f.get("title", "").rstrip(".")
    if journal:
        s = f"{a}. {title}. {journal}. {year}"
        if vol:
            s += f";{vol}"
            if num:
                s += f"({num})"
        if pages:
            s += f":{pages}"
        s = s.rstrip() + "."
    else:
        bt = f.get("booktitle", "")
        s = f"{a}. {title}." + (f" In: {bt}." if bt else "") + (f" {year}:{pages}." if pages else f" {year}.")
    if f.get("doi"):
        s += f" doi:{f['doi']}"
    return re.sub(r"\s+", " ", s).strip()


def styles_to_markdown(bib_text: str, numbered: bool = True) -> str:
    entries = parse_bib(bib_text)
    lines = [
        "# 参考文献多格式导出（由 references.bib 自动转换）",
        "",
        "> 仅做字段重排，不补写缺失字段；pages 统一用连字符，BCP 规则以目标期刊 Guide for Authors 为准。",
        "",
    ]
    if not entries:
        lines.append("（references.bib 为空，未生成任何格式。）")
        return "\n".join(lines) + "\n"
    styles = [("GB/T 7714-2015 顺序编码制", fmt_gbt),
              ("Vancouver (ICMJE)", fmt_vancouver),
              ("APA 7th", fmt_apa),
              ("AMA 11th", fmt_ama)]
    for i, (name, fn) in enumerate(styles, start=1):
        lines.append(f"## {i}. {name}")
        lines.append("")
        for j, e in enumerate(entries, start=1):
            body = fn(e)
            lines.append(f"[{j}] {body}" if numbered else body)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
