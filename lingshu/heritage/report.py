"""heritage 报告：Markdown / HTML / DOCX / 清单 CSV / Excel / manifest。"""
from __future__ import annotations

from ..provenance import stamp_file

import csv
import html
import json
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from ..config import APP_NAME, VERSION

TITLE = "中医药与民族医药文化资源保护档案（heritage）"


def _rows_table(rows: List[Dict[str, str]]) -> List[str]:
    L = ["| 等级 | 规则 | 问题 | 位置 | 建议 |", "| --- | --- | --- | --- | --- |"]
    for f in rows:
        L.append(f"| {f['level']} | {f['rule']} | {f['title']} | {f['location']} | {f['suggestion']} |")
    return L


def _roundtable(res: Dict[str, Any]) -> List[Dict[str, Any]]:
    fs = res["findings"]
    st = res["stats"]
    def picks(level: str, rules: tuple = ()) -> List[str]:
        out = [f"[{f['level']}] {f['title']}（{f['location']}）→ {f['suggestion']}"
               for f in fs if f["level"] == level and (not rules or f["rule"] in rules)]
        return out[:6]
    return [
        {"role": "文化遗产保护工作者", "duty": "看登记是否可溯源、保护级别与传承状态是否清楚",
         "points": picks("警告", ("来源出处", "保护措施", "保护级别")) + picks("提示", ("保护级别", "示例占位")) or ["本角色关注范围内未发现缺口。"],
         "verdict": "先把“出处 + 级别 + 传承状态”补齐，再谈弘扬与开发。"},
        {"role": "传统知识持有者 / 社区代表（用户视角）", "duty": "看授权与惠益分享是否被尊重",
         "points": picks("警告", ("授权与惠益分享",)) or ["授权状态未见缺口。"],
         "verdict": "未授权/待确认的内容不要公开发布或商用；发布时注明来源与惠益分享安排。"},
        {"role": "数据管理员", "duty": "看重复、必填与示例占位行",
         "points": picks("阻断") + picks("提示", ("示例占位",)) + picks("警告", ("重复登记",)) or ["登记表结构未见问题。"],
         "verdict": "先清掉示例占位行和重复条目，再重新运行统计。"},
        {"role": "作者/弘扬出版方", "duty": "看这份档案能否直接用于科普/教学/项目申报",
         "points": [
             f"真实登记 {st['n_real']} 条；有来源出处 {st['pct_source']}%；有授权状态 {st['pct_auth']}%；有保护措施 {st['pct_measures']}%。",
             f"传承状态为濒危/失传 {st['n_endangered']} 条，其中已登记保护措施 {st['n_endangered_with_measures']} 条。",
         ],
         "verdict": "报告可直接作为内部台账与申报附件草稿，对外发布前请删除未授权与示例占位条目。"},
        {"role": "共同边界", "duty": "说明能做什么、不能做什么",
         "points": ["只对用户登记表做事实统计与缺口提示，不认定非遗/地理标志/道地药材等法定身份。",
                    "不替你编造名录条目；保护与授权建议是通用合规提示，具体以现行法律法规与主管部门认定为准。"],
         "verdict": "把它当作“文化资源保护台账的体检单”，不是法定认定文书。"},
    ]


EN_LEVEL = {"阻断": "blocking", "警告": "warning", "提示": "info"}

