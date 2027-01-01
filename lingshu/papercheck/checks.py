"""论文内部一致性 / 反向核查规则引擎（确定性、可解释、逐条给证据）。

所有规则只做“同一篇论文内部”的数学/统计/参数/表述自洽检查，不依赖外部数据库，
也不下“造假”定论——每条结论都给出可复核的算式与原文位置，最终判定由作者/导师人工确认。
"""
from __future__ import annotations

import math
import re
from typing import Dict, Iterable, List, Optional, Tuple

from .reader import PaperDoc, Table

# 常见中药/术语错别字 → 正确写法
HERB_TYPO = {
    "当日": "当归", "川穹": "川芎", "黄氏": "黄芪", "黄茋": "黄芪", "白木": "白术",
    "伏苓": "茯苓", "单参": "丹参", "红华": "红花", "甘早": "甘草", "止座": "止痉",
    "黄芩": "黄芩",
}

LEVEL_WEIGHT = {"高": 20, "中": 8, "低": 2}
LEVEL_CN = {"高": "高（确定性矛盾）", "中": "中（疑似问题，需人工复核）", "低": "低（表述/规范问题）"}


def F(rule: str, level: str, title: str, detail: str, evidence: str = "", location: str = "", suggestion: str = "") -> dict:
    return {"rule": rule, "level": level, "title": title, "detail": detail,
            "evidence": evidence, "location": location, "suggestion": suggestion}


def _num(s) -> Optional[float]:
    if s is None:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", str(s).replace(",", "").replace("，", ""))
    return float(m.group()) if m else None


def _nums(s) -> List[float]:
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", str(s).replace(",", ""))]


def _clean(s: str) -> str:
    return re.sub(r"\s+", "", str(s or ""))


def _sentences(text: str) -> List[str]:
    return [s.strip() for s in re.split(r"[。；;\n]", text) if s.strip()]


def _find_table(tables: Iterable[Table], *keywords: str) -> List[Table]:
    out = []
    for t in tables:
        h = _clean(" ".join(t.header))
        if all(k in h for k in keywords):
            out.append(t)
    return out


def _row_label(row: List[str]) -> str:
    return _clean(row[0]) if row else ""


def _norm_herb(name: str) -> str:
    name = _clean(name)
    return HERB_TYPO.get(name, name)


def _header_idx(header: List[str], *keys: str, exclude: Tuple[str, ...] = ()) -> List[int]:
    idx = []
    for i, h in enumerate(header):
        hh = _clean(h)
        if any(k in hh for k in keys) and not any(x in hh for x in exclude):
            idx.append(i)
    return idx


# ------------------------------------------------------------------ 1 网络拓扑
def check_network_topology(doc: PaperDoc) -> List[dict]:
    out = []
    seen = {}
    for sent in _sentences(doc.text):
        if "平均" not in sent or "度" not in sent or "节点" not in sent:
            continue
        mn = re.search(r"(\d+)\s*个?节点", sent)
        me = re.search(r"(\d+)\s*条(?:相互作用)?(?:边|边数|edges?)", sent)
        ma = re.search(r"平均(?:节点)?度(?:数)?\s*(?:为|是|约为|=|＝|：|:)?\s*(\d+(?:\.\d+)?)", sent)
        if not (mn and me and ma):
            continue
        v, e, stated = int(mn.group(1)), int(me.group(1)), float(ma.group(1))
        if v <= 1:
            continue
        calc = 2 * e / v
        if abs(calc - stated) > 0.05:
            key = (v, e, stated)
            if key in seen:
                seen[key]["evidence"] += " ｜ " + sent[:80]
            else:
                seen[key] = F("网络拓扑自洽", "高", "PPI 平均度与节点/边数不自洽",
                              f"节点 V={v}、边 E={e} 时，平均度 = 2E/V = {calc:.4f}，正文写 {stated:g}（相差 {abs(calc-stated):.2f}）。",
                              sent, "网络拓扑段落",
                              f"改为 {calc:.2f}，或核对节点/边数是否录入错误。")
                out.append(seen[key])
        md = re.search(r"密度\s*(?:为|是|=|＝|：|:)?\s*(0\.\d+)", sent)
        if md:
            dens = 2 * e / (v * (v - 1))
            if abs(dens - float(md.group(1))) > 0.002:
                out.append(F("网络拓扑自洽", "高", "PPI 网络密度与节点/边数不自洽",
                             f"密度 = 2E/(V(V-1)) = {dens:.4f}，正文写 {md.group(1)}。", sent, "网络拓扑段落",
                             f"改为 {dens:.4f}。"))
    return out


# ------------------------------------------------------------------ 2 阈值前后矛盾
_THRESH_RE = re.compile(r"(预测概率|概率|匹配分数|置信度评分|置信度|富集倍数|相关性评分)\s*(?:≥|>=|＞|>|不低于|不低于|＝|=)\s*(\d+(?:\.\d+)?)")


def check_threshold_conflict(doc: PaperDoc) -> List[dict]:
    groups: Dict[str, List[Tuple[float, str]]] = {}
    for m in _THRESH_RE.finditer(doc.text):
        key = m.group(1).replace("置信度评分", "置信度").replace("预测概率", "概率")
        val = float(m.group(2))
        a, b = max(0, m.start() - 25), min(len(doc.text), m.end() + 25)
        ctx = doc.text[a:b].replace("\n", " ")
        groups.setdefault(key, []).append((val, ctx))
    out = []
    for key, vals in groups.items():
        uniq = sorted({v for v, _ in vals})
        if len(uniq) < 2 or max(uniq) - min(uniq) < 0.05:
            continue
        ev = "；".join(f"{v:g}（…{ctx}…）" for v, ctx in vals[:6])
        out.append(F("阈值前后矛盾", "高", f"同一指标「{key}」的阈值前后不一致",
                     f"文中对「{key}」给出 {len(uniq)} 个不同阈值：{'、'.join(f'{x:g}' for x in uniq)}；方法学部分与结果部分必须用同一标准。",
                     ev, "方法/结果多处",
                     "统一筛选阈值，并在方法学只保留一处定义、结果处引用同一数值。"))
    return out


