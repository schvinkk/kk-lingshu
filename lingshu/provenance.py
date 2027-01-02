"""原创标识与防伪水印（schvinkk / kk-lingshu）。

三层标识：
1. 可见页脚/声明：所有导出的报告（Markdown / HTML / DOCX / 文本）末尾追加品牌行；
2. 不可见零宽水印：把 `LINGSHU|schvinkk|kk-lingshu|vX|NONCOMMERCIAL` 用 U+200B/U+200C 编码嵌入文本末尾；
3. 文件元数据：DOCX generator metadata（不覆盖研究者作者字段）、keywords/comments、HTML meta/comment。

授权立场：灵素 Lingshu 采用自拟《灵素 Lingshu 非商业使用许可 1.0》（Lingshu Non-Commercial License 1.0，全文见仓库 LICENSE）——
个人学习、教学、科研、公益与免费帮他人审核/修改均可；**禁止任何形式的收费、转售、付费代写/代做**。
本模块只做来源标识与校验，不限制合法非商业使用。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Optional

from .config import APP_NAME, VERSION

BRAND = f"灵素 {APP_NAME}"

AUTHOR = "Schvinkk"
AUTHOR_ALIASES = ("Schvinkk", "ZFluentK")
AUTHOR_LINE = "Schvinkk · ZFluentK"
AUTHOR_TAG = "Schvinkk+ZFluentK"
REPO_URL = "https://github.com/schvinkk/kk-lingshu"
PROFILE_URL = "https://github.com/schvinkk"
CONTACT_EMAIL = "schvinkk@qq.com"
REPO_SLUG = "schvinkk/kk-lingshu"
PROVENANCE_ID = "LS-SCHVINKK"
LICENSE_NAME = "Lingshu Non-Commercial License 1.0"
LICENSE_SHORT = "非商业使用许可（禁止收费 / 转售 / 付费代写）"
POLICY_LINE = (f"{BRAND}（{REPO_SLUG}）v{VERSION} · 原创作者 {AUTHOR_LINE} · 原创标识 {PROVENANCE_ID} · "
               "非商业使用许可：可免费用于个人学习、教学、科研与免费帮助他人；禁止收费、转售、付费代写/代做。")
VISIBLE_MD_FOOTER = f"\n\n---\n\n> {POLICY_LINE}\n> 官方仓库：{REPO_URL} ｜ 联系作者/申请授权：{CONTACT_EMAIL}（主页 {PROFILE_URL}）｜ 许可见 LICENSE ｜ 发现倒卖/冒名请邮件举报。\n"

_ZERO, _ONE, _FRAME = "\u200b", "\u200c", "\u2063"


def payload(version: Optional[str] = None) -> str:
    return f"LINGSHU|{AUTHOR_TAG}|{REPO_SLUG}|v{version or VERSION}|NONCOMMERCIAL"


def encode_invisible(text: str) -> str:
    bits = "".join(f"{b:08b}" for b in text.encode("utf-8"))
    return _FRAME + bits.replace("0", _ZERO).replace("1", _ONE) + _FRAME


def decode_invisible(text: str) -> Optional[str]:
    m = re.search(re.escape(_FRAME) + r"([\u200b\u200c]+)" + re.escape(_FRAME), text or "")
    if not m:
        return None
    bits = m.group(1).replace(_ZERO, "0").replace(_ONE, "1")
    if len(bits) % 8:
        return None
    try:
        return bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)).decode("utf-8")
    except Exception:  # noqa: BLE001
        return None


def stamp_text(text: str, *, visible: bool = True) -> str:
    """给纯文本/占位符类内容追加可见页脚与不可见水印（幂等）。"""
    if _FRAME in text and "LINGSHU|" in decode_invisible(text):
        return text
    out = text
    if visible:
        if POLICY_LINE not in out:
            out = out.rstrip() + VISIBLE_MD_FOOTER
    return out + encode_invisible(payload())


def html_footer(visible: bool = True) -> str:
    meta = (f'<meta name="generator" content="{BRAND} v{VERSION} ({REPO_SLUG})">\n'
            f'<meta name="copyright" content="{AUTHOR} — {LICENSE_NAME}; noncommercial use only; resale prohibited">\n')
    body = ""
    if visible:
        body += (f'\n<footer data-provenance="{PROVENANCE_ID}" style="margin-top:24px;padding:12px 0;'
                 f'border-top:1px solid #e5e7eb;font-size:12px;color:#6b7280;">'
                 f'由 {BRAND}（{REPO_SLUG}）v{VERSION} 生成 · 原创作者 {AUTHOR_LINE} · 原创标识 {PROVENANCE_ID} · '
                 f'非商业使用许可：可免费用于个人学习/教学/科研与免费帮助他人；禁止收费、转售、付费代写。</footer>\n'
                 f'<!-- LINGSHU-PROVENANCE {AUTHOR_TAG} {REPO_SLUG} v{VERSION} NONCOMMERCIAL -->')
    return meta, body + encode_invisible(payload())


def stamp_html(html: str, *, visible: bool = True) -> str:
    if "LINGSHU-PROVENANCE" in html or (decode_invisible(html) or "").startswith("LINGSHU|"):
        return html
    if "LS-SCHVINKK" in html:
        meta = html_footer(False)[0]
        body = "\n<!-- LINGSHU-PROVENANCE " + f"{AUTHOR} {REPO_SLUG} v{VERSION} NONCOMMERCIAL -->\n" + encode_invisible(payload())
    else:
        meta, body = html_footer(visible)
    out = html
    if re.search(r"</head>", out, flags=re.I):
        out = re.sub(r"</head>", meta + "</head>", out, count=1, flags=re.I)
    else:
        out = meta + out
    if re.search(r"</body>", out, flags=re.I):
        out = re.sub(r"</body>", body + "\n</body>", out, count=1, flags=re.I)
    else:
        out = out + body
    return out


def stamp_docx(doc: Any, *, visible: bool = True) -> Any:
    """设置 DOCX 核心属性并在页脚段落追加可见声明（不破坏正文）。"""
    try:
        cp = doc.core_properties
        # Preserve the document author: it belongs to the researcher or document owner, not the software generator.
        cp.last_modified_by = f"{BRAND} v{VERSION}"
        # OOXML core-properties comments are limited to 255 characters.
        generator_note = (f"Lingshu v{VERSION}; {REPO_URL}; {AUTHOR_LINE}; "
                          f"{PROVENANCE_ID}; non-commercial use.")
        existing_comments = (cp.comments or "").strip()
        if generator_note not in existing_comments:
            separator = "\n" if existing_comments else ""
            available = max(0, 255 - len(existing_comments) - len(separator))
            if available:
                cp.comments = (existing_comments + separator + generator_note[:available])
        kw = cp.keywords or ""
        if PROVENANCE_ID not in kw:
            cp.keywords = (kw + "; " if kw else "") + f"Lingshu; Schvinkk; ZFluentK; kk-lingshu; {PROVENANCE_ID}; NONCOMMERCIAL"
        existing = "\n".join(x.text for x in doc.paragraphs[-8:])
        if visible and PROVENANCE_ID not in existing:
            doc.add_paragraph(POLICY_LINE + f" 官方仓库：{REPO_URL}")
        if _FRAME not in existing:
            doc.add_paragraph(encode_invisible(payload()))
    except Exception:  # noqa: BLE001
        pass
    return doc


def stamp_file(path: Path, *, visible: bool = True) -> Optional[Path]:
    """按扩展名给已导出的报告文件追加原创标识（幂等；不改 CSV/JSON 数据）。"""
    p = Path(path)
    if not p.exists() or not p.is_file():
        return None
    suf = p.suffix.lower()
    try:
        if suf in (".md", ".txt", ".markdown"):
            s = p.read_text("utf-8")
            if POLICY_LINE not in s or decode_invisible(s) is None:
                p.write_text(stamp_text(s, visible=visible), "utf-8")
        elif suf in (".html", ".htm"):
            s = p.read_text("utf-8")
            p.write_text(stamp_html(s, visible=visible), "utf-8")
        elif suf == ".docx":
            from docx import Document
            doc = Document(str(p))
            if POLICY_LINE not in "\n".join(x.text for x in doc.paragraphs[-5:]):
                stamp_docx(doc, visible=visible)
                doc.save(str(p))
        return p
    except Exception:  # noqa: BLE001
        return None


def detect_provenance(path: Path) -> Dict[str, Any]:
    """校验一个文件是否带灵素原创标识：返回 found/visible/invisible/payload/author/version。"""
    p = Path(path)
    res: Dict[str, Any] = {"file": str(p), "found": False, "visible": False, "invisible": None,
                           "author": None, "version": None, "license": LICENSE_NAME,
                           "official": REPO_URL}
    if not p.exists():
        res["error"] = "文件不存在"
        return res
    suf = p.suffix.lower()
    text = ""
    meta = ""
    if suf == ".docx":
        try:
            from docx import Document
            doc = Document(str(p))
            text = "\n".join(x.text for x in doc.paragraphs)
            cp = doc.core_properties
            meta = " ".join(str(x or "") for x in (cp.author, cp.keywords, cp.comments))
        except Exception as exc:  # noqa: BLE001
            res["error"] = str(exc)
            return res
    else:
        try:
            raw = p.read_bytes()
            text = raw.decode("utf-8", errors="ignore")
        except Exception as exc:  # noqa: BLE001
            res["error"] = str(exc)
            return res
    inv = decode_invisible(text + meta)
    res["visible"] = (POLICY_LINE in text) or (PROVENANCE_ID in text) or (PROVENANCE_ID in meta) or ("LINGSHU-PROVENANCE" in text)
    res["invisible"] = inv
    res["found"] = bool(inv or res["visible"])
    tag = inv or ("LINGSHU|" + AUTHOR_TAG + "|" + REPO_SLUG if res["visible"] else "")
    m = re.search(r"LINGSHU\|([^|]+)\|([^|]+)\|v([^|]+)\|([A-Z]+)", tag)
    if m:
        res["author"], res["repo"], res["version"], res["usage"], res["payload"] = m.group(1), m.group(2), m.group(3), m.group(4), m.group(0)
    res["verdict"] = ("正版灵素生成物（Schvinkk · ZFluentK / kk-lingshu）" if res["found"] and res.get("author") and all(x in res["author"] for x in ("Schvinkk", "ZFluentK"))
                      else ("带灵素可见标识但缺少不可见水印（可能被二次编辑）" if res["found"] else "未检出灵素原创标识（非灵素生成或被清除水印）"))
    return res


def provenance_report(path: Path) -> str:
    r = detect_provenance(path)
    lines = [
        "灵素 Lingshu 原创标识核验",
        f"文件：{r['file']}",
        f"结果：{'检出' if r['found'] else '未检出'}",
        f"结论：{r.get('verdict', '')}",
        f"可见标识：{'有' if r['visible'] else '无'}",
        f"不可见水印：{r.get('invisible') or '无'}",
        f"作者/仓库/版本/用途：{r.get('author') or '—'} / {r.get('repo') or '—'} / v{r.get('version') or '—'} / {r.get('usage') or '—'}",
        f"官方仓库：{REPO_URL}",
        f"许可：{LICENSE_NAME}（{LICENSE_SHORT}）",
    ]
    if r.get("error"):
        lines.append(f"错误：{r['error']}")
    return "\n".join(lines)