# 国际公约与国内法规参考（信息提示，非法律意见；中国加入/生效时间来源：外交部条约数据库、UNESCO 非遗名录页面）
LEGAL_REFS = [
    {"name": "《保护非物质文化遗产公约》（UNESCO，2003 年通过、2006 年生效；中国 2004 年批准）",
     "note": "非遗名录申报与保护的国际框架；中国列入代表作名录的传统医药相关项目：中医针灸（2010）、藏医药浴法（2018）、太极拳（2020）、中国传统制茶技艺及其相关习俗（2022）。"},
    {"name": "《生物多样性公约》（CBD，1992 年通过、1993 年 12 月 29 日生效）",
     "note": "药用植物资源与生物多样性保护的基础公约。"},
    {"name": "《关于获取遗传资源和公正公平分享其利用所产生惠益的名古屋议定书》（2010 年 10 月 29 日通过、2014 年 10 月 12 日生效；中国 2016 年 6 月 8 日加入，2016 年 9 月 6 日对中国生效）",
     "note": "药用遗传资源与传统知识利用中的获取与惠益分享（ABS）国际规则。"},
    {"name": "《中华人民共和国中医药法》（2017 年 7 月 1 日施行）",
     "note": "中医药保护与发展、传统知识保护的基础法律，统领中医药传承与文化传播。"},
    {"name": "《中华人民共和国非物质文化遗产法》（2011 年 6 月 1 日施行）",
     "note": "非物质文化遗产调查、代表性项目名录与传承传播制度。"},
]


def english_summary(res: Dict[str, Any]) -> Dict[str, Any]:
    """英文要点摘要：便于对外交流与弘扬（与中文结论同源，不新增判断）。"""
    st, c = res["stats"], res["counts"]
    top = [f"[{EN_LEVEL.get(f['level'], f['level'])}] {f['rule']} — {f['location']}" for f in res["findings"][:5]]
    return {
        "title": "Heritage & Cultural Resource Protection Dossier (English Summary)",
        "grade": res["grade"],
        "counts": {"blocking": c["阻断"], "warning": c["警告"], "info": c["提示"]},
        "entries": st["n_total"], "real_entries": st["n_real"], "placeholder_rows": st["n_placeholder"],
        "coverage": {"source": f"{st['pct_source']}%", "authorization": f"{st['pct_auth']}%",
                     "protection_measures": f"{st['pct_measures']}%"},
        "endangered": st["n_endangered"], "endangered_with_measures": st["n_endangered_with_measures"],
        "top_gaps": top,
        "boundary": ("This dossier only audits the user-provided registry for documentation gaps. "
                     "It does NOT certify any legal status (ICH listing, GI, Dao-di herb), and it never invents entries. "
                     "Authorization / benefit-sharing notes are general reminders; follow current laws and competent authorities."),
    }


def _en_md(res: Dict[str, Any]) -> List[str]:
    e = english_summary(res)
    L = ["## 六、English Summary（对外交流用）", "",
         f"**{e['title']}**", "",
         f"- Grade **{e['grade']}**: blocking {e['counts']['blocking']} · warning {e['counts']['warning']} · info {e['counts']['info']}",
         f"- Entries: {e['entries']} (real {e['real_entries']} / placeholder {e['placeholder_rows']})",
         f"- Coverage: source {e['coverage']['source']} · authorization {e['coverage']['authorization']} · "
         f"protection measures {e['coverage']['protection_measures']}",
         f"- Endangered / lost: {e['endangered']} (with measures: {e['endangered_with_measures']})"]
    if e["top_gaps"]:
        L.append("- Top gaps:")
        L += [f"  - {x}" for x in e["top_gaps"]]
    L += [f"- Boundary: {e['boundary']}", ""]
    return L


