"""原创性自查报告输出：Markdown / HTML / JSON / 修订稿 docx。"""

from __future__ import annotations

from ..provenance import stamp_file

import datetime as _dt
import html
import json
from pathlib import Path
from typing import Dict, List, Optional

from .. import config
from .text import char_count


def _pct(x: float) -> str:
    return f"{x * 100:.2f}%"


DISCLAIMER = (
    "本报告是**可解释的写作风格自检 + 本地查重自查**，不是官方检测器。知网 AIGC、维普、Turnitin 等"
    "使用未公开的专有模型，任何本地工具都无法复现其百分比；本报告给出的『风格风险分』只用于定位"
    "『哪一段最像模板文、该改哪里』，请勿把它当作官方 AI 率对外声称。"
)


def _feature_rows(style: Dict) -> List[Dict]:
    rows = []
    for f in style["features"]:
        rows.append({"特征": f.label, "当前值": f"{f.value}{f.unit}", "权重": f.weight,
                     "风险(0–1)": round(f.risk, 3), "贡献": round(f.risk * f.weight, 2),
                     "像手的参考端点": f.at_zero, "像模板的参考端点": f.at_one,
                     "建议": f.advice})
    return rows


def _english_summary(doc_name: str, text: str, style: Dict, sim: Dict, dup: Dict,
                     rewrite: Optional[Dict] = None, after_style: Optional[Dict] = None) -> str:
    """由本次真实计算拼出的英文摘要；风格风险分不是官方 AIGC 检测率。"""
    txt = (f"This report documents a local, interpretable writing-style self-check and similarity self-check for "
           f"\"{doc_name}\" ({char_count(text)} characters). The style risk score is {style['score']}/100 "
           f"(band: {style['band']}; confidence: {style['confidence']}), which is a transparent heuristic based on "
           f"{len(style['features'])} features and is NOT an official AIGC-detector percentage. ")
    if after_style:
        txt += f"After rule-based rewriting, the style risk score changed to {after_style['score']}/100 ({after_style['band']}). "
    if sim.get("has_corpus"):
        txt += (f"Local shingle-based similarity check ({sim['shingle']}-character shingles) gave a match ratio of "
                f"{_pct(sim['match_ratio'])} ({sim['matched_chars']}/{sim['total_norm_chars']} normalized characters). ")
    else:
        txt += "No comparison corpus was provided, so the similarity self-check was not performed. "
    txt += (f"Within-document duplicate sentences: {dup.get('n_duplicate_sentences', 0)}. "
            f"High-risk paragraphs: {len(style.get('risky_paragraphs', []))}. ")
    if rewrite:
        txt += (f"Automatic rewriting changed {rewrite['n_changes']} spans with conservation check "
                f"{'passed' if rewrite['protected']['preserved'] else 'failed'} for numbers, Latin terms and citations. ")
    txt += ("The report is a self-check aid for locating template-like passages; it does not replace official "
            "plagiarism/AIGC platforms (CNKI, VIP, Turnitin) or the author's own writing.")
    return txt