# ------------------------------------------------------------------ 3 度数序列过于规律
def check_degree_pattern(doc: PaperDoc) -> List[dict]:
    vals = [int(x) for x in re.findall(r"(?:度数|度值|Degree)\s*(?:=|＝|为|：|:)?\s*(\d+)", doc.text)]
    if len(vals) < 6:
        return []
    run = [vals[0]]
    best: List[int] = []
    for v in vals[1:]:
        if abs(v - run[-1]) == 1 and (len(run) < 2 or (v - run[-1]) == (run[-1] - run[-2])):
            run.append(v)
        else:
            if len(run) > len(best):
                best = run[:]
            run = [v]
    if len(run) > len(best):
        best = run[:]
    if len(best) >= 6:
        out = F("编造模式（数列规律）", "中", "核心靶点度值呈连续等差（每次恰好 ±1），疑似人工构造",
                f"连续 {len(best)} 个度值按公差 ±1 排列：{best}。真实 PPI 网络度值分布通常有跳跃，极少出现长串精确等差。",
                "度值序列：" + "、".join(str(x) for x in best), "PPI 拓扑结果",
                "回到 CytoScape/STRING 导出的 node table 逐项核对；如为真实数据请注明导出文件与版本（附原表）。")
        out["_seq"] = best
        return [out]
    return []


# ------------------------------------------------------------------ 4 样本量口径
def _fmt_src(n: int, src: str) -> dict:
    return {"n": n, "src": src}


def collect_sample_sizes(doc: PaperDoc) -> Dict[str, List[dict]]:
    cand: Dict[str, List[dict]] = {}
    units = "株|例|张|份|只|尾|头|羽|人|名"
    pat = re.compile(rf"(?:共|合计|总计|纳入|选出|选取|收集|合计纳入|共纳入|共收集|共选出|共选取)(?:纳入|收集|选取|随机抽取|随机选取|选出)?[^。；\n0-9]{{0,10}}?(?<!各)(\d+)\s*({units})")
    for sent in _sentences(doc.text):
        for m in pat.finditer(sent):
            n, u = int(m.group(1)), m.group(2)
            u = "例" if u in ("人", "名") else u
            tail = sent[m.end():m.end() + 8]
            gap = sent[m.start():m.start(1)]
            if any(w in gap for w in ("剔除", "排除", "去除", "脱落", "缺失", "全部", "各")):
                continue
            if u == "例" and ("处方" in tail or "处方" in sent[max(0, m.start() - 12):m.start()]):
                continue  # “收集432例DPN处方”实为处方张数，不能当作病例数
            cand.setdefault(u, []).append(_fmt_src(n, sent[:70]))
    # 正文“有效样本 D1（58）、D2（97）…”或“各…（58）”汇总 + 剔除数
    for sent in _sentences(doc.text):
        if "有效样本" in sent or "有效株数" in sent or "有效例数" in sent:
            nums = [int(float(x)) for x in re.findall(r"[（(](\d+)\s*(?:株|例|张|份|只|尾|头|羽)?[）)]", sent)]
            if len(nums) >= 3:
                raw = re.findall(r"(\d+)\s*(株|例|张|份)", sent)
                unit = raw[0][1] if raw else ("株" if "株" in sent else "例")
                tot = sum(nums)
                cand.setdefault(unit, []).append(_fmt_src(tot, f"有效样本分子项合计 {nums}（{sent[:50]}…）"))
                for sent2 in _sentences(doc.text):
                    mrem = re.search(r"剔除[^。；\n]{0,15}?(\d+)\s*(株|例|张|份)", sent2)
                    if mrem and mrem.group(2) == unit:
                        cand.setdefault(unit, []).append(_fmt_src(tot + int(mrem.group(1)),
                                                                    f"有效样本 {tot} + 剔除 {mrem.group(1)}＝{tot + int(mrem.group(1))}"))
                        break
    # 表内合计/总计行
    for t in doc.tables:
        hdr = t.header
        for row in t.rows[1:]:
            if _row_label(row) not in ("合计", "总计", "小计", "合计/平均", "总合计", "总数"):
                continue
            for ci, h in enumerate(hdr):
                hh = _clean(h)
                if any(k in hh for k in ("例数", "株数", "样本数", "总株数", "处数", "份数")) and "率" not in hh and "平均" not in hh:
                    v = _num(row[ci]) if ci < len(row) else None
                    if v is not None and abs(v - round(v)) < 1e-6:
                        unit = "株" if "株" in hh else "张" if "方" in hh or "张" in hh else "例"
                        cap = f"表「{t.caption[:24]}」" if t.caption else f"第{t.index}张表"
                        cand.setdefault(unit, []).append(_fmt_src(int(v), f"{cap} 合计行「{h}」"))
        # 形如“梯度总株数（株）”的整列求和
        for ci, h in enumerate(hdr):
            hh = _clean(h)
            if "总株数" in hh:
                vals = []
                for rr in t.rows[1:]:
                    if ci < len(rr) and _row_label(rr) not in ("合计", "总计"):
                        vv = _num(rr[ci])
                        if vv is not None and vv > 0 and abs(vv - round(vv)) < 1e-6:
                            vals.append(int(vv))
                if len(vals) >= 2:
                    cand.setdefault("株", []).append(_fmt_src(sum(vals), f"第{t.index}张表「{h}」各梯度合计 {sum(vals)}（{'+'.join(map(str, vals))}）"))
    # 去重合并
    for u in list(cand):
        seen = {}
        for it in cand[u]:
            seen.setdefault(it["n"], it["src"])
        cand[u] = [{"n": n, "src": s} for n, s in seen.items()]
    return cand


