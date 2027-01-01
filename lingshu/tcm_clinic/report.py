"""tcm_clinic 报告输出：HTML / Markdown / Word / Excel / manifest。

硬要求（T12）：『统计检验结果』与『临床意义判定』必须物理分区——各占独立章节与独立表格，不混排。
"""

from __future__ import annotations

from ..provenance import stamp_file

import html as _html
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from .. import config

E = lambda s: _html.escape("" if s is None else str(s))  # noqa: E731


def _cell(v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, float):
        if v != 0 and abs(v) < 1e-4:
            return f"{v:.3g}"
        return f"{v:.4g}"
    if isinstance(v, (list, tuple)):
        return "；".join(_cell(x) for x in v) if v else "—"
    return str(v)


def _table(headers: List[str], rows: List[List[Any]], max_rows: int = 200) -> str:
    out = ["<table><thead><tr>" + "".join(f"<th>{E(h)}</th>" for h in headers) + "</tr></thead><tbody>"]
    for r in rows[:max_rows]:
        out.append("<tr>" + "".join(f"<td>{E(_cell(c))}</td>" for c in r) + "</tr>")
    out.append("</tbody></table>")
    if len(rows) > max_rows:
        out.append(f"<p class='sub'>仅显示前 {max_rows} 行，完整数据见 tcm_clinic结果.xlsx。</p>")
    return "\n".join(out)


# ----------------------------------------------------------------- 表格数据
def audit_rows(run: Dict[str, Any]) -> List[List[Any]]:
    rows = []
    for a in run["syndrome_audit"]:
        rows.append([a["case_id"], a["syndrome_standard"], a.get("match_level"),
                     f"{a.get('coverage_ratio', 0):.2%}", f"{a.get('extra_ratio', 0):.2%}",
                     a.get("n_matched", 0), a.get("n_unmatched", 0), a.get("n_extra", 0),
                     a.get("standard_source", {}).get("entry_id", "")])
    return rows


def formula_rows(run: Dict[str, Any]) -> List[List[Any]]:
    rows = []
    for m in run["formula_match"]:
        if m.get("blocked"):
            rows.append([m["case_id"], m.get("formula_name", ""), m.get("syndrome_standard", ""),
                         "阻断", m.get("error_code", ""), "", "", ""])
        else:
            rows.append([m["case_id"], m["formula_name"], m["syndrome_standard"],
                         "可匹配", "", f"{m['match_score']:.2f}",
                         "；".join(d["dimension"] + f"({d['relation']})" for d in m["matched_dimensions"]),
                         "；".join(m["unmatched_dimensions"])])
    return rows


def or_rows(run: Dict[str, Any]) -> List[List[Any]]:
    return [[r["constitution"], r["syndrome"], r["odds_ratio"], f"[{r['ci95_low']}, {r['ci95_high']}]",
             r["p_value"], r["q_value"], r["haldane_corrected"]] for r in run["constitution_assoc"].get("odds_ratios", [])]


def outcome_stat_rows(run: Dict[str, Any]) -> List[List[Any]]:
    rows = []
    for m in run["outcome_audit"]["measures"]:
        if m.get("test_method") == "none":
            rows.append([m["measure_name"], m["tool_version"], m["n_pairs"], "—", "无法检验", "—", "—", "—"])
            continue
        eff = m.get("effect_size", {})
        rows.append([m["measure_name"], m["tool_version"], m["n_pairs"],
                     f"{m.get('normality_test', {}).get('method')} p={_cell(m.get('normality_test', {}).get('p_value'))}",
                     m["test_method"], _cell(m.get("statistic")), _cell(m.get("p_value")),
                     f"{eff.get('type')}({eff.get('subtype', '')}) = {eff.get('value')}，95%CI {eff.get('ci95')}"])
    return rows


def outcome_clin_rows(run: Dict[str, Any]) -> List[List[Any]]:
    rows = []
    for m in run["outcome_audit"]["measures"]:
        rows.append([m["measure_name"], m.get("n_pairs"), _cell(m.get("mean_change")), _cell(m.get("mcid")),
                     m.get("clinical_significance", "not_assessable"),
                     "是" if m.get("underpowered") else "否"])
    return rows


