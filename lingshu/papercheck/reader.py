"""论文读取器：把 .docx / .md / .txt / .pdf 读成统一的段落 + 表格结构，供反向核查规则使用。"""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import List


@dataclass
class Table:
    index: int
    caption: str = ""
    rows: List[List[str]] = field(default_factory=list)

    @property
    def header(self) -> List[str]:
        return self.rows[0] if self.rows else []


@dataclass
class PaperDoc:
    path: str
    text: str
    paragraphs: List[str] = field(default_factory=list)
    tables: List[Table] = field(default_factory=list)
    source: str = "txt"


_CAPTION_MAX = 80


def _clean(s: str) -> str:
    return re.sub(r"[ \t\u3000]+", " ", (s or "").replace("\n", " ")).strip()


def _is_caption(s: str) -> bool:
    s = _clean(s)
    return bool(s) and len(s) <= _CAPTION_MAX and re.match(r"^(续)?表\s*[0-9一二三四五六七八九十]", s) is not None


# ------------------------------------------------------------------ docx
def _read_docx(path: Path) -> PaperDoc:
    try:
        from docx import Document  # type: ignore
        from docx.table import Table as DocxTable  # type: ignore
        from docx.text.paragraph import Paragraph  # type: ignore
    except Exception as exc:  # pragma: no cover
        raise RuntimeError("读取 .docx 需要 python-docx，请先安装或另存为 .txt") from exc
    doc = Document(str(path))
    paragraphs: List[str] = []
    tables: List[Table] = []
    last_para = ""
    body = doc.element.body
    for child in body.iterchildren():
        tag = str(child.tag)
        if tag.endswith("}p"):
            p = Paragraph(child, doc)
            txt = _clean(p.text)
            if txt:
                paragraphs.append(txt)
                last_para = txt
        elif tag.endswith("}tbl"):
            t = DocxTable(child, doc)
            rows = []
            for r in t.rows:
                cells = [_clean(c.text) for c in r.cells]
                rows.append(cells)
            if len(rows) >= 2:
                cap = last_para if _is_caption(last_para) else ""
                tables.append(Table(index=len(tables) + 1, caption=cap, rows=rows))
                last_para = ""
    text = "\n".join(paragraphs)
    return PaperDoc(path=str(path), text=text, paragraphs=paragraphs, tables=tables, source="docx")


# ------------------------------------------------------------------ md / txt
def _parse_pipe_table(lines: List[str]) -> List[List[str]]:
    rows = []
    for ln in lines:
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c or "--") for c in cells):
            continue
        rows.append(cells)
    return rows