def check_sample_size(doc: PaperDoc) -> List[dict]:
    cand = collect_sample_sizes(doc)
    out = []
    for unit, items in cand.items():
        ns = sorted({it["n"] for it in items})
        if len(ns) < 2:
            continue
        # 只比较“同一数量级”的口径（最大/最小≤1.5）：避免把“总队列 432 例”与“疗效亚组 150 例”这类
        # 合理的主队列/子队列关系误报为矛盾；真正的抄录/编造矛盾（如 150 vs 152、600 vs 680）都在此范围内。
        clusters, cur = [], [ns[0]]
        for n in ns[1:]:
            if n / cur[0] <= 1.5:
                cur.append(n)
            else:
                clusters.append(cur)
                cur = [n]
        clusters.append(cur)
        for cl in clusters:
            if len(cl) < 2:
                continue
            sub = [it for it in items if it["n"] in cl]
            ev = "；".join(f"{it['n']}{unit} ← {it['src']}" for it in sub)
            out.append(F("样本量口径矛盾", "高", f"研究样本量（{unit}）出现 {len(cl)} 个互相矛盾的口径",
                         f"同篇论文中同一数量级的样本量分别写作 {'、'.join(f'{n}{unit}' for n in cl)}，无法同时成立。",
                         ev, "方法/结果与相关表格",
                         "回到原始记录重新清点：总纳入、剔除、各组合计必须一一对应，并在方法学只保留一套口径。"))
        # 额外：全试验种植/纳入总数 vs 表格逐梯度合计（如 600 株 vs 2100 株）
        gtotal = [it for it in items if "梯度总株数" in it["src"] or "各梯度合计" in it["src"]]
        gtext = [it for it in items if any(w in it["src"] for w in ("共选出", "共纳入", "共收集", "共选取", "试验材料")) and it not in gtotal]
        if unit == "株" and gtotal and gtext and gtext[0]["n"] != gtotal[0]["n"]:
            out.append(F("样本量口径矛盾", "高", "试验总株数与表格各梯度合计不符",
                         f"正文写 {gtext[0]['n']} 株，而表中逐密度/逐小区合计为 {gtotal[0]['n']} 株（相差 {abs(gtotal[0]['n'] - gtext[0]['n'])} 株）。",
                         f"{gtext[0]['n']}株 ← {gtext[0]['src']}；{gtotal[0]['n']}株 ← {gtotal[0]['src']}",
                         "方法 2.1 与试验设计表",
                         "按试验设计表重新核算：每小区株数×重复数×梯度数 应等于总株数，各梯度有效样本不应超过对应总株数。"))
    return out


# ------------------------------------------------------------------ 5 增长率/改善率
def check_growth_rate(doc: PaperDoc) -> List[dict]:
    out = []
    for t in doc.tables:
        hdr = [_clean(h) for h in t.header]
        ia = _header_idx(hdr, "前", "3月", "初始", exclude=("率", "改善值", "降低值", "增长", "变化"))
        ib = _header_idx(hdr, "后", "6月", "终", exclude=("率", "改善", "降低", "增长", "变化"))
        ir = _header_idx(hdr, "增长率", "增长幅度", "增幅", "改善率", "增长幅")
        idiff = _header_idx(hdr, "改善值", "降低值", "差值")
        if not ir:
            continue
        rcol = ir[0]
        mode = None
        if ia and ib:
            acol, bcol, mode = ia[0], ib[0], "前后"
        elif idiff and ia:
            dcol, acol, mode = idiff[0], ia[0], "差值"
        if mode is None:
            continue
        bad = []
        for row in t.rows[1:]:
            if max(acol, rcol) >= len(row) or (mode == "前后" and bcol >= len(row)):
                continue
            a, r = _num(row[acol]), _num(row[rcol])
            if a in (None, 0) or r is None:
                continue
            if mode == "前后":
                b = _num(row[bcol])
                if b is None:
                    continue
                calc = (b - a) / a * 100.0
            else:
                d = _num(row[idiff[0]])
                if d is None:
                    continue
                calc = d / a * 100.0
            if abs(calc - r) > max(0.3, abs(calc) * 0.005):
                bad.append((_row_label(row), a, row[bcol] if mode == "前后" else row[idiff[0]], r, calc))
        if bad:
            ev = "；".join(f"{lab}：按表复算={calc:.2f}%，表列={r:g}%（前={a:g}，后/差值={v}）" for lab, a, v, r, calc in bad)
            out.append(F("增长率/改善率复算", "高", f"第{t.index}张表（{t.caption or '无标题'}）增长率与原始数值不符",
                         f"共 {len(bad)} 行按表内数据复算的增长率与表中列值不一致。",
                         ev, f"表{t.index}",
                         "按（后−前）/前×100%（或改善值/治疗前×100%）重算，并同步修正正文中引用的结论。"))
    return out