# ----------------------------------------------------------------- HTML
_CSS = """
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','PingFang SC','Microsoft YaHei',sans-serif;
     max-width:1080px;margin:32px auto;padding:0 24px;color:#1f2937;line-height:1.65}
h1{color:#0f766e;margin-bottom:4px} h2{color:#0f766e;border-left:4px solid #0f766e;padding-left:10px;margin-top:34px}
h3{color:#334155}
.sub{color:#64748b;font-size:13px}
.kpis{display:flex;flex-wrap:wrap;gap:12px;margin:16px 0}
.kpi{background:#f0fdfa;border:1px solid #99f6e4;border-radius:10px;padding:10px 16px;min-width:120px}
.kpi b{display:block;font-size:20px;color:#0f766e} .kpi span{font-size:12px;color:#64748b}
table{border-collapse:collapse;width:100%;margin:10px 0;font-size:13px}
th,td{border:1px solid #e2e8f0;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#f1f5f9}
.warn{background:#fffbeb;border:1px solid #fde68a;padding:10px 14px;border-radius:8px;margin:12px 0}
.bad{background:#fef2f2;border:1px solid #fecaca;padding:10px 14px;border-radius:8px;margin:12px 0}
.ok{background:#f0fdf4;border:1px solid #bbf7d0;padding:10px 14px;border-radius:8px;margin:12px 0}
"""


def _english_summary(run: Dict[str, Any]) -> str:
    """由本次真实结果拼出的英文摘要（不含任何诊断/疗效结论）。"""
    m = run["meta"]
    c = run["contract"]
    a = run["constitution_assoc"]
    n_full = sum(1 for x in run["syndrome_audit"] if x.get("match_level") == "full_match")
    n_part = sum(1 for x in run["syndrome_audit"] if x.get("match_level") == "partial_match")
    n_ins = sum(1 for x in run["syndrome_audit"] if x.get("match_level") == "insufficient_evidence")
    ms = [x["match_score"] for x in run["formula_match"] if not x.get("blocked")]
    ms_txt = f"{sum(ms) / len(ms):.2f}" if ms else "not available"
    if a.get("contingency_table"):
        assoc = (f"{a.get('test_method')} p = {_cell(a.get('p_value'))}, q = {_cell(a.get('q_value'))}, "
                 f"Cramér's V = {a['effect_size']['value']}"
                 + ("; underpowered (interpret with caution)" if a.get("underpowered") else ""))
    else:
        assoc = "not performed (" + str(a.get("error_code") or a.get("note") or "insufficient data") + ")"
    return (
        f"This report documents a deterministic audit of TCM clinical logic for {c['n_input']} cases, of which "
        f"{c['n_usable']} entered analysis and {len(c['blocks'])} were blocked by data-governance rules "
        f"(de-identification and ethics approval are mandatory). "
        f"Syndrome evidence audit classified cases as full / partial / insufficient match = {n_full} / {n_part} / {n_ins}; "
        f"mean formula-syndrome terminology match score = {ms_txt}; constitution-syndrome association: {assoc}; "
        f"the outcome audit covered {run['outcome_audit']['n_measures']} measures using paired tests, with clinical "
        "significance assessed only against a pre-specified MCID (otherwise reported as not_assessable). "
        "No syndrome diagnosis, efficacy claim or clinical recommendation is produced; all findings are statistical "
        "and require expert review. Parameters, term-library versions and the input SHA256 are recorded for reproducibility."
    )