def write_reports(out: str | Path, *, doc_name: str, text: str, style: Dict, sim: Dict,
                  dup: Dict, suggestions: List[str], rewrite: Optional[Dict] = None,
                  after_style: Optional[Dict] = None, command: str = "") -> Dict[str, str]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    ts = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    from .text import sha256_text

    data = {
        "tool": "lingshu", "version": config.VERSION, "module": "orig",
        "document": doc_name, "chars": char_count(text), "sha256_16": sha256_text(text),
        "generated_at": ts, "style": {k: v for k, v in style.items() if k != "features"},
        "features": [f.as_dict() for f in style["features"]],
        "similarity": sim, "internal_duplicates": dup,
        "suggestions": suggestions,
        "rewrite": ({"n_changes": rewrite["n_changes"], "protected": rewrite["protected"],
                     "changes": rewrite["changes"], "reverted": rewrite["reverted"]}
                    if rewrite else None),
        "after_style": ({"score": after_style["score"], "band": after_style["band"]}
                        if after_style else None),
        "disclaimer": DISCLAIMER, "command": command,
    }
    jp = out / "orig_report.json"
    jp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---------------- Markdown ----------------
    L: List[str] = []
    L.append(f"# 原创性自查报告 · {doc_name}")
    L.append("")
    L.append(f"> 灵素 Lingshu v{config.VERSION} · orig 模块 · 生成于 {ts} · 字数 {char_count(text)} · "
             f"SHA256 {sha256_text(text)}")
    L.append("")
    L.append(f"> **声明**：{DISCLAIMER}")
    L.append("")
    L.append("## 一、一页速览")
    L.append("")
    L.append("| 指标 | 结果 | 说明 |")
    L.append("| --- | --- | --- |")
    L.append(f"| 风格风险分（0–100） | **{style['score']}**（{style['band']}） | 越高越像模板生成；"
             f"置信度 {style['confidence']} |")
    if after_style:
        d = after_style["score"] - style["score"]
        L.append(f"| 改写后风格风险分 | **{after_style['score']}**（{after_style['band']}） | 较改写前 {d:+.1f} 分 |")
    if sim.get("has_corpus"):
        L.append(f"| 查重自查重复率（{sim['shingle']} 字口径） | **{_pct(sim['match_ratio'])}** | "
                 f"重合 {sim['matched_chars']} / {sim['total_norm_chars']} 字（去标点归一化后） |")
        lo = sim.get("longest")
        L.append(f"| 最长连续重合 | {lo['length'] if lo else 0} 字 | "
                 f"{('来源：' + lo['source']) if lo else '—'} |")
    else:
        L.append("| 查重自查 | 未比对语料 | 用 `--corpus` 提供往届论文/例文/旧稿后可比对 |")
    L.append(f"| 文内重复句 | {dup.get('n_duplicate_sentences', 0)} 句 | "
             f"约占 {_pct(dup.get('approx_dup_ratio', 0.0))} |")
    L.append(f"| 高风险段落 | {len(style.get('risky_paragraphs', []))} 段 | 段落风险 ≥ 55（≥ 60 字的段落） |")
    L.append("")
    L.append(f"**结论**：{style['band_advice']}")
    L.append("")

    L.append("## 二、AI 风格特征明细（可解释）")
    L.append("")
    L.append("| 特征 | 当前值 | 权重 | 风险 0–1 | 贡献 | 像手写的端点 | 像模板的端点 |")
    L.append("| --- | --- | --- | --- | --- | --- | --- |")
    for r in _feature_rows(style):
        L.append(f"| {r['特征']} | {r['当前值']} | {r['权重']} | {r['风险(0–1)']} | {r['贡献']} | "
                 f"{r['像手的参考端点']} | {r['像模板的参考端点']} |")
    L.append("")
    L.append("计算方式：`总分 = Σ(风险 × 权重) / Σ权重 × 100`。风险 0 表示该特征落在『像人写』的参考端点，"
             "1 表示落在『像模板』的参考端点，中间线性插值。端点取自公开的风格学研究经验区间，"
             "不是任何检测器的官方阈值（见 `docs/原创性自检.md`）。")
    L.append("")

    if style.get("risky_paragraphs"):
        L.append("## 三、高风险段落（优先改这些）")
        L.append("")
        for p in style["risky_paragraphs"]:
            L.append(f"- **第 {p['index']} 段**（风险 {p['risk']}，{p['chars']} 字）：{'；'.join(p['reasons'])}")
            L.append(f"  - 预览：{p['preview']}")
        L.append("")

    L.append("## 四、查重自查明细")
    L.append("")
    if sim.get("has_corpus"):
        L.append(f"口径：归一化（去标点/空白，英文小写）后连续 **{sim['shingle']} 字** 相同即命中；"
                 f"重复率 = 命中字符数 / 全文归一化字符数。")
        L.append("")
        if sim.get("by_source"):
            L.append("| 来源 | 重合字数 |")
            L.append("| --- | --- |")
            for k, v in sorted(sim["by_source"].items(), key=lambda x: -x[1]):
                L.append(f"| {k} | {v} |")
            L.append("")
        if sim.get("spans"):
            L.append("| # | 长度 | 来源 | 重合片段（前 60 字） |")
            L.append("| --- | --- | --- | --- |")
            for i, sp in enumerate(sim["spans"][:20], 1):
                sn = sp["snippet"].replace("\n", " ").replace("|", "｜")[:60]
                L.append(f"| {i} | {sp['length']} | {sp['source']} | {sn} |")
            L.append("")
        L.append(f"> {sim['note']}")
    else:
        L.append(f"- {sim['note']}")
    L.append("")

    L.append("## 五、文内自我重复")
    L.append("")
    if dup.get("n_duplicate_sentences"):
        for d in dup["duplicate_list"][:15]:
            L.append(f"- 出现 {d['count']} 次：{d['sentence']}")
    else:
        L.append("- 未发现完全相同的重复句。")
    L.append("")

    L.append("## 六、修改清单（逐条可执行）")
    L.append("")
    for i, s in enumerate(suggestions, 1):
        L.append(f"{i}. {s}")
    L.append("")

    if rewrite:
        L.append("## 七、自动改写结果（初稿，请人工逐条确认）")
        L.append("")
        L.append(f"- 改写处数：{rewrite['n_changes']}；保留的受保护 token：数字 "
                 f"{rewrite['protected']['n_numbers']} 个 / 英文词 {rewrite['protected']['n_latin']} 个 / 引文 "
                 f"{rewrite['protected']['n_citations']} 个；**守恒校验：{'通过' if rewrite['protected']['preserved'] else '未通过'}**")
        if rewrite.get("reverted"):
            L.append(f"- 回滚句子数：{len(rewrite['reverted'])}（原因见下）")
            for r in rewrite["reverted"][:10]:
                L.append(f"  - {r['reason']}：{r['sentence']}")
        L.append("- 改写稿见同目录 `修订稿.md` 与 `修订稿.docx`；改写只调整句法，不改结论与数字。")
        L.append("")
        if rewrite.get("changes"):
            L.append("| 类型 | 改前 | 改后 |")
            L.append("| --- | --- | --- |")
            for c in rewrite["changes"][:25]:
                L.append(f"| {c['type']} | {c['before']} | {c['after']} |")
            L.append("")

    L.append("## 八、复现")
    L.append("")
    L.append("```bash")
    L.append(command or "lingshu orig check --text <文件> --corpus <语料目录>")
    L.append("```")
    L.append("")
    from ..report_standards import ai_compare_rows as _ai_rows, md_table as _md_table, roundtable_rows as _rt_rows
    L.append("## 九、English Summary")
    L.append("")
    L.append(_english_summary(doc_name, text, style, sim, dup, rewrite, after_style))
    L.append("")
    L.append("## 十、圆桌评审（分角色自审）")
    L.append("")
    L.append(_md_table(_rt_rows("orig"), ("角色", "本报告替用户看了什么", "仍需人工判断")))
    L.append("")
    L.append("## 十一、与裸 AI 的对比")
    L.append("")
    L.append(_md_table(_ai_rows("orig"), ("方面", "只用裸 AI 的常见风险", "灵素的做法")))
    L.append("")
    md = out / "原创性自查报告.md"
    md.write_text("\n".join(L), encoding="utf-8")
    stamp_file(md)

    # ---------------- HTML ----------------
    E = html.escape
    h: List[str] = []
    h.append("<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
             "<meta name='viewport' content='width=device-width,initial-scale=1'>"
             f"<title>原创性自查报告 · {E(doc_name)}</title><style>"
             "body{font-family:-apple-system,'Segoe UI','Noto Sans CJK SC',sans-serif;max-width:980px;margin:28px auto;"
             "padding:0 20px;color:#1f2328;line-height:1.7;font-size:14px;background:#fff}"
             "h1{font-size:24px;border-bottom:2px solid #7c3aed;padding-bottom:8px;margin-bottom:4px}"
             "h2{font-size:18px;margin-top:30px;border-left:4px solid #7c3aed;padding-left:10px}"
             ".sub{color:#6b7280;font-size:12.5px;margin-bottom:14px}"
             ".card{background:#f7f5ff;border:1px solid #e4dcfb;border-radius:8px;padding:12px 16px;margin:14px 0}"
             ".warn{background:#fff8e6;border-color:#f0d9a8}"
             ".kpi{display:flex;gap:12px;flex-wrap:wrap;margin:12px 0}"
             ".kpi div{flex:1;min-width:150px;border:1px solid #e4dcfb;border-radius:8px;padding:10px 14px;background:#faf8ff}"
             ".kpi b{display:block;font-size:22px;color:#5b21b6}.kpi span{font-size:12px;color:#6b7280}"
             "table{border-collapse:collapse;width:100%;margin:10px 0;font-size:12px}"
             "th,td{border:1px solid #dde3e0;padding:5px 7px;text-align:left;vertical-align:top}"
             "th{background:#f1eefc}code{background:#f2f4f3;padding:1px 5px;border-radius:3px;font-size:12px}"
             ".bar{height:10px;background:#eee;border-radius:5px;overflow:hidden;margin:6px 0}"
             ".bar i{display:block;height:100%;background:linear-gradient(90deg,#22c55e,#eab308,#ef4444)}"
             "</style></head><body>")
    h.append(f"<h1>原创性自查报告</h1><div class='sub'>{E(doc_name)} · 灵素 Lingshu v{config.VERSION} · "
             f"生成于 {ts} · {char_count(text)} 字 · SHA256 {sha256_text(text)}</div>")
    h.append(f"<div class='card warn'><b>声明</b>：{E(DISCLAIMER)}</div>")
    h.append("<h2>一、一页速览</h2>")
    h.append("<div class='kpi'>")
    h.append(f"<div><b>{style['score']}</b><span>风格风险分（0–100，{E(style['band'])}）</span></div>")
    if after_style:
        h.append(f"<div><b>{after_style['score']}</b><span>改写后风险分</span></div>")
    if sim.get("has_corpus"):
        h.append(f"<div><b>{_pct(sim['match_ratio'])}</b><span>查重自查（{sim['shingle']} 字口径）</span></div>")
        lo = sim.get("longest")
        h.append(f"<div><b>{lo['length'] if lo else 0} 字</b><span>最长连续重合</span></div>")
    h.append(f"<div><b>{dup.get('n_duplicate_sentences', 0)}</b><span>文内重复句</span></div>")
    h.append("</div>")
    h.append(f"<div class='bar'><i style='width:{min(100, max(0, style['score']))}%'></i></div>")
    h.append(f"<p>{E(style['band_advice'])}</p>")
    h.append("<h2>二、AI 风格特征明细（可解释）</h2><table><thead><tr>"
             "<th>特征</th><th>当前值</th><th>权重</th><th>风险 0–1</th><th>贡献</th><th>像手写端点</th><th>像模板端点</th>"
             "</tr></thead><tbody>")
    for r in _feature_rows(style):
        h.append(f"<tr><td>{E(r['特征'])}<div class='sub'>{E(r['建议'])}</div></td><td>{E(str(r['当前值']))}</td>"
                 f"<td>{r['权重']}</td><td>{r['风险(0–1)']}</td><td>{r['贡献']}</td>"
                 f"<td>{r['像手的参考端点']}</td><td>{r['像模板的参考端点']}</td></tr>")
    h.append("</tbody></table><p class='sub'>总分 = Σ(风险×权重)/Σ权重×100；端点为经验参考区间，非检测器官方阈值。</p>")
    if style.get("risky_paragraphs"):
        h.append("<h2>三、高风险段落（优先改这些）</h2><ul>")
        for p in style["risky_paragraphs"]:
            h.append(f"<li><b>第 {p['index']} 段</b>（风险 {p['risk']}，{p['chars']} 字）："
                     f"{E('；'.join(p['reasons']))}<div class='sub'>{E(p['preview'])}</div></li>")
        h.append("</ul>")
    h.append("<h2>四、查重自查明细</h2>")
    if sim.get("has_corpus"):
        h.append(f"<p class='sub'>口径：去标点空白归一小写后连续 {sim['shingle']} 字相同即命中；"
                 f"重复率 = 命中字符 / {sim['total_norm_chars']}。</p>")
        if sim.get("spans"):
            h.append("<table><thead><tr><th>#</th><th>长度</th><th>来源</th><th>重合片段</th></tr></thead><tbody>")
            for i, sp in enumerate(sim["spans"][:20], 1):
                h.append(f"<tr><td>{i}</td><td>{sp['length']}</td><td>{E(sp['source'])}</td>"
                         f"<td>{E(sp['snippet'][:80])}</td></tr>")
            h.append("</tbody></table>")
        h.append(f"<p class='sub'>{E(sim['note'])}</p>")
    else:
        h.append(f"<p>{E(sim['note'])}</p>")
    h.append("<h2>五、文内自我重复</h2>")
    if dup.get("n_duplicate_sentences"):
        h.append("<ul>" + "".join(f"<li>出现 {d['count']} 次：{E(d['sentence'])}</li>"
                                  for d in dup["duplicate_list"][:15]) + "</ul>")
    else:
        h.append("<p>未发现完全相同的重复句。</p>")
    h.append("<h2>六、修改清单（逐条可执行）</h2><ol>")
    h.extend(f"<li>{E(s)}</li>" for s in suggestions)
    h.append("</ol>")
    if rewrite:
        h.append("<h2>七、自动改写结果（初稿，请人工逐条确认）</h2>")
        h.append(f"<p>改写 {rewrite['n_changes']} 处；受保护 token 数字 {rewrite['protected']['n_numbers']} / 英文 "
                 f"{rewrite['protected']['n_latin']} / 引文 {rewrite['protected']['n_citations']}；"
                 f"守恒校验 <b>{'通过' if rewrite['protected']['preserved'] else '未通过'}</b></p>")
        if rewrite.get("changes"):
            h.append("<table><thead><tr><th>类型</th><th>改前</th><th>改后</th></tr></thead><tbody>")
            for c in rewrite["changes"][:25]:
                h.append(f"<tr><td>{E(c['type'])}</td><td>{E(c['before'])}</td><td>{E(c['after'])}</td></tr>")
            h.append("</tbody></table>")
    h.append(f"<h2>八、复现</h2><p><code>{E(command)}</code></p>")
    from ..report_standards import ai_compare_rows as _ai_rows2, html_table as _html_table, roundtable_rows as _rt_rows2
    h.append("<h2>九、English Summary</h2><div class='card'>" +
             E(_english_summary(doc_name, text, style, sim, dup, rewrite, after_style)) + "</div>")
    h.append("<h2>十、圆桌评审（分角色自审）</h2>" +
             _html_table(_rt_rows2("orig"), ("角色", "本报告替用户看了什么", "仍需人工判断")))
    h.append("<h2>十一、与裸 AI 的对比</h2>" +
             _html_table(_ai_rows2("orig"), ("方面", "只用裸 AI 的常见风险", "灵素的做法")))
    h.append("</body></html>")
    hp = out / "原创性自查报告.html"
    hp.write_text("\n".join(h), encoding="utf-8")
    stamp_file(hp)

    result = {"md": str(md), "html": str(hp), "json": str(jp)}

    # ---------------- 修订稿 ----------------
    if rewrite:
        rp = out / "修订稿.md"
        rp.write_text(f"# 修订稿（{doc_name}）\n\n> 由灵素 orig 自动改写生成：只调整句法，数字/英文词/引文已守恒校验。\n"
                      f"> 请人工逐条确认后再使用；改动清单见《原创性自查报告》。\n\n{rewrite['text']}\n",
                      encoding="utf-8")
        stamp_file(rp)
        result["rewrite_md"] = str(rp)
        try:
            from docx import Document
            doc = Document()
            doc.add_heading(f"修订稿 · {doc_name}", level=0)
            doc.add_paragraph("由灵素 orig 自动改写生成：只调整句法，数字/英文词/引文已守恒校验，请人工逐条确认。")
            for para in rewrite["text"].splitlines():
                if para.strip():
                    doc.add_paragraph(para.strip())
            dp = out / "修订稿.docx"
            doc.save(dp)
            stamp_file(dp)
            result["rewrite_docx"] = str(dp)
        except Exception:
            pass
    return result