# ------------------------------------------------------------------ 6 配对 t 值
def check_paired_t(doc: PaperDoc) -> List[dict]:
    out = []
    for t in doc.tables:
        hdr = [_clean(h) for h in t.header]
        in_ = _header_idx(hdr, "例数", "n")
        idf = _header_idx(hdr, "改善值", "降低值", "差值", "变化值")
        it = _header_idx(hdr, "t值", "t 值", "t")
        if not (in_ and idf and it):
            continue
        ncol, dcol, tcol = in_[0], idf[0], it[0]
        bad = []
        for row in t.rows[1:]:
            if max(ncol, dcol, tcol) >= len(row):
                continue
            n, diff_s, tv = _num(row[ncol]), row[dcol], _num(row[tcol])
            if not n or tv is None or "±" not in str(diff_s):
                continue
            m = re.match(r"\s*(-?\d+(?:\.\d+)?)\s*±\s*(\d+(?:\.\d+)?)", str(diff_s))
            if not m:
                continue
            mean, sd = float(m.group(1)), float(m.group(2))
            dec = len(m.group(2).split(".")[1]) if "." in m.group(2) else 0
            half = 0.5 * 10 ** (-dec)
            sd_lo, sd_hi = max(1e-9, sd - half), sd + half
            t_hi = mean / (sd_lo / math.sqrt(n))
            t_lo = mean / (sd_hi / math.sqrt(n))
            if not (t_lo * 0.985 <= tv <= t_hi * 1.015):
                bad.append((_row_label(row), n, mean, sd, tv, t_lo, t_hi))
        if bad:
            ev = "；".join(f"{lab}：n={n:g}, 差值={m:g}±{sd:g} → t 应在 [{lo:.2f}, {hi:.2f}]，表列 {tv:g}"
                           for lab, n, m, sd, tv, lo, hi in bad)
            out.append(F("配对 t 值复算", "中", f"第{t.index}张表的配对 t 值与均值±SD/例数不相容",
                         "配对 t = 差值均值 /（差值标准差/√n）；已考虑 SD 末位四舍五入，仍落在区间外。",
                         ev, f"表{t.index}", "用原始数据在 SPSS/R 中重跑配对 t 检验并贴出输出。"))
    return out


# ------------------------------------------------------------------ 7 关联规则自洽
def _freq_map(doc: PaperDoc) -> Dict[str, float]:
    mp: Dict[str, float] = {}
    for t in _find_table(doc.tables, "频次"):
        hdr = [_clean(h) for h in t.header]
        iname = _header_idx(hdr, "中药", "药物", "名称", "药名")
        ipct = _header_idx(hdr, "频率", "%")
        if not (iname and ipct):
            continue
        for row in t.rows[1:]:
            if max(iname[0], ipct[0]) >= len(row):
                continue
            name = _norm_herb(row[iname[0]])
            p = _num(row[ipct[0]])
            if name and p is not None:
                mp[name] = p
        if mp:
            break
    return mp


def check_assoc_rules(doc: PaperDoc) -> List[dict]:
    out = []
    tables = [t for t in doc.tables if "支持度" in _clean(" ".join(t.header)) and "置信度" in _clean(" ".join(t.header))]
    if not tables:
        return out
    fmap = _freq_map(doc)
    for t in tables:
        hdr = [_clean(h) for h in t.header]
        irule = _header_idx(hdr, "规则", "前项")
        isup = _header_idx(hdr, "支持度")
        iconf = _header_idx(hdr, "置信度")
        ilift = _header_idx(hdr, "提升度")
        if not (irule and isup and iconf):
            continue
        rc, sc, cc = irule[0], isup[0], iconf[0]
        lc = ilift[0] if ilift else None
        rules = []
        for row in t.rows[1:]:
            if max(rc, sc, cc) >= len(row):
                continue
            mrule = re.search(r"([^→>-]+?)\s*(?:→|->|=>)\s*(.+)$", row[rc])
            if not mrule:
                continue
            ants = [_norm_herb(x) for x in re.split(r"[,，、+＋]", mrule.group(1)) if x.strip()]
            cons = _norm_herb(mrule.group(2))
            s, c = _num(row[sc]), _num(row[cc])
            lift = _num(row[lc]) if lc is not None and lc < len(row) else None
            if s is None or c is None:
                continue
            rules.append({"ants": ants, "cons": cons, "sup": s, "conf": c, "lift": lift, "raw": row[rc]})
        # 对称规则支持度必须相等
        for i, r1 in enumerate(rules):
            if len(r1["ants"]) != 1:
                continue
            for r2 in rules[i + 1:]:
                if len(r2["ants"]) == 1 and r2["ants"][0] == r1["cons"] and r2["cons"] == r1["ants"][0]:
                    if abs(r1["sup"] - r2["sup"]) > 0.05:
                        out.append(F("关联规则自洽", "高",
                                     f"对称规则支持度不等：{r1['raw']} vs {r2['raw']}",
                                     "支持度(A→B) 与 支持度(B→A) 都等于同时含 A、B 的处方占比，数学上必须相等。",
                                     f"{r1['raw']} 支持度={r1['sup']:g}%；{r2['raw']} 支持度={r2['sup']:g}%；两者相差 {abs(r1['sup']-r2['sup']):.2f} 个百分点",
                                     f"表{t.index}", "回到原始处方矩阵重新跑 Apriori（如 SPSS Modeler / arules），核对支持度定义。"))
        for r in rules:
            if len(r["ants"]) != 1:
                continue
            a, b = r["ants"][0], r["cons"]
            fa = fmap.get(a)
            msg = None
            if fa:
                if r["sup"] > fa + 0.05:
                    msg = f"支持度 {r['sup']:g}% 大于前项「{a}」出现频率 {fa:g}%，不可能（支持度 ≤ 前项频率）。"
                else:
                    exp_conf = r["sup"] / fa * 100 if fa else None
                    if exp_conf is not None and abs(exp_conf - r["conf"]) > 0.2:
                        msg = (f"置信度应为 支持度/前项频率 = {r['sup']:g}/{fa:g} = {exp_conf:.2f}%，"
                               f"表列 {r['conf']:g}%；" + ("支持度恰等于前项频率，意味着前项出现时后项必然出现，置信度必须为 100%。" if abs(r["sup"] - fa) <= 0.05 else ""))
            if msg is None and fa is None:
                continue
            if msg:
                out.append(F("关联规则自洽", "高", f"关联规则不成立：{r['raw']}",
                             msg,
                             f"{r['raw']}：支持度={r['sup']:g}%、置信度={r['conf']:g}%、前项「{a}」频率={fa:g}%",
                             f"表{t.index}", "重跑关联规则；支持度=同时含前/后项处方数÷总处方数，置信度=同时含前/后项处方数÷前项处方数。"))
                continue
            fb = fmap.get(b)
            if fb and r["lift"] is not None:
                exp_lift = r["conf"] / fb
                if abs(exp_lift - r["lift"]) > 0.05:
                    out.append(F("关联规则自洽", "中", f"提升度不相容：{r['raw']}",
                                 f"提升度 = 置信度 / 后项频率 = {r['conf']:g}/{fb:g} = {exp_lift:.2f}，表列 {r['lift']:g}。",
                                 f"{r['raw']}：置信度={r['conf']:g}%、后项频率={fb:g}%、提升度={r['lift']:g}",
                                 f"表{t.index}", "按 lift=conf/support(后项) 重算。"))
    return out