def render_html(run: Dict[str, Any]) -> str:
    m = run["meta"]
    c = run["contract"]
    a = run["constitution_assoc"]
    L: List[str] = []
    L.append(f"<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>中医诊疗逻辑分析报告</title><style>{_CSS}</style><body>")
    L.append("<h1>中医诊疗逻辑分析报告（tcm_clinic）</h1>")
    L.append(f"<p class='sub'>灵素 Lingshu v{config.VERSION} · 生成于 {E(m['generated_at'])} · 输入 {E(Path(m['cases_path']).name)} · "
             f"SHA256 {E(m['cases_sha256_16'])} · 证候库：{E(m['syndrome_lib']['version'] or '无版本')} · 功用库：{E(m['herb_lib']['version'] or '无版本')}</p>")
    L.append("<div class='warn'><b>AI 边界</b>：本报告全部为确定性计算（无 AI 参与）。只输出『与标准条目的匹配程度』『统计关联』『统计检验结果』；"
             "不输出证候诊断、不输出疗效结论、不输出临床意义判定（mcid 缺失时一律 not_assessable）。</div>")

    n_full = sum(1 for x in run["syndrome_audit"] if x.get("match_level") == "full_match")
    n_part = sum(1 for x in run["syndrome_audit"] if x.get("match_level") == "partial_match")
    n_ins = sum(1 for x in run["syndrome_audit"] if x.get("match_level") == "insufficient_evidence")
    ms = [x["match_score"] for x in run["formula_match"] if not x.get("blocked")]
    L.append("<h2>一、一页速览</h2><div class='kpis'>")
    kpis = [("病例数", c["n_input"]), ("进入分析", c["n_usable"]), ("阻断项", len(c["blocks"])),
            ("证候审计 full/partial/不足", f"{n_full}/{n_part}/{n_ins}"),
            ("方证匹配均分", f"{sum(ms) / len(ms):.2f}" if ms else "—"),
            ("关联检验 p", _cell(a.get("p_value")) if a.get("p_value") is not None else "—"),
            ("疗效指标数", run["outcome_audit"]["n_measures"])]
    for k, v in kpis:
        L.append(f"<div class='kpi'><b>{E(v)}</b><span>{E(k)}</span></div>")
    L.append("</div>")
    if c["blocks"]:
        L.append(f"<div class='bad'>存在 {len(c['blocks'])} 条阻断项，被阻断的病例未进入分析（见第二节）。</div>")
    elif not run["formula_match"]:
        L.append("<div class='warn'>无可进入分析的病例。</div>")
    else:
        L.append("<div class='ok'>门禁通过：全部病例进入分析流水线。</div>")

    # 二 门禁
    L.append("<h2>二、数据与门禁</h2>")
    if c["issues"]:
        L.append(_table(["级别", "错误码", "病例", "说明"],
                        [["阻断" if i["severity"] == "block" else "警告", i["code"], i["case_id"], i["message"]]
                         for i in c["issues"]]))
    else:
        L.append("<p>无阻断项，无警告。</p>")
    L.append("<p class='sub'>硬阻断：DEIDENTIFICATION_REQUIRED · ETHICS_APPROVAL_REQUIRED · SYNDROME_TERM_UNANCHORED · "
             "CONTROLLED_VOCAB_VIOLATION · TERM_LIBRARY_VERSION_REQUIRED · DUPLICATE_CASE_ID。"
             "PATHOGENESIS_CHAIN_MISSING 只阻断方证匹配（scope=formula_match）。</p>")

    # 三 方法
    L.append("<h2>三、方法（确定性链路）</h2><ol>")
    L.append("<li><b>证候判定依据审计</b>：病例结构化字段与证候标准条目的症状/舌/脉逐条比对，计算 coverage = 命中/(命中+未记录)、"
             "extra_ratio = 额外项/(命中+额外项)；阈值可配置（当前 " + json.dumps(m["thresholds"], ensure_ascii=False) + "）。</li>")
    L.append("<li><b>方证术语匹配</b>：药物功用标签（来源逐条记录）与证候标准治则治法做术语关系判定（direct / partial / none），"
             "每维度取全方最佳关系计分。只做术语匹配，不做疗效判定。</li>")
    L.append("<li><b>体质—证候统计关联</b>：体质 × 证候列联表，卡方检验（期望频数<5 且 2×2 时 Fisher 精确检验），Cramér's V，"
             "各体质-证候 2×2 优势比（Woolf 95%CI，零格 Haldane +0.5），BH/FDR 校正。</li>")
    L.append("<li><b>疗效评价统计审计</b>：前后配对差值 Shapiro-Wilk 正态性检验 → 配对 t 或 Wilcoxon 符号秩检验；"
             "Cohen's d_z 或 r 及 95%CI；与 MCID 比较只做『是否达到 MCID』判定，MCID 缺失时一律 not_assessable。</li></ol>")

    # 四 A
    L.append("<h2>四、结果 A：证候判定依据审计</h2>")
    L.append(_table(["case_id", "证候标准名", "匹配级别", "coverage", "extra_ratio", "命中", "未记录", "额外项", "条目号"],
                    audit_rows(run)))
    lims = sorted({l for x in run["syndrome_audit"] for l in x.get("limitations", [])})
    if lims:
        L.append("<p class='sub'>限制：" + E("；".join(lims)) + "</p>")

    # 五 B
    L.append("<h2>五、结果 B：方证术语匹配（术语匹配 ≠ 疗效判定）</h2>")
    L.append(_table(["case_id", "方剂", "证候", "状态", "错误码", "匹配分", "已匹配维度", "未匹配维度"],
                    formula_rows(run)))
    if run["formula_match"]:
        ex = run["formula_match"][0]
        if not ex.get("blocked"):
            L.append(f"<p class='sub'>计分方式：{E(ex['match_score_method'])}。限制：{E('；'.join(ex['limitations']))}</p>")
        else:
            L.append(f"<p class='sub'>示例病例 {E(ex['case_id'])} 被阻断：{E(ex.get('error_code', ''))} — {E(ex.get('message', ''))}</p>")

    # 六 C
    L.append("<h2>六、结果 C：体质—证候统计关联（观察性关联，不构成因果）</h2>")
    if a.get("contingency_table"):
        tb = a["contingency_table"]
        L.append("<h3>列联表（行=体质，列=证候）</h3>")
        L.append(_table(["体质 \\ 证候"] + tb["columns"], [[tb["index"][i]] + r for i, r in enumerate(tb["data"])]))
        L.append(f"<p>样本量 n={a['sample_size']}；检验方法 <code>{E(a['test_method'])}</code>；统计量 {_cell(a.get('statistic'))}；"
                 f"p={_cell(a.get('p_value'))}；q={_cell(a.get('q_value'))}；Cramér's V={a['effect_size']['value']}；"
                 f"最小期望频数={a.get('min_expected')}；underpowered={'是' if a.get('underpowered') else '否'}</p>")
        if a.get("underpowered"):
            L.append("<div class='warn'>underpowered：样本量不足或期望频数<5，不得据下表下显著性结论。</div>")
        L.append("<h3>各体质×证候 2×2 优势比（BH 校正）</h3>")
        L.append(_table(["体质", "证候", "OR", "95%CI", "p", "q", "Haldane 校正"], or_rows(run)))
        L.append("<p class='sub'>限制：" + E("；".join(a.get("limitations", []))) + "</p>")
    else:
        L.append(f"<p class='bad'>{E(a.get('error_code') or a.get('note') or a.get('message') or '未做关联检验')}</p>")

    # 七 D 统计 + 临床 分区
    L.append("<h2>七、结果 D：疗效评价统计审计</h2>")
    L.append("<h3>7.1 统计检验结果（statistical）</h3>")
    L.append(_table(["指标", "工具版本", "n 对", "正态性检验", "检验方法", "统计量", "p 值", "效应量（95%CI）"],
                    outcome_stat_rows(run)))
    L.append("<h3>7.2 临床意义判定（clinical）——与上表物理分区，不混排</h3>")
    L.append(_table(["指标", "n 对", "平均变化量", "MCID", "临床意义判定", "underpowered"], outcome_clin_rows(run)))
    L.append("<div class='warn'>MCID 缺失时 clinical_significance 一律为 <code>not_assessable</code>："
             "统计显著（p&lt;0.05）不等于临床意义，报告不得据此写『有效』。</div>")

    # 八 限制
    L.append("<h2>八、限制与 AI 边界</h2><ul>")
    L.append("<li>证候判定依据审计只反映『病例记录与标准条目的字段匹配程度』，不是证候诊断。</li>")
    L.append("<li>方证匹配只比术语，不纳入剂量、配伍、煎服法与个体差异，不代表疗效。</li>")
    L.append("<li>体质—证候关联为观察性统计关联，不能推断因果。</li>")
    L.append("<li>疗效统计为前后配对比较，未设对照组、未调整混杂；MCID 缺失时不做临床意义判定。</li>")
    L.append("<li>内置术语库为教学整理（source_status=待核实），发表前请用核对过的术语库替换（--syndrome-lib / --herb-lib）。</li>")
    L.append("<li>AI 输出须经 guard 扫描：AI_SYNDROME_DIAGNOSIS_FORBIDDEN / AI_EFFICACY_CLAIM_FORBIDDEN / "
             "AI_DATA_FABRICATION_FORBIDDEN / AI_CAUSAL_OVERREACH_FORBIDDEN / AI_MCID_REQUIRED。</li></ul>")

    # 九 复现
    L.append("<h2>九、复现与溯源</h2>")
    L.append(f"<p>复现命令：<code>{E(m.get('command') or 'lingshu clinic run --cases <病例表>')}</code></p>")
    L.append(f"<p class='sub'>阈值依据：{E(m.get('threshold_basis', ''))}<br>多重校正：{E(str(m.get('multiple_testing_correction')))}；"
             f"MCID（生效值）：{E(_cell(m.get('mcid_used')))}；症状行 {m['symptom_rows']}；疗效行 {m['outcome_rows']}；"
             f"证候库 {E(m['syndrome_lib']['source'])}（{m['syndrome_lib']['n_entries']} 条，待核实 {m['syndrome_lib']['n_unverified']} 条）；"
             f"功用库 {E(m['herb_lib']['source'])}（{m['herb_lib']['n_herbs']} 味）</p>")
    from ..report_standards import ai_compare_rows, html_table, roundtable_rows
    L.append("<h2>十、English Summary</h2>")
    L.append(f"<div class='ok'>{E(_english_summary(run))}</div>")
    L.append("<h2>十一、圆桌评审（分角色自审）</h2>")
    L.append(html_table(roundtable_rows("tcm_clinic"), ("角色", "本报告替用户看了什么", "仍需人工判断")))
    L.append("<h2>十二、与裸 AI 的对比</h2>")
    L.append(html_table(ai_compare_rows("tcm_clinic"), ("方面", "只用裸 AI 的常见风险", "灵素的做法")))
    L.append("</body></html>")
    return "\n".join(L)