def render_md(res: Dict[str, Any]) -> str:
    st, m, c = res["stats"], res["meta"], res["counts"]
    L: List[str] = [f"# {TITLE}", "",
                    f"- 结论：**{res['verdict']}**（等级 {res['grade']}）",
                    f"- 登记 {st['n_total']} 条（真实登记 {st['n_real']}，示例占位 {st['n_placeholder']}）",
                    f"- 问题：阻断 {c['阻断']} / 警告 {c['警告']} / 提示 {c['提示']}",
                    f"- 来源出处覆盖率 {st['pct_source']}%｜授权状态覆盖率 {st['pct_auth']}%｜保护措施覆盖率 {st['pct_measures']}%",
                    f"- 版本 {m['version']} · 生成于 {m['generated_at']} · 数据源 `{m['source']}`", "",
                    "## 一、怎么读这份报告", "",
                    "- **阻断**：登记表本身不完整（缺名称/类别），必须先补。",
                    "- **警告**：来源出处、授权状态、保护措施、重复登记等缺口，会直接影响弘扬引用、公开发布与项目申报。",
                    "- **提示**：保护级别未填、示例占位行未替换等，建议补齐但不阻断。", "",
                    f"> {res['declaration']}", "",
                    "## 二、缺口清单", ""]
    if not res["findings"]:
        L.append("未发现登记缺口。")
    else:
        L += _rows_table(res["findings"])
    L += ["", "## 三、资源统计", "",
          "| 维度 | 分布 |", "| --- | --- |",
          f"| 类别 | {json.dumps(st['by_category'], ensure_ascii=False)} |",
          f"| 体系（中医/民族医） | {json.dumps(st['by_system'], ensure_ascii=False)} |",
          f"| 地区（前 10） | {json.dumps(dict(list(st['by_region'].items())[:10]), ensure_ascii=False)} |",
          f"| 保护级别 | {json.dumps(st['by_level'], ensure_ascii=False)} |",
          f"| 传承状态 | {json.dumps(st['by_inheritance'], ensure_ascii=False)} |",
          f"| 授权状态 | {json.dumps(st['by_authorization'], ensure_ascii=False)} |", "",
          "## 四、圆桌评审（分角色自审）", ""]
    for t in _roundtable(res):
        L.append(f"### {t['role']}")
        L.append(f"- **职责**：{t['duty']}")
        for p in t["points"]:
            L.append(f"  - {p}")
        L.append(f"- **结论**：{t['verdict']}")
        L.append("")
    L += ["## 五、与裸 AI 的对比", "",
          "| 维度 | 直接问大模型 | 灵素 heritage |",
          "| --- | --- | --- |",
          "| 统计口径 | 每次说法不同、易漏计 | 确定性计数，可复现 |",
          "| 缺口定位 | 泛泛而谈“建议完善” | 每条指出第几条、缺什么、怎么补 |",
          "| 合规边界 | 可能编造名录/级别或给出越界结论 | 不认定法定身份，只提示缺口与通用合规建议 |",
          "| 隐私与版权 | 数据可能被上传/留存 | 纯本机处理，数据不离开电脑 |", ""]
    L += _en_md(res)
    L += ["## 七、国际公约与国内法规参考（信息提示，非法律意见）", "",
          "| 公约 / 法规 | 与登记的关联 |", "| --- | --- |"]
    for g in LEGAL_REFS:
        L.append(f"| {g['name']} | {g['note']} |")
    L += ["", "> 以上为项目内公开资料整理的信息提示，不构成法律意见；申报、授权、惠益分享等具体事项以现行法律法规、官方文本与主管部门要求为准。", ""]
    return "\n".join(L)