# ------------------------------------------------------------------ 8 表格合计行
def check_table_totals(doc: PaperDoc) -> List[dict]:
    out = []
    for t in doc.tables:
        if len(t.rows) < 3:
            continue
        hdr = t.header
        total_rows = [i for i, r in enumerate(t.rows) if _row_label(r) in ("合计", "总计", "总合计")]
        if not total_rows:
            continue
        ti = total_rows[0]
        trow = t.rows[ti]
        for ci, h in enumerate(hdr):
            hh = _clean(h)
            if any(k in hh for k in ("率", "%", "占比", "平均", "序号", "排名", "编号")):
                continue
            if ci >= len(trow):
                continue
            tv = _num(trow[ci])
            if tv is None:
                continue
            vals = []
            ok = True
            for ri, row in enumerate(t.rows[1:], start=1):
                if ri == ti or ri in total_rows:
                    continue
                if ci >= len(row) or _row_label(row) in ("合计", "总计", "平均"):
                    continue
                cell = str(row[ci]).strip()
                if not re.fullmatch(r"-?\d+(?:\.\d+)?", cell.replace(",", "")):
                    ok = False
                    break
                vals.append(float(cell.replace(",", "")))
            if not ok or len(vals) < 2:
                continue
            s = sum(vals)
            if abs(s - tv) > max(0.05, len(vals) * 1e-6):
                out.append(F("表格合计行自洽", "高", f"第{t.index}张表「{h}」列分项之和 ≠ 合计行",
                             f"分项 {'+'.join(f'{v:g}' for v in vals)} = {s:g}，合计行写 {tv:g}（差 {s-tv:g}）。",
                             f"第{t.index}张表（{t.caption or '无标题'}）列「{h}」", f"表{t.index}", "核对原始统计表并更正合计或分项。"))
    return out


# ------------------------------------------------------------------ 9 频数×百分比 & 有效率
def _table_n(t: Table) -> Optional[int]:
    m = re.search(r"[nN]\s*=\s*(\d+)", t.caption or "")
    if m:
        return int(m.group(1))
    for row in t.rows:
        if _row_label(row) in ("合计", "总计", "总合计"):
            return None
    return None


def check_percent_count(doc: PaperDoc) -> List[dict]:
    out = []
    fallback_n = None
    for tt in doc.tables:
        fallback_n = _table_n(tt)
        if fallback_n:
            break
    for t in doc.tables:
        hdr = [_clean(h) for h in t.header]
        n = _table_n(t) or fallback_n
        ci_n = _header_idx(hdr, "例数", "n")
        # 有效率表：显效 / 有效 / 无效 / 总有效率
        ie1, ie2, ie3 = _header_idx(hdr, "显效"), _header_idx(hdr, "有效", exclude=("总有效", "有效率")), _header_idx(hdr, "无效")
        itot = _header_idx(hdr, "总有效率")
        if ie1 and ie2 and ie3 and itot:
            bad = []
            for row in t.rows[1:]:
                if _row_label(row) in ("合计", "总计", "合计/平均"):
                    continue
                rn = _num(row[ci_n[0]]) if ci_n and ci_n[0] < len(row) else None
                if not rn:
                    continue
                c1, c2 = _num(row[ie1[0]]), _num(row[ie2[0]])
                rt = _num(row[itot[0]])
                if c1 is None or c2 is None or rt is None:
                    continue
                calc = (c1 + c2) / rn * 100
                if abs(calc - rt) > 0.15:
                    bad.append((_row_label(row), rn, c1 + c2, rt, calc))
            if bad:
                ev = "；".join(f"{lab}：n={rn:g}，(显效+有效)={s:g} → {calc:.1f}%，表列 {rt:g}%" for lab, rn, s, rt, calc in bad)
                out.append(F("频数×百分比复算", "高", f"第{t.index}张表总有效率与例数不符", "总有效率应为 (显效+有效)/例数×100%。",
                             ev, f"表{t.index}", "重算总有效率。"))
            continue
        if n is None:
            continue
        ic = _header_idx(hdr, "例数", "频次", "株数", "处方数")
        ip = [i for i, h in enumerate(hdr)
              if any(k in h for k in ("构成比", "占比", "频率", "比例"))
              or ("%" in h and not any(x in h for x in ("改善", "增长", "有效", "率")))]
        ic = [i for i in ic if i not in ip]
        if not (ic and ip):
            continue
        cc, pc = ic[0], ip[0]
        bad = []
        for row in t.rows[1:]:
            if _row_label(row) in ("合计", "总计", "总合计", "平均"):
                continue
            if max(cc, pc) >= len(row):
                continue
            c, p = _num(row[cc]), _num(row[pc])
            if c is None or p is None:
                continue
            calc = c / n * 100
            if abs(calc - p) > 0.06:
                bad.append((_row_label(row), c, p, calc))
        if bad:
            ev = "；".join(f"{lab}：{c:g}/{n}={calc:.2f}%，表列 {p:g}%" for lab, c, p, calc in bad[:6])
            out.append(F("频数×百分比复算", "高", f"第{t.index}张表的频数×百分比与 n={n} 不符",
                         "百分比应为 频数 ÷ 表头声明的样本量 ×100%。", ev, f"表{t.index}", "重算百分比或核对样本量。"))
    return out