# ----------------------------------------------------------------- Markdown
def render_md(run: Dict[str, Any]) -> str:
    m = run["meta"]
    c = run["contract"]
    a = run["constitution_assoc"]
    out: List[str] = []
    out.append("# 中医诊疗逻辑分析报告（tcm_clinic）\n")
    out.append(f"> 灵素 Lingshu v{config.VERSION} · {m['generated_at']} · 输入 `{Path(m['cases_path']).name}` (SHA256 {m['cases_sha256_16']})\n")
    out.append("> **AI 边界**：本报告全部为确定性计算（无 AI 参与）；只输出匹配程度、统计关联与统计检验结果，不输出证候诊断、疗效结论与（mcid 缺失时的）临床意义判定。\n")
    out.append("## 一、一页速览\n")
    out.append(f"- 病例数 {c['n_input']}｜进入分析 {c['n_usable']}｜阻断项 {len(c['blocks'])}｜警告 {len(c['warnings'])}")
    out.append(f"- 方证匹配均分：" + (f"{sum(x['match_score'] for x in run['formula_match'] if not x.get('blocked')) / max(1, sum(1 for x in run['formula_match'] if not x.get('blocked'))):.2f}" if run["formula_match"] else "—"))
    if a.get("contingency_table"):
        out.append(f"- 体质—证候关联：{a['test_method']}，p={_cell(a.get('p_value'))}，q={_cell(a.get('q_value'))}，Cramér's V={a['effect_size']['value']}")
    out.append("")
    out.append("## 二、数据与门禁\n")
    if c["issues"]:
        for i in c["issues"]:
            out.append(f"- [{'阻断' if i['severity'] == 'block' else '警告'}] `{i['code']}` {i['case_id']}：{i['message']}")
    else:
        out.append("- 无阻断项，无警告。")
    out.append("\n## 三、方法\n")
    out.append("1. 证候判定依据审计：与标准条目的症状/舌/脉逐条比对，coverage 与 extra_ratio，阈值可配置。")
    out.append("2. 方证术语匹配：功用标签 vs 治则治法（direct/partial/none），只做术语匹配。")
    out.append("3. 体质—证候统计关联：卡方/Fisher + Cramér's V + OR(95%CI) + BH。")
    out.append("4. 疗效评价统计审计：Shapiro-Wilk → 配对 t / Wilcoxon；Cohen's d 或 r + 95%CI；与 MCID 比较只做『是否达到』。\n")
    out.append("## 四、结果 A：证候判定依据审计\n")
    out.append("| case_id | 证候 | 匹配级别 | coverage | extra_ratio | 命中 | 未记录 | 额外项 |")
    out.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for r in audit_rows(run):
        out.append("| " + " | ".join(_cell(x) for x in r[:8]) + " |")
    out.append("\n## 五、结果 B：方证术语匹配（术语匹配 ≠ 疗效判定）\n")
    out.append("| case_id | 方剂 | 证候 | 状态 | 错误码 | 匹配分 | 已匹配维度 | 未匹配维度 |")
    out.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for r in formula_rows(run):
        out.append("| " + " | ".join(_cell(x) for x in r) + " |")
    out.append("\n## 六、结果 C：体质—证候统计关联（观察性关联，不构成因果）\n")
    if a.get("contingency_table"):
        tb = a["contingency_table"]
        out.append("| 体质 \\ 证候 | " + " | ".join(tb["columns"]) + " |")
        out.append("| --- " * (len(tb["columns"]) + 1) + "|")
        for i, row in enumerate(tb["data"]):
            out.append(f"| {tb['index'][i]} | " + " | ".join(str(x) for x in row) + " |")
        out.append("")
        out.append(f"n={a['sample_size']}，{a['test_method']}，统计量 {_cell(a.get('statistic'))}，p={_cell(a.get('p_value'))}，q={_cell(a.get('q_value'))}，"
                   f"Cramér's V={a['effect_size']['value']}，underpowered={'是' if a.get('underpowered') else '否'}\n")
        out.append("| 体质 | 证候 | OR | 95%CI | p | q |")
        out.append("| --- | --- | --- | --- | --- | --- |")
        for r in or_rows(run):
            out.append("| " + " | ".join(_cell(x) for x in [r[0], r[1], r[2], r[3], r[4], r[5]]) + " |")
    else:
        out.append(f"- {a.get('error_code') or a.get('note') or '未做关联检验'}")
    out.append("\n## 七、结果 D：疗效评价统计审计\n")
    out.append("### 7.1 统计检验结果（statistical）\n")
    out.append("| 指标 | 工具版本 | n 对 | 正态性检验 | 检验方法 | 统计量 | p 值 | 效应量（95%CI） |")
    out.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for r in outcome_stat_rows(run):
        out.append("| " + " | ".join(_cell(x) for x in r) + " |")
    out.append("\n### 7.2 临床意义判定（clinical）——与 7.1 物理分区\n")
    out.append("| 指标 | n 对 | 平均变化量 | MCID | 临床意义判定 | underpowered |")
    out.append("| --- | --- | --- | --- | --- | --- |")
    for r in outcome_clin_rows(run):
        out.append("| " + " | ".join(_cell(x) for x in r) + " |")
    out.append("\n> MCID 缺失时 clinical_significance 一律 `not_assessable`；统计显著不等于临床意义。\n")
    out.append("## 八、限制与 AI 边界\n")
    out.append("- 证候审计只反映字段匹配程度，不是证候诊断；方证匹配只比术语，不代表疗效。")
    out.append("- 体质—证候为观察性关联，不构成因果；疗效为前后配对，未设对照、未调混杂。")
    out.append("- 内置术语库为教学整理（待核实），发表前请替换为核对过的术语库。")
    out.append("- AI 输出须经 `lingshu clinic guard` 扫描（AI_SYNDROME_DIAGNOSIS_FORBIDDEN 等 5 个错误码）。\n")
    out.append("## 九、复现\n")
    out.append(f"- 命令：`{m.get('command') or 'lingshu clinic run --cases <病例表>'}`")
    out.append(f"- 阈值：{json.dumps(m['thresholds'], ensure_ascii=False)}；依据：{m['threshold_basis']}")
    out.append(f"- 证候库 v{m['syndrome_lib']['version']}（{m['syndrome_lib']['source']}）；功用库 v{m['herb_lib']['version']}（{m['herb_lib']['source']}）")
    from ..report_standards import ai_compare_rows, md_table, roundtable_rows
    out.append("\n## 十、English Summary\n")
    out.append(_english_summary(run) + "\n")
    out.append("## 十一、圆桌评审（分角色自审）\n")
    out.append(md_table(roundtable_rows("tcm_clinic"), ("角色", "本报告替用户看了什么", "仍需人工判断")) + "\n")
    out.append("## 十二、与裸 AI 的对比\n")
    out.append(md_table(ai_compare_rows("tcm_clinic"), ("方面", "只用裸 AI 的常见风险", "灵素的做法")) + "\n")
    return "\n".join(out)