def render_html(res: Dict[str, Any]) -> str:
    st, m, c = res["stats"], res["meta"], res["counts"]
    color = {"阻断": "#c0392b", "警告": "#d68910", "提示": "#2471a3"}
    rows = "".join(
        f"<tr><td><span style='color:{color.get(f['level'], '#555')};font-weight:700'>{html.escape(f['level'])}</span></td>"
        f"<td>{html.escape(f['rule'])}</td><td>{html.escape(f['title'])}</td>"
        f"<td>{html.escape(f['location'])}</td><td>{html.escape(f['suggestion'])}</td></tr>"
        for f in res["findings"]) or "<tr><td colspan=5>未发现登记缺口。</td></tr>"
    rt = "".join(
        f"<div class='card'><h3>{html.escape(t['role'])}</h3><p><b>职责：</b>{html.escape(t['duty'])}</p><ul>"
        + "".join(f"<li>{html.escape(p)}</li>" for p in t["points"])
        + f"</ul><p><b>结论：</b>{html.escape(t['verdict'])}</p></div>" for t in _roundtable(res))
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>{html.escape(TITLE)}</title>
<style>
body{{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;max-width:1000px;margin:24px auto;padding:0 18px;color:#222;line-height:1.65;background:#f7f8fa}}
.hero{{background:linear-gradient(135deg,#1d4d3a,#2f7d5c);color:#fff;padding:22px 26px;border-radius:14px}}
.hero h1{{margin:0 0 6px;font-size:22px}} .hero .grade{{font-size:30px;font-weight:800}}
.stats{{display:flex;gap:12px;margin:16px 0;flex-wrap:wrap}} .stat{{flex:1;min-width:140px;background:#fff;border-radius:10px;padding:12px;text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.06)}}
.card{{background:#fff;border-radius:10px;padding:14px 18px;margin:12px 0;box-shadow:0 1px 4px rgba(0,0,0,.06)}}
table{{width:100%;border-collapse:collapse;background:#fff;border-radius:10px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.06)}}
th,td{{padding:8px 10px;border-bottom:1px solid #eef0f3;text-align:left;font-size:14px;vertical-align:top}} th{{background:#f0f4f2}}
h2{{margin-top:26px}} .note{{color:#666;font-size:13px}}
</style></head><body>
<div class="hero"><h1>中医药与民族医药文化资源保护档案</h1>
<div class="grade">等级 {html.escape(res['grade'])} · {html.escape(res['verdict'])}</div>
<div>阻断 {c['阻断']} · 警告 {c['警告']} · 提示 {c['提示']}</div></div>
<div class="stats">
<div class="stat"><b>登记条目</b><br>{st['n_total']}（真实 {st['n_real']} / 示例 {st['n_placeholder']}）</div>
<div class="stat"><b>来源出处覆盖率</b><br>{st['pct_source']}%</div>
<div class="stat"><b>授权状态覆盖率</b><br>{st['pct_auth']}%</div>
<div class="stat"><b>保护措施覆盖率</b><br>{st['pct_measures']}%</div>
<div class="stat"><b>濒危/失传</b><br>{st['n_endangered']} 条（有措施 {st['n_endangered_with_measures']}）</div>
</div>
<p class="note">{html.escape(res['declaration'])}</p>
<h2>缺口清单</h2>
<table><tr><th>等级</th><th>规则</th><th>问题</th><th>位置</th><th>建议</th></tr>{rows}</table>
<h2>资源统计</h2>
<div class="card"><p><b>类别：</b>{html.escape(json.dumps(st['by_category'], ensure_ascii=False))}</p>
<p><b>体系（中医/民族医）：</b>{html.escape(json.dumps(st['by_system'], ensure_ascii=False))}</p>
<p><b>保护级别：</b>{html.escape(json.dumps(st['by_level'], ensure_ascii=False))}</p>
<p><b>传承状态：</b>{html.escape(json.dumps(st['by_inheritance'], ensure_ascii=False))}</p>
<p><b>授权状态：</b>{html.escape(json.dumps(st['by_authorization'], ensure_ascii=False))}</p></div>
<h2>圆桌评审（分角色自审）</h2>{rt}
<h2>与裸 AI 的对比</h2>
<table><tr><th>维度</th><th>直接问大模型</th><th>灵素 heritage</th></tr>
<tr><td>统计口径</td><td>每次说法不同、易漏计</td><td>确定性计数，可复现</td></tr>
<tr><td>缺口定位</td><td>泛泛而谈</td><td>逐条指出第几条、缺什么、怎么补</td></tr>
<tr><td>合规边界</td><td>可能编造名录/级别</td><td>不认定法定身份，只提示缺口</td></tr>
<tr><td>隐私与版权</td><td>可能上传留存</td><td>纯本机处理</td></tr></table>
{_en_html(res)}
{_legal_html()}
<p class="note">{html.escape(APP_NAME)} v{html.escape(VERSION)} · 生成于 {html.escape(m['generated_at'])}</p>
</body></html>"""


def _en_html(res: Dict[str, Any]) -> str:
    e = english_summary(res)
    gaps = "".join(f"<li>{html.escape(x)}</li>" for x in e["top_gaps"]) or "<li>None</li>"
    return (f"<h2>English Summary</h2><div class='card'><p><b>{html.escape(e['title'])}</b></p>"
            f"<p>Grade <b>{html.escape(e['grade'])}</b>: blocking {e['counts']['blocking']} · warning {e['counts']['warning']} · info {e['counts']['info']}</p>"
            f"<p>Entries: {e['entries']} (real {e['real_entries']} / placeholder {e['placeholder_rows']})</p>"
            f"<p>Coverage: source {html.escape(e['coverage']['source'])} · authorization {html.escape(e['coverage']['authorization'])} · "
            f"protection measures {html.escape(e['coverage']['protection_measures'])}</p>"
            f"<p>Endangered / lost: {e['endangered']} (with measures: {e['endangered_with_measures']})</p>"
            f"<p><b>Top gaps:</b></p><ul>{gaps}</ul>"
            f"<p class='note'>{html.escape(e['boundary'])}</p></div>")


def write_docx(res: Dict[str, Any], path: Path) -> None:
    from docx import Document
    d = Document()
    d.add_heading(TITLE, level=0)
    d.add_paragraph(f"结论：{res['verdict']}（等级 {res['grade']}）")
    st = res["stats"]
    d.add_paragraph(f"登记 {st['n_total']} 条（真实 {st['n_real']} / 示例 {st['n_placeholder']}）；来源出处覆盖率 {st['pct_source']}%；"
                    f"授权状态覆盖率 {st['pct_auth']}%；保护措施覆盖率 {st['pct_measures']}%。")
    d.add_paragraph(res["declaration"])
    d.add_heading("缺口清单", level=1)
    if not res["findings"]:
        d.add_paragraph("未发现登记缺口。")
    for f in res["findings"]:
        d.add_paragraph(f"[{f['level']}] {f['rule']} · {f['title']}（{f['location']}）→ {f['suggestion']}")
    d.add_heading("资源统计", level=1)
    for k in ("by_category", "by_system", "by_level", "by_inheritance", "by_authorization"):
        d.add_paragraph(f"{k}: {json.dumps(st[k], ensure_ascii=False)}")
    e = english_summary(res)
    d.add_heading("English Summary", level=1)
    d.add_paragraph(f"{e['title']} — Grade {e['grade']}: blocking {e['counts']['blocking']} · "
                    f"warning {e['counts']['warning']} · info {e['counts']['info']}")
    d.add_paragraph(f"Entries: {e['entries']} (real {e['real_entries']} / placeholder {e['placeholder_rows']}); "
                    f"coverage source {e['coverage']['source']} · authorization {e['coverage']['authorization']} · "
                    f"protection measures {e['coverage']['protection_measures']}; endangered {e['endangered']} "
                    f"(with measures {e['endangered_with_measures']}).")
    if e["top_gaps"]:
        d.add_paragraph("Top gaps:")
        for g in e["top_gaps"]:
            d.add_paragraph(g, style="List Bullet")
    d.add_paragraph(f"Boundary: {e['boundary']}")
    d.add_heading("圆桌评审（分角色自审）", level=1)
    for t in _roundtable(res):
        d.add_heading(t["role"], level=2)
        d.add_paragraph(f"职责：{t['duty']}")
        for p in t["points"]:
            d.add_paragraph(p, style="List Bullet")
        d.add_paragraph(f"结论：{t['verdict']}")
    cmp = [("统计口径", "直接问大模型：每次说法不同、易漏计 → 灵素 heritage：确定性计数，可复现"),
           ("缺口定位", "直接问大模型：泛泛而谈“建议完善” → 灵素 heritage：每条指出第几条、缺什么、怎么补"),
           ("合规边界", "直接问大模型：可能编造名录/级别或给出越界结论 → 灵素 heritage：不认定法定身份，只提示缺口与通用合规建议"),
           ("隐私与版权", "直接问大模型：数据可能被上传/留存 → 灵素 heritage：纯本机处理，数据不离开电脑")]
    d.add_heading("与裸 AI 的对比", level=1)
    for k, v in cmp:
        d.add_paragraph(f"{k}：{v}", style="List Bullet")
    d.add_heading("国际公约与国内法规参考（信息提示，非法律意见）", level=1)
    for g in LEGAL_REFS:
        d.add_paragraph(f"{g['name']}：{g['note']}", style="List Bullet")
    d.add_paragraph("以上为项目内公开资料整理的信息提示，不构成法律意见；申报、授权、惠益分享等具体事项以现行法律法规、官方文本与主管部门要求为准。")
    d.save(str(path))


def save_all(res: Dict[str, Any], out_dir: str | Path) -> Dict[str, str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: Dict[str, str] = {}
    p = out / "文化资源保护报告.md"; p.write_text(render_md(res), encoding="utf-8"); stamp_file(p); paths["md"] = str(p)
    p = out / "文化资源保护报告.html"; p.write_text(render_html(res), encoding="utf-8"); stamp_file(p); paths["html"] = str(p)
    p = out / "文化资源保护报告.docx"; write_docx(res, p); stamp_file(p); paths["docx"] = str(p)
    p = out / "文化资源清单.csv"
    with p.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["序号", "资源编号", "资源名称", "类别", "所属体系或民族", "地区", "保护级别", "名录批次或编号",
                    "来源出处", "授权/许可状态", "传承状态", "保护措施", "备注"])
        for i, r in enumerate(res["records"], 1):
            w.writerow([i, r.get("id", ""), r.get("name", ""), r.get("category", ""), r.get("system", ""),
                        r.get("region", ""), r.get("level", ""), r.get("registry_no", ""), r.get("source", ""),
                        r.get("authorization", ""), r.get("inheritance", ""), r.get("measures", ""), r.get("note", "")])
    paths["csv"] = str(p)
    p = out / "文化资源结果.xlsx"
    with pd.ExcelWriter(p, engine="openpyxl") as xw:
        pd.DataFrame(res["records"]).to_excel(xw, sheet_name="登记记录", index=False)
        pd.DataFrame(res["findings"] or [{"level": "", "rule": "", "title": "", "detail": "", "location": "", "suggestion": ""}]).to_excel(xw, sheet_name="缺口清单", index=False)
        pd.DataFrame([{"指标": k, "值": json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v}
                      for k, v in res["stats"].items()]).to_excel(xw, sheet_name="统计概览", index=False)
    paths["xlsx"] = str(p)
    p = out / "heritage_manifest.json"
    manifest = {"module": "heritage", "version": res["meta"]["version"], "generated_at": res["meta"]["generated_at"],
                "source": res["meta"]["source"], "grade": res["grade"], "counts": res["counts"],
                "files": {k: Path(v).name for k, v in paths.items()},
                "notes": ["只做登记缺口提示，不认定非遗/地理标志/道地药材等法定身份",
                          "未授权/待确认内容不要公开发布或商用"]}
    p.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    paths["manifest"] = str(p)
    return paths


def _legal_html() -> str:
    rows = "".join(f"<tr><td><b>{html.escape(g['name'])}</b></td><td>{html.escape(g['note'])}</td></tr>" for g in LEGAL_REFS)
    return ("<h2>国际公约与国内法规参考（信息提示，非法律意见）</h2>"
            "<table style=\"width:100%;border-collapse:collapse;background:#fff;border-radius:10px\"><tr><th align='left'>公约 / 法规</th><th align='left'>与登记的关联</th></tr>"
            + rows + "</table>"
            "<p class='note'>以上为项目内公开资料整理的信息提示，不构成法律意见；申报、授权、惠益分享等具体事项以现行法律法规、官方文本与主管部门要求为准。</p>")