# ------------------------------------------------------------------ 10 累计占比与高频药下界
def check_cumulative_share(doc: PaperDoc) -> List[dict]:
    out = []
    for sent in _sentences(doc.text):
        m = re.search(r"(?:频率|使用频率)\s*(?:≥|>=)\s*(\d+(?:\.\d+)?)\s*%[^。；]{0,25}?共(?:有)?\s*(\d+)\s*味[^。；]{0,30}?累计[^。；]{0,15}?([\d.]+)\s*%", sent)
        if not m:
            continue
        thr, k, share = float(m.group(1)), int(m.group(2)), float(m.group(3))
        mt = re.search(r"总(?:用药)?频次[^。；\n]{0,15}?(\d+)\s*(?:次|条)?", doc.text)
        mp = re.search(r"(\d+)\s*张(?:有效)?处方", doc.text)
        if not (mt and mp):
            continue
        total_freq, n_rx = int(mt.group(1)), int(mp.group(1))
        ftables = []
        for t in doc.tables:
            hdr = [_clean(h) for h in t.header]
            if _header_idx(hdr, "频次") and _header_idx(hdr, "%", "频率"):
                iz = _header_idx(hdr, "频次")[0]
                runs = []
                for row in t.rows[1:]:
                    if iz < len(row):
                        v = _num(row[iz])
                        if v is not None and 0 < v <= n_rx:
                            runs.append(v)
                if runs:
                    ftables.append(runs)
        if not ftables:
            continue
        shown = ftables[0]
        if len(shown) >= k:
            continue
        per_min = math.ceil(thr / 100.0 * n_rx - 1e-9)
        lower = sum(shown) + (k - len(shown)) * per_min
        claimed = total_freq * share / 100.0
        if lower > claimed * 1.005 + 1:
            out.append(F("高频药累计频次自洽", "高",
                         f"“频率≥{thr:g}% 共 {k} 味、累计占 {share:g}%”与表中频次下限矛盾",
                         f"每个“频率≥{thr:g}%”的药至少出现 {per_min} 次（{n_rx}张处方×{thr:g}%）。"
                         f"表中前 {len(shown)} 味合计 {sum(shown):g} 次，余 {k-len(shown)} 味至少 {per_min*(k-len(shown))} 次，"
                         f"累计下限 {lower:g} 次，占总频次 {total_freq} 的 {lower/total_freq*100:.1f}%，高于文中写的 {share:g}%（≈{claimed:.0f} 次）。",
                         f"表中前{len(shown)}味频次合计={sum(shown):g}；下限={lower:g}；文中累计={claimed:.1f}",
                         "药物频次段落/表", "补齐第 21–35 味药频次表，重算累计频次占比。"))
    return out


# ------------------------------------------------------------------ 11 方差分析缺 F 值
def check_anova_no_F(doc: PaperDoc) -> List[dict]:
    txt = doc.text
    if ("方差分析" in txt or "ANOVA" in txt) and re.search(r"P\s*[<≤]", txt) and not re.search(r"(?:F\s*(?:值)?|F)\s*[=＝]\s*\d", txt):
        return [F("统计量完整性", "中", "声称做方差分析并报告 P 值，但全文未给出 F 值/自由度",
                  "单因素方差分析的规范报告应含 F(df组间, df组内)=值、P 值和多重比较方法；仅有 P 值与显著性字母无法复核。",
                  "检索到「方差分析」与「P<0.05」，未检索到任何「F=数值」", "统计方法/结果表",
                  "补报 F 值、自由度与多重比较结果（如 F(4,15)=…，P<0.05，LSD 法）。")]
    return []


# ------------------------------------------------------------------ 12 时间线
def check_timeline(doc: PaperDoc) -> List[dict]:
    txt = re.sub(r"\s+", "", doc.text)
    m = re.search(r"(?:起止日期|研究起止|起止时间)[：:]?(\d{4})[.年](\d{1,2})[.月](?:\d{1,2}日?)?[—\-~至]+(\d{4})[.年](\d{1,2})[.月]", txt)
    if not m:
        return []
    sy, sm, ey, em = map(int, m.groups())
    start, end = sy * 12 + sm, ey * 12 + em
    kws = ("试验", "出苗", "播种", "采收", "测定", "采样", "移栽", "收获", "干预", "给药", "随访")
    bad = []
    for sent in _sentences(doc.text):
        if "起止" in sent or not any(k in sent for k in kws):
            continue
        for mm in re.finditer(r"(\d{4})\s*年\s*(\d{1,2})\s*月", sent):
            y, mo = int(mm.group(1)), int(mm.group(2))
            if y < 1990:
                continue
            v = y * 12 + mo
            if v < start - 1 or v > end + 1:
                bad.append((y, mo, sent[:90]))
    if not bad:
        return []
    uniq = []
    for y, mo, sent in bad:
        if (y, mo) not in [(a, b) for a, b, _ in uniq]:
            uniq.append((y, mo, sent))
    ev = "；".join(f"{y}年{mo}月（{sent}…）" for y, mo, sent in uniq[:4])
    return [F("研究时间线矛盾", "中", f"正文试验时间超出封面起止日期（{sy}.{sm}–{ey}.{em}）",
              f"封面写研究起止为 {sy}年{sm}月–{ey}年{em}月，但正文试验描述出现 {'、'.join(f'{y}年{mo}月' for y, mo, _ in uniq)}；"
              "说明封面日期、试验实施时间或论文数据来源至少有一处不实。",
              ev, "封面起止日期 vs 正文方法",
              "按真实试验时间统一封面、正文与原始记录；若为跨年试验请如实写明。")]