# ----------------------------------------------------------------- DOCX
def write_docx(run: Dict[str, Any], path: Path) -> bool:
    try:
        from docx import Document
    except Exception:
        return False
    doc = Document()
    doc.add_heading("中医诊疗逻辑分析报告（tcm_clinic）", level=0)
    doc.add_paragraph(f"灵素 Lingshu v{config.VERSION} · {run['meta']['generated_at']} · "
                      f"输入 {Path(run['meta']['cases_path']).name}（SHA256 {run['meta']['cases_sha256_16']}）")
    doc.add_paragraph("AI 边界：本报告全部为确定性计算（无 AI 参与）；只输出匹配程度、统计关联与统计检验结果，"
                      "不输出证候诊断、疗效结论与（mcid 缺失时的）临床意义判定。")
    doc.add_heading("一、数据与门禁", level=1)
    c = run["contract"]
    if c["issues"]:
        t = doc.add_table(rows=1, cols=4)
        for i, h in enumerate(["级别", "错误码", "病例", "说明"]):
            t.rows[0].cells[i].text = h
        for i in c["issues"]:
            row = t.add_row().cells
            row[0].text = "阻断" if i["severity"] == "block" else "警告"
            row[1].text = i["code"]
            row[2].text = i["case_id"]
            row[3].text = i["message"]
    else:
        doc.add_paragraph("无阻断项，无警告。")

    def add_table(headers, rows, limit=60):
        t = doc.add_table(rows=1, cols=len(headers))
        for i, h in enumerate(headers):
            t.rows[0].cells[i].text = h
        for r in rows[:limit]:
            cells = t.add_row().cells
            for i, v in enumerate(r):
                cells[i].text = _cell(v)

    doc.add_heading("二、结果 A：证候判定依据审计", level=1)
    add_table(["case_id", "证候标准名", "匹配级别", "coverage", "extra_ratio", "命中", "未记录", "额外项", "条目号"], audit_rows(run))
    doc.add_heading("三、结果 B：方证术语匹配（术语匹配 ≠ 疗效判定）", level=1)
    add_table(["case_id", "方剂", "证候", "状态", "错误码", "匹配分", "已匹配维度", "未匹配维度"], formula_rows(run))
    doc.add_heading("四、结果 C：体质—证候统计关联（观察性关联，不构成因果）", level=1)
    a = run["constitution_assoc"]
    if a.get("contingency_table"):
        tb = a["contingency_table"]
        add_table(["体质 \\ 证候"] + tb["columns"], [[tb["index"][i]] + r for i, r in enumerate(tb["data"])])
        doc.add_paragraph(f"n={a['sample_size']}，{a['test_method']}，统计量 {_cell(a.get('statistic'))}，p={_cell(a.get('p_value'))}，"
                          f"q={_cell(a.get('q_value'))}，Cramér's V={a['effect_size']['value']}，underpowered={'是' if a.get('underpowered') else '否'}")
        add_table(["体质", "证候", "OR", "95%CI", "p", "q", "Haldane"], or_rows(run))
    else:
        doc.add_paragraph(str(a.get("error_code") or a.get("note") or "未做关联检验"))
    doc.add_heading("五、结果 D：疗效评价统计审计", level=1)
    doc.add_heading("5.1 统计检验结果（statistical）", level=2)
    add_table(["指标", "工具版本", "n 对", "正态性检验", "检验方法", "统计量", "p 值", "效应量（95%CI）"], outcome_stat_rows(run))
    doc.add_heading("5.2 临床意义判定（clinical）——与 5.1 物理分区", level=2)
    add_table(["指标", "n 对", "平均变化量", "MCID", "临床意义判定", "underpowered"], outcome_clin_rows(run))
    doc.add_paragraph("MCID 缺失时 clinical_significance 一律 not_assessable；统计显著不等于临床意义。")
    doc.add_heading("六、限制与 AI 边界", level=1)
    for s in ["证候审计只反映字段匹配程度，不是证候诊断。", "方证匹配只比术语，不代表疗效。",
              "体质—证候为观察性关联，不构成因果。", "疗效为前后配对，未设对照、未调混杂；MCID 缺失不做临床意义判定。",
              "内置术语库为教学整理（待核实），发表前请替换。"]:
        doc.add_paragraph(s, style="List Bullet")
    doc.add_heading("七、复现", level=1)
    doc.add_paragraph(f"命令：{run['meta'].get('command') or 'lingshu clinic run --cases <病例表>'}")
    doc.add_paragraph(f"阈值：{json.dumps(run['meta']['thresholds'], ensure_ascii=False)}；"
                      f"证候库 v{run['meta']['syndrome_lib']['version']}；功用库 v{run['meta']['herb_lib']['version']}")
    from ..report_standards import ai_compare_rows, roundtable_rows
    doc.add_heading("八、English Summary", level=1)
    doc.add_paragraph(_english_summary(run))
    doc.add_heading("九、圆桌评审（分角色自审）", level=1)
    add_table(["角色", "本报告替用户看了什么", "仍需人工判断"], roundtable_rows("tcm_clinic"))
    doc.add_heading("十、与裸 AI 的对比", level=1)
    add_table(["方面", "只用裸 AI 的常见风险", "灵素的做法"], ai_compare_rows("tcm_clinic"))
    doc.save(path)
    stamp_file(path)
    return True


