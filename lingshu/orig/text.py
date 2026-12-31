"""文本读取与切分（中文优先）：段落、句子、受保护 token。"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Dict, List, Tuple

_CJK = r"\u4e00-\u9fff\u3400-\u4dbf"
_SENT_RE = re.compile(rf"[^{_CJK}。！？!?…\n]*[^。！？!?…\n]*[。！？!?…]+|[^。！？!?…\n]+")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def read_doc_text(path: str | Path) -> Tuple[str, str]:
    """读取 md / txt / docx，返回 (纯文本, 备注)。

    保留段落结构：docx 每段一行；md/txt 保留原始换行。
    读取失败时返回空串 + 可解释备注，不抛异常。
    """
    p = Path(path)
    if not p.exists():
        return "", f"文件不存在：{p}"
    if p.is_dir():
        return "", f"这是目录而非文件：{p}"
    suffix = p.suffix.lower()
    if suffix == ".docx":
        try:
            from docx import Document
        except Exception:
            return "", "未安装 python-docx，无法读取 .docx；请另存为 .txt/.md"
        try:
            doc = Document(str(p))
        except Exception as e:
            return "", f"读取 .docx 失败：{e}"
        lines: List[str] = []
        for para in doc.paragraphs:
            t = (para.text or "").strip()
            if t:
                lines.append(t)
        # 表格内容也纳入（摘要表/结果表常放表格里）
        for tb in getattr(doc, "tables", []) or []:
            for row in tb.rows:
                cells = [c.text.strip() for c in row.cells]
                if any(cells):
                    lines.append(" | ".join(cells))
        return "\n".join(lines), ""
    if suffix in (".md", ".markdown", ".txt", ".csv", ".tex"):
        for enc in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                raw = p.read_text(encoding=enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raw = p.read_text(encoding="utf-8", errors="replace")
        return raw, ""
    return "", f"暂不支持的文本类型：{suffix}（支持 .md / .txt / .docx）"


def split_paragraphs(text: str) -> List[str]:
    """按空行/换行切段，过滤空段与纯 markdown 分隔行。"""
    out: List[str] = []
    for block in re.split(r"\n\s*\n|\n", text):
        b = block.strip()
        if not b:
            continue
        if re.fullmatch(r"[-*_]{3,}|#{1,6}\s*$", b):
            continue
        if b.startswith("```"):
            continue
        out.append(b)
    return out


def split_sentences(text: str) -> List[str]:
    """中文句子切分：以 。！？!?… 结尾；无结尾标点的段落尾句也保留。"""
    out: List[str] = []
    for para in re.split(r"\n+", text):
        para = para.strip()
        if not para:
            continue
        buf = ""
        for seg in re.findall(r"[^。！？!?…]+[。！？!?…]+|[^。！？!?…]+$", para):
            seg = seg.strip()
            if not seg:
                continue
            if len(seg) <= 2 and out and not seg[0].isalnum():
                buf += seg
                continue
            out.append(seg)
    # 处理残留空串
    return [s for s in (x.strip() for x in out) if s]


def tokenize_cjk(text: str) -> List[str]:
    """粗粒度"词"：连续汉字串 / 连续英文数字串 / 单个汉字（单字回落）。"""
    toks = re.findall(rf"[{_CJK}]+|[A-Za-z]+|\d+(?:\.\d+)?%?", text)
    out: List[str] = []
    for t in toks:
        if re.match(rf"[{_CJK}]+$", t):
            if len(t) == 1:
                out.append(t)
            else:
                # 不依赖分词器：按 2 字滑窗给统计用的 token，避免引入 jieba 依赖
                out.extend(t[i:i + 2] for i in range(len(t) - 1))
        else:
            out.append(t.lower())
    return out


def char_count(text: str) -> int:
    """中文字符数 + 英文数字按词计（与常见"字数统计"口径接近）。"""
    cjk = len(re.findall(rf"[{_CJK}]", text))
    words = len(re.findall(r"[A-Za-z]+|\d+(?:\.\d+)?%?", text))
    return cjk + words


def doc_meta(text: str) -> Dict[str, object]:
    paras = split_paragraphs(text)
    sents = split_sentences(text)
    return {"chars": char_count(text), "n_paragraphs": len(paras), "n_sentences": len(sents),
            "sha256_16": sha256_text(text)}