# ------------------------------------------------------------------ 13 中药名/术语错字
def check_typos(doc: PaperDoc) -> List[dict]:
    out = []
    for wrong, right in HERB_TYPO.items():
        if wrong == right:
            continue
        n = doc.text.count(wrong)
        n += sum(1 for t in doc.tables for r in t.rows for c in r if wrong in c)
        if n == 0:
            continue
        if right in doc.text or any(right in c for t in doc.tables for r in t.rows for c in r):
            idx = doc.text.find(wrong)
            ctx = doc.text[max(0, idx - 20):idx + 25].replace("\n", " ") if idx >= 0 else f"表格单元格中出现 {wrong}"
            out.append(F("术语规范", "低", f"疑似错别字：{wrong} → {right}",
                         f"全文出现「{wrong}」{n} 次，同时正确写法「{right}」也在使用；中药名/术语必须统一。",
                         ctx, "正文/表格", f"全局替换为「{right}」并校对相关表格表头。"))
    return out


# ------------------------------------------------------------------ 14 成分/样本总数口径（成分数多处不同）
def check_ingredient_count(doc: PaperDoc) -> List[dict]:
    hits: Dict[str, List[Tuple[int, str]]] = {}
    for m in re.finditer(r"(\d+)\s*种(?:化学成分|化合物|活性成分|主要活性成分|有效成分)", doc.text):
        n = int(m.group(1))
        a, b = max(0, m.start() - 22), min(len(doc.text), m.end() + 10)
        ctx = doc.text[a:b].replace("\n", " ")
        # 区分“筛选后得到 N 种”与“含 N 种”只记录数字集合
        hits.setdefault("成分数", []).append((n, ctx))
    out = []
    if hits.get("成分数"):
        ns = sorted({n for n, _ in hits["成分数"]})
        # 只有在同一数量级且互不构成包含/筛选关系时才提示
        if len(ns) >= 2 and max(ns) / max(1, min(ns)) < 2.0:
            ev = "；".join(f"{n}（…{ctx.strip()[:70]}…）" for n, ctx in hits["成分数"][:6])
            out.append(F("成分数口径", "中", f"化学成分数量出现多个不同口径：{'、'.join(map(str, ns))}",
                         "同一对象（如药材化学成分）在不同章节反复给出不同总数，需说明各自是“检索命中/去重后/ADME 筛选后”的哪一步。",
                         ev, "摘要/引言/2.2 化学成分部分",
                         "统一口径：检索总数→去重→ADME 筛选→最终活性成分，每步标注数值并前后一致。"))
    return out


# ------------------------------------------------------------------ 汇总
# ------------------------------------------------------------------ 15 P 值方向说反
_NEG_SIG_TXT = r"(?:差异)?(?:无|不具有)(?:统计学|显著)(?:意义|差异)"
_POS_SIG_TXT = r"(?:差异)?(?:有|具有)(?:统计学|显著)(?:意义|差异)"
_PLT_BAD = re.compile(_NEG_SIG_TXT + r"\s*[（(]?\s*[Pp]\s*[<＜]\s*0?\.0?5\b|"
                      r"[Pp]\s*[<＜]\s*0?\.0?5\s*[)）]?\s*[，,]?\s*" + _NEG_SIG_TXT)
_PGT_BAD = re.compile(_POS_SIG_TXT + r"\s*[（(]?\s*[Pp]\s*[>＞]\s*0?\.0?5\b|"
                      r"[Pp]\s*[>＞]\s*0?\.0?5\s*[)）]?\s*[，,]?\s*" + _POS_SIG_TXT)


def check_p_value_direction(doc: PaperDoc) -> List[dict]:
    """P<0.05 被说成“无统计学意义”，或 P>0.05 被说成“有统计学意义”（统计解释说反）。"""
    out: List[dict] = []
    for sent in _sentences(doc.text):
        if not ("P" in sent or "p" in sent):
            continue
        if _PLT_BAD.search(sent):
            out.append(F("P 值方向说反", "高", "P < 0.05 却解释为“无统计学意义/无显著差异”",
                         "P < 0.05 表示差异有统计学意义；此处结论方向写反了。", sent[:180], "结果/讨论",
                         "改为“差异有统计学意义（P < 0.05）”，或核对是否把 P 值与显著性水平写反。"))
        if _PGT_BAD.search(sent):
            out.append(F("P 值方向说反", "高", "P > 0.05 却解释为“有统计学意义/显著差异”",
                         "P > 0.05 表示差异无统计学意义；此处结论方向写反了。", sent[:180], "结果/讨论",
                         "改为“差异无统计学意义（P > 0.05）”，或核对是否把 P 值与显著性水平写反。"))
    return out