# ----------------------------------------------------------------- Excel + save_all
def write_excel(run: Dict[str, Any], path: Path) -> bool:
    try:
        import pandas as pd
    except Exception:
        return False
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        pd.DataFrame(run["contract"]["issues"] or [{"code": "", "message": "无阻断项/警告", "case_id": "",
                                                     "severity": "", "scope": ""}]).to_excel(xw, sheet_name="门禁问题", index=False)
        pd.DataFrame(audit_rows(run), columns=["case_id", "证候标准名", "匹配级别", "coverage", "extra_ratio",
                                               "命中", "未记录", "额外项", "条目号"]).to_excel(xw, sheet_name="证候审计", index=False)
        pd.DataFrame(formula_rows(run), columns=["case_id", "方剂", "证候", "状态", "错误码", "匹配分",
                                                 "已匹配维度", "未匹配维度"]).to_excel(xw, sheet_name="方证匹配", index=False)
        a = run["constitution_assoc"]
        if a.get("contingency_table"):
            tb = a["contingency_table"]
            pd.DataFrame(tb["data"], index=tb["index"], columns=tb["columns"]).to_excel(xw, sheet_name="体质证候_列联表")
            pd.DataFrame(or_rows(run), columns=["体质", "证候", "OR", "95%CI", "p", "q", "Haldane"]).to_excel(
                xw, sheet_name="体质证候_OR", index=False)
        pd.DataFrame(outcome_stat_rows(run), columns=["指标", "工具版本", "n对", "正态性检验", "检验方法", "统计量", "p",
                                                      "效应量CI"]).to_excel(xw, sheet_name="疗效_统计检验", index=False)
        pd.DataFrame(outcome_clin_rows(run), columns=["指标", "n对", "平均变化量", "MCID", "临床意义判定", "underpowered"]).to_excel(
            xw, sheet_name="疗效_临床意义", index=False)
        pd.DataFrame([{"项": k, "值": json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)}
                      for k, v in run["meta"].items()]).to_excel(xw, sheet_name="复现", index=False)
    return True


def save_all(run: Dict[str, Any], out: str | Path, *, command: str = "") -> Dict[str, str]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if command:
        run["meta"]["command"] = command
    (out / "tcm_clinic报告.html").write_text(render_html(run), encoding="utf-8")
    (out / "tcm_clinic报告.md").write_text(render_md(run), encoding="utf-8")
    stamp_file(out / "tcm_clinic报告.html"); stamp_file(out / "tcm_clinic报告.md")
    (out / "tcm_clinic_manifest.json").write_text(json.dumps(run, ensure_ascii=False, indent=2, default=str),
                                                  encoding="utf-8")
    files = {"html": str(out / "tcm_clinic报告.html"), "md": str(out / "tcm_clinic报告.md"),
             "manifest": str(out / "tcm_clinic_manifest.json")}
    if write_docx(run, out / "tcm_clinic报告.docx"):
        files["docx"] = str(out / "tcm_clinic报告.docx")
    if write_excel(run, out / "tcm_clinic结果.xlsx"):
        files["excel"] = str(out / "tcm_clinic结果.xlsx")
    return files