def _read_text(path: Path, source: str) -> PaperDoc:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    paragraphs: List[str] = []
    tables: List[Table] = []
    lines = raw.splitlines()
    i = 0
    last_para = ""
    # 支持“===== TABLES =====”之后由本项目提取工具输出的 --- table N (RxC) --- 区块
    extractor_tables = "--- table 1 (" in raw
    if extractor_tables:
        body = raw.split("===== TABLES =====", 1)
        head = body[0] if body else raw
        tail = body[1] if len(body) > 1 else ""
        paragraphs = [ln.strip() for ln in head.splitlines() if ln.strip()]
        last_para = paragraphs[-1] if paragraphs else ""
        blocks = re.split(r"\n?--- table\s+\d+\s*\(\d+x\d+\)\s*---\n?", tail)
        for blk in blocks[1:]:
            rows = []
            for ln in blk.strip("\n").splitlines():
                if not ln.strip() or ln.startswith("--- table"):
                    if rows:
                        break
                    continue
                rows.append([c.strip() for c in ln.split("|")])
            if len(rows) >= 2:
                cap = last_para if _is_caption(last_para) else ""
                # 若表格标题不在正文最后一行，用表格块之前最近的标题行
                tables.append(Table(index=len(tables) + 1, caption=cap, rows=rows))
                last_para = ""
        # 提取文本模式：去掉正文里混入的表格行（已结构化）并不再重复处理
        text = "\n".join(p.strip() for p in raw.split("===== TABLES =====")[0].splitlines() if p.strip())
        return PaperDoc(path=str(path), text=text, paragraphs=paragraphs, tables=tables, source=source)
    while i < len(lines):
        ln = lines[i]
        if ln.count("|") >= 2 and i + 1 < len(lines) and re.search(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", lines[i + 1]):
            start = i
            while i < len(lines) and lines[i].count("|") >= 2:
                i += 1
            rows = _parse_pipe_table(lines[start:i])
            if len(rows) >= 2:
                cap = last_para if _is_caption(last_para) else ""
                tables.append(Table(index=len(tables) + 1, caption=cap, rows=rows))
                last_para = ""
            continue
        s = ln.strip()
        if s:
            paragraphs.append(s)
            last_para = s
        i += 1
    text = "\n".join(paragraphs)
    return PaperDoc(path=str(path), text=text, paragraphs=paragraphs, tables=tables, source=source)


# ------------------------------------------------------------------ pdf
PDF_TABLE_HINTS = (
    "支持度", "置信度", "提升度", "频次", "频率", "例数", "显效", "有效", "无效", "总有效率",
    "密度", "增长率", "增长幅度", "改善值", "降低值", "治疗前", "治疗后", "株重", "出苗率",
    "中药名称", "药材", "处方群", "组别", "处理", "均值", "标准差", "P值", "t值",
)


def _strict_pdf_table(rows: List[List[str]]) -> bool:
    """PDF 表格准入：必须像“真表格”，否则宁可丢弃。

    条件：≥3 行；表头命中 ≥2 个统计关键词；数据行非空单元格数众数 ≥2 且占比 ≥0.7；
    至少 2 列在 ≥60% 数据行中是纯数字。
    """
    if len(rows) < 3:
        return False
    header = rows[0]
    hits = sum(1 for c in header if any(h in c for h in PDF_TABLE_HINTS))
    if hits < 2:
        return False
    data = [r for r in rows[1:] if any(c for c in r)]
    if len(data) < 2:
        return False
    from collections import Counter
    counts = Counter(len([c for c in r if c]) for r in data)
    mode, n_mode = counts.most_common(1)[0]
    if mode < 2 or n_mode / len(data) < 0.7:
        return False
    numeric_cols = 0
    width = max(len(r) for r in rows)
    for ci in range(width):
        vals = [r[ci] for r in data if ci < len(r) and r[ci]]
        if not vals:
            continue
        num = sum(1 for v in vals if re.fullmatch(r"-?\d+(?:\.\d+)?\s*%?", v.replace(",", "")))
        if num / len(vals) >= 0.6:
            numeric_cols += 1
    return numeric_cols >= 2


def _read_pdf(path: Path) -> PaperDoc:
    try:
        import pdfplumber  # type: ignore
    except Exception as exc:  # pragma: no cover
        raise RuntimeError("读取 .pdf 需要 pdfplumber；可先转换为 .docx/.txt") from exc
    paras: List[str] = []
    tables: List[Table] = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            txt = page.extract_text() or ""
            for ln in txt.splitlines():
                s = ln.strip()
                if s:
                    paras.append(s)
            # PDF 的表格抽取在不同排版下极不稳定（列错位、公式碎片会被误认为合计行）。
            # 为保证“零误报”，只有通过严格校验（表头含统计关键词 + 列数一致 + 数值列占比高）
            # 的表才参与表级规则；其余一律丢弃，宁可漏检也不误伤。
            try:
                for tbl in page.extract_tables() or []:
                    rows = [[_clean(c or "") for c in row] for row in tbl if row and any(c for c in row)]
                    if _strict_pdf_table(rows):
                        tables.append(Table(index=len(tables) + 1, caption="", rows=rows))
            except Exception:
                continue
    return PaperDoc(path=str(path), text="\n".join(paras), paragraphs=paras, tables=tables, source="pdf")


def load_paper(path) -> PaperDoc:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"找不到论文文件：{p}")
    suf = p.suffix.lower()
    if suf == ".docx":
        return _read_docx(p)
    if suf == ".pdf":
        return _read_pdf(p)
    if suf in (".md", ".txt"):
        return _read_text(p, suf.lstrip("."))
    if suf == ".doc":
        raise RuntimeError("不支持旧版 .doc，请另存为 .docx 或 .txt")
    raise RuntimeError(f"不支持的论文格式：{suf}")