# ------------------------------------------------------------------ 16 性别例数合计数
_SEX_MF = re.compile(r"(\d+)\s*例[^。；\n]{0,40}?男(?:性)?\s*(\d+)\s*例[^。；\n]{0,25}?女(?:性)?\s*(\d+)\s*例")
_SEX_FM = re.compile(r"(\d+)\s*例[^。；\n]{0,40}?女(?:性)?\s*(\d+)\s*例[^。；\n]{0,25}?男(?:性)?\s*(\d+)\s*例")


def check_sex_count_sum(doc: PaperDoc) -> List[dict]:
    """同一句里写“N 例，男 x 例，女 y 例”，x+y 必须等于 N。"""
    out: List[dict] = []
    seen = set()
    for sent in _sentences(doc.text):
        if "男" not in sent or "女" not in sent:
            continue
        for pat, m_f, f_f in ((_SEX_MF, 2, 3), (_SEX_FM, 3, 2)):
            for m in pat.finditer(sent):
                n = int(m.group(1))
                male, female = int(m.group(m_f)), int(m.group(f_f))
                if male + female != n and (n, male, female) not in seen:
                    seen.add((n, male, female))
                    out.append(F("性别例数合计", "高", "总例数与男、女例数之和不等",
                                 f"总数 {n} 例，但男 {male} 例 + 女 {female} 例 = {male + female} 例，相差 {abs(male + female - n)} 例。",
                                 sent[:180], "结果",
                                 "核对男/女例数或总例数，补齐缺失性别信息（如“性别不详”）后使两者一致。"))
    return out


# ------------------------------------------------------------------ 17 疾病缩写首现未定义
def check_abbrev_first_use(doc: PaperDoc) -> List[dict]:
    """已知疾病缩写（MAFLD/T2DM 等）首次出现必须先给“中文全称（English full name，缩写）”。"""
    from ..disease_names import abbrev_issues
    out: List[dict] = []
    for it in abbrev_issues(doc.text or ""):
        level = it["level"]
        title = (f"疾病缩写 {it['abbr']} 首次出现未给全称" if it["kind"] == "bare"
                 else f"疾病缩写 {it['abbr']} 仅给中文全称、缺英文全称")
        out.append(F("缩写首现未定义", level, title, str(it["detail"]), str(it["snippet"]),
                     "摘要/正文首次出现处", str(it["suggestion"])))
    return out


CHECKS = [
    ("network_topology", "网络拓扑自洽", check_network_topology),
    ("threshold_conflict", "阈值前后矛盾", check_threshold_conflict),
    ("degree_pattern", "度值数列规律", check_degree_pattern),
    ("sample_size", "样本量口径", check_sample_size),
    ("growth_rate", "增长率/改善率", check_growth_rate),
    ("paired_t", "配对 t 复算", check_paired_t),
    ("assoc_rules", "关联规则自洽", check_assoc_rules),
    ("table_totals", "表格合计自洽", check_table_totals),
    ("percent_count", "频数×百分比", check_percent_count),
    ("cumulative_share", "累计占比自洽", check_cumulative_share),
    ("anova_f", "方差分析 F 值", check_anova_no_F),
    ("timeline", "研究时间线", check_timeline),
    ("typos", "术语规范", check_typos),
    ("ingredient_count", "成分数口径", check_ingredient_count),
    ("p_value_direction", "P 值方向说反", check_p_value_direction),
    ("sex_count_sum", "性别例数合计", check_sex_count_sum),
    ("abbrev_first_use", "缩写首现未定义", check_abbrev_first_use),
]


def run_checks(doc: PaperDoc) -> List[dict]:
    findings: List[dict] = []
    for key, name, fn in CHECKS:
        try:
            findings.extend(fn(doc))
        except Exception as exc:  # 单条规则异常不拖垮整篇报告
            findings.append(F("引擎提示", "低", f"规则 {name} 执行异常", f"{type(exc).__name__}: {exc}", "", "", "请反馈该论文以便修复规则。"))
    # 英文论文专项规则（v0.38.0）：仅在文本/表格出现英文模式时才会触发
    try:
        from . import checks_en
        for fn in (checks_en.check_en_network_topology, checks_en.check_en_threshold_conflict,
                   checks_en.check_en_growth_rate, checks_en.check_en_assoc_rules,
                   checks_en.check_en_table_totals, checks_en.check_en_sample_size,
                   checks_en.check_en_anova_no_f, checks_en.check_en_p_zero,
                   checks_en.check_en_ci_order):
            findings.extend(fn(doc))
    except Exception as exc:  # noqa: BLE001
        findings.append(F("引擎提示", "低", "英文规则执行异常", f"{type(exc).__name__}: {exc}", "", "", "请反馈该论文以便修复规则。"))
    findings.sort(key=lambda f: ({"高": 0, "中": 1, "低": 2}.get(f["level"], 3), f["rule"]))
    return findings


def score_findings(findings: List[dict]) -> dict:
    c = {"高": 0, "中": 0, "低": 0}
    for f in findings:
        c[f["level"]] = c.get(f["level"], 0) + 1
    score = max(0, 100 - 20 * c["高"] - 8 * c["中"] - 2 * c["低"])
    if c["高"] == 0 and score >= 90:
        grade, verdict = "A", "未发现确定性硬伤（仍建议人工复核统计与原始数据）"
    elif c["高"] <= 1 and score >= 75:
        grade, verdict = "B", "发现少量不一致，建议逐条核对后再投稿"
    elif c["高"] <= 2 and score >= 55:
        grade, verdict = "C", "发现多处硬伤/疑似问题，需按清单逐条复核并修正"
    else:
        grade, verdict = "D", "多处数学/统计自相矛盾，疑似数据编造，须整篇复核原始数据"
    return {"score": score, "grade": grade, "verdict": verdict, "counts": c}
