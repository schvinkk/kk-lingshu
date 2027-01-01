"""开放获取报告输出：Markdown / HTML / CSV / manifest。"""
from __future__ import annotations

from ..provenance import stamp_file

import csv
import html
import json
from pathlib import Path
from typing import Dict, List

from ..config import APP_NAME, VERSION
from .lookup import OA_STATUS_CN


def _rows(res: Dict) -> List[Dict]:
    return res["results"]


def write_csv(res: Dict, path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["序号", "标题", "DOI", "OA 状态", "免费全文链接", "PDF 链接", "落地页", "许可", "来源", "说明"])
        for r in _rows(res):
            w.writerow([r["index"], r["title"] or r["matched_title"], r["doi"],
                        OA_STATUS_CN.get(r["oa_status"], r["oa_status"]),
                        r["paper_url"], r["pdf_url"], r["landing_url"], r["license"], r["oa_source"], r["note"]])


def english_summary(res: Dict) -> str:
    s = res["summary"]
    return (
        f"This report locates legal open-access full texts for {s['n_refs']} references: "
        f"{s['n_oa']} open access, {s['n_closed']} closed, {s['n_not_matched']} not matched and "
        f"{s['n_error']} query errors. Links are taken only from public OpenAlex / Europe PMC / Semantic Scholar "
        "records; the workflow does not bypass paywalls, and closed items are accompanied by legitimate access "
        "routes (institutional subscription, interlibrary loan, or contacting the corresponding author). "
        "Network failures are reported as errors rather than as closed access; the manifest records OA status, "
        "source and license for every item."
    )


def render_md(res: Dict) -> str:
    s = res["summary"]
    lines = [f"# 开放获取（OA）全文定位报告", "",
             f"- 工具：{APP_NAME} Lingshu v{VERSION} · `lingshu oa`",
             f"- 生成时间：{res['meta']['generated_at']}",
             f"- 文献来源：`{res['meta']['refs_path'] or '命令行 --doi'}`（共 {s['n_refs']} 条）",
             f"- **已找到合法免费全文：{s['n_oa']} / {s['n_refs']} 条**｜闭源 {s['n_closed']}｜未匹配 {s['n_not_matched']}｜查询失败 {s['n_error']}", "",
             "> " + res["declaration"], "", "## 一、可直接免费阅读/下载的全文", ""]
    oa = [r for r in _rows(res) if r["is_oa"] and r["paper_url"]]
    if not oa:
        lines.append("本次未找到合法免费全文（中文闭源期刊较常见）。可尝试：① 机构订阅；② 馆际互借；③ 给通讯作者发邮件索取，并说明用途。")
    for r in oa:
        tag = OA_STATUS_CN.get(r["oa_status"], r["oa_status"])
        lines.append(f"- **[{r['index']}] {r['title'] or r['matched_title']}**（{r['oa_status']} · {tag}）")
        lines.append(f"  - 免费全文：{r['paper_url']}")
        if r["pdf_url"] and r["pdf_url"] != r["paper_url"]:
            lines.append(f"  - PDF：{r['pdf_url']}")
        lines.append(f"  - DOI：{r['doi_url'] or '无'}｜来源：{r['oa_source']}｜许可：{r['license'] or '未标注'}")
    lines += ["", "## 二、未找到免费全文的条目（建议走正规渠道）", ""]
    closed = [r for r in _rows(res) if not r["is_oa"]]
    if not closed:
        lines.append("无。")
    for r in closed:
        lines.append(f"- [{r['index']}] {r['title'] or r['matched_title'] or r['doi']}：{r['doi_url'] or '无 DOI'} —— {r['note']}")
    guides = res.get("retrieval_guides") or []
    if closed and guides:
        lines += ["", "### 正规获取途径（不绕过付费墙）", "",
                  "| 渠道 | 怎么用 | 说明 |", "| --- | --- | --- |"]
        for g in guides:
            how = g["how"] + (f"（{g['url']}）" if g.get("url") else "")
            lines.append(f"| {g['channel']} | {how} | {g['note']} |")
    lines += ["", "## 三、说明与边界", ""]
    for x in res["limitations"]:
        lines.append(f"- {x}")
    lines += ["", "## 四、圆桌评审（分角色自审）", "",
              "- **图书馆员**：只采信 OpenAlex / Europe PMC 公开记录里的链接，逐条标出来源；查不到就写未发现，不给假链接。",
              "- **科研诚信专员**：只走合法 OA 渠道，不碰 Sci-Hub 之类盗版；绿色 OA 标出“可能是接受稿”，提醒核对版本。",
              "- **作者/读者**：报告第一条就是“可直接免费看的链接”，节省的是找全文的时间，而不是花高价买文献。",
              "- **开发视角**：两个免费公开 API，无需密钥；结果可复现（保存 manifest）；网络失败记为 error 不当成闭源。", "",
              "## 五、与裸 AI 的对比", "",
              "| 维度 | 直接问大模型 | 灵素 `lingshu oa` |",
              "|---|---|---|",
              "| 链接真实性 | 可能编出不存在的 PDF 链接 | 只用 OpenAlex / Europe PMC / Semantic Scholar 返回的链接 |",
              "| 覆盖面 | 靠记忆，新文献/中文文献易漏 | 三源实时查询；闭源条目给正规获取途径表 |",
              "| 隐私与合规 | 需上传文献清单 | 纯本机运行，只发 DOI/标题到公开 API |",
              "| 可核查 | 无记录 | manifest 保存每条的 OA 状态、来源与许可 |", "",
              "## 六、English Summary", "", english_summary(res), ""]
    return "\n".join(lines)


def render_html(res: Dict) -> str:
    s = res["summary"]
    oa = [r for r in _rows(res) if r["is_oa"] and r["paper_url"]]
    closed = [r for r in _rows(res) if not r["is_oa"]]
    cards = []
    for r in oa:
        cards.append(f"""<div class="card oa"><div class="h"><span class="idx">[{html.escape(str(r['index']))}]</span><b>{html.escape(r['title'] or r['matched_title'])}</b></div>
<div><a class="btn" href="{html.escape(r['paper_url'])}" target="_blank" rel="noopener">打开免费全文</a>
{f'<a class="btn alt" href="{html.escape(r["pdf_url"])}" target="_blank" rel="noopener">PDF</a>' if r['pdf_url'] and r['pdf_url'] != r['paper_url'] else ''}
<a class="btn alt" href="{html.escape(r['doi_url'])}" target="_blank" rel="noopener">DOI</a></div>
<p class="meta">{html.escape(OA_STATUS_CN.get(r['oa_status'], r['oa_status']))}｜来源：{html.escape(r['oa_source'] or '-')}｜许可：{html.escape(r['license'] or '未标注')}｜{html.escape(r['year'] or '')} {html.escape(r['venue'] or '')}</p></div>""")
    if not oa:
        cards.append('<p>本次未找到合法免费全文（中文闭源期刊较常见）。可尝试机构订阅、馆际互借，或礼貌联系通讯作者索取。</p>')
    cl = []
    for r in closed:
        cl.append(f"<li>[{html.escape(str(r['index']))}] {html.escape(r['title'] or r['matched_title'] or r['doi'])}：{html.escape(r['doi_url'] or '无 DOI')} —— {html.escape(r['note'])}</li>")
    lims = "".join(f"<li>{html.escape(x)}</li>" for x in res["limitations"])
    gs = res.get("retrieval_guides") or []
    guides_html = ""
    if closed and gs:
        grows = "".join(
            f"<tr><td><b>{html.escape(g['channel'])}</b></td><td>{html.escape(g['how'])}"
            + (f"<br><code>{html.escape(g['url'])}</code>" if g.get("url") else "")
            + f"</td><td>{html.escape(g['note'])}</td></tr>" for g in gs)
        guides_html = ("<h2>正规获取途径（不绕过付费墙）</h2><table style=\"width:100%;border-collapse:collapse;background:#fff;border-radius:10px\">"
                       "<tr><th align='left'>渠道</th><th align='left'>怎么用</th><th align='left'>说明</th></tr>"
                       + grows + "</table>")
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>开放获取全文定位报告</title>
<style>body{{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;max-width:960px;margin:24px auto;padding:0 18px;background:#f7f8fa;color:#222;line-height:1.65}}
.hero{{background:linear-gradient(135deg,#0b3d2e,#1f8a70);color:#fff;padding:22px 26px;border-radius:14px}}
.hero h1{{margin:0 0 6px;font-size:22px}} .kpi{{font-size:30px;font-weight:800;margin-top:6px}}
.card{{background:#fff;border-radius:10px;padding:14px 18px;margin:12px 0;box-shadow:0 1px 4px rgba(0,0,0,.07);border-left:4px solid #1f8a70}}
.card .h{{display:flex;gap:8px;align-items:baseline}} .idx{{color:#1f8a70;font-weight:700}}
.btn{{display:inline-block;margin:10px 8px 4px 0;padding:7px 14px;border-radius:8px;background:#1f8a70;color:#fff;text-decoration:none;font-size:14px}}
.btn.alt{{background:#e8f3f0;color:#155c4b}} .meta{{color:#666;font-size:13px;margin:6px 0 0}}
.note{{background:#fff8e1;border:1px solid #f2d17a;border-radius:8px;padding:10px 14px;font-size:14px}} h2{{margin-top:26px}}</style></head><body>
<div class="hero"><h1>开放获取（OA）全文定位报告</h1><div>{APP_NAME} Lingshu v{VERSION} · `lingshu oa` · {res['meta']['generated_at']}</div>
<div class="kpi">免费全文 {s['n_oa']} / {s['n_refs']} 条</div>
<div>闭源 {s['n_closed']} · 未匹配 {s['n_not_matched']} · 查询失败 {s['n_error']}</div></div>
<p class="note">{html.escape(res['declaration'])}</p>
<h2>可直接免费阅读/下载的全文</h2>{''.join(cards)}
<h2>未找到免费全文的条目</h2><ul>{''.join(cl) if cl else '<li>无</li>'}</ul>
{guides_html}
<h2>圆桌评审（分角色自审）</h2><div class="card"><ul>
<li><b>图书馆员</b>：只采信 OpenAlex / Europe PMC / Semantic Scholar 公开记录里的链接，逐条标出来源；查不到就写未发现，不给假链接。</li>
<li><b>科研诚信专员</b>：只走合法 OA 渠道，不碰 Sci-Hub 之类盗版；绿色 OA 标出“可能是接受稿”，提醒核对版本；闭源条目只给正规获取途径。</li>
<li><b>作者/读者</b>：报告第一条就是“可直接免费看的链接”，节省的是找全文的时间，而不是花高价买文献。</li>
<li><b>开发视角</b>：公开 API 无需密钥；结果可复现（保存 manifest）；网络失败记为 error 不当成闭源；带磁盘缓存与并发。</li>
</ul></div>
<h2>与裸 AI 的对比</h2><table style="width:100%;border-collapse:collapse;background:#fff;border-radius:10px">
<tr><th>维度</th><th>直接问大模型</th><th>灵素 lingshu oa</th></tr>
<tr><td>链接真实性</td><td>可能编出不存在的 PDF 链接</td><td>只用 OpenAlex / Europe PMC / Semantic Scholar 返回的链接</td></tr>
<tr><td>覆盖面</td><td>靠记忆，新文献/中文文献易漏</td><td>三源实时查询；闭源条目给正规获取途径表</td></tr>
<tr><td>隐私与合规</td><td>需上传文献清单</td><td>纯本机运行，只发 DOI/标题到公开 API</td></tr>
<tr><td>可核查</td><td>无记录</td><td>manifest 保存每条的 OA 状态、来源与许可</td></tr>
</table>
<h2>English Summary</h2><p>{html.escape(english_summary(res))}</p>
<h2>说明与边界</h2><ul>{lims}</ul></body></html>"""


def save_all(res: Dict, out_dir: Path) -> Dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md = out_dir / "开放获取报告.md"
    htm = out_dir / "开放获取报告.html"
    csvp = out_dir / "开放获取清单.csv"
    man = out_dir / "open_access_manifest.json"
    md.write_text(render_md(res), encoding="utf-8")
    htm.write_text(render_html(res), encoding="utf-8")
    stamp_file(md); stamp_file(htm)
    write_csv(res, csvp)
    files = {"md": str(md), "html": str(htm), "csv": str(csvp), "json": str(man)}
    man.write_text(json.dumps(dict(res, files=files), ensure_ascii=False, indent=2), encoding="utf-8")
    return files
