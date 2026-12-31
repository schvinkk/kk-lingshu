"""heritage：中医药 / 民族医药文化资源与药用资源保护档案（登记 → 确定性审计 → 报告）。

定位：
  - 不认定任何法定身份（非遗、地理标志、道地药材等），只对用户登记表做事实统计与“缺口提示”；
  - 每条提示都指向可执行的补充动作（补来源出处、补授权状态、补保护措施、去重）；
  - 不编造名录条目、不编造保护级别，模板里的示例一律写明“示例占位，请替换为真实登记”。
"""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from ..config import VERSION

# 规范列 → 中文列名（读取时按别名兼容）
FIELDS: Dict[str, Dict[str, Any]] = {
    "id": {"cn": "资源编号", "aliases": ["资源编号", "编号", "id", "ID", "序号"]},
    "name": {"cn": "资源名称", "aliases": ["资源名称", "名称", "name", "项目名称"]},
    "category": {"cn": "类别", "aliases": ["类别", "类型", "category", "项目类别"],
                 "hint": "传统医药非遗 / 传统知识 / 道地药材产区 / 典籍文献 / 民族医药技艺 / 药用植物资源 / 其他"},
    "system": {"cn": "所属体系或民族", "aliases": ["所属体系或民族", "体系", "民族", "system", "所属体系"]},
    "region": {"cn": "地区", "aliases": ["地区", "省份", "产区", "region", "所在地"]},
    "level": {"cn": "保护级别", "aliases": ["保护级别", "级别", "level", "名录级别"],
              "hint": "世界级 / 国家级 / 省级 / 市级 / 县级 / 未列入"},
    "registry_no": {"cn": "名录批次或编号", "aliases": ["名录批次或编号", "名录编号", "批次", "registry_no"]},
    "source": {"cn": "来源出处", "aliases": ["来源出处", "出处", "来源", "source", "文献出处"]},
    "authorization": {"cn": "授权/许可状态", "aliases": ["授权/许可状态", "授权状态", "授权", "许可", "authorization"],
                      "hint": "公开 / 授权使用 / 未授权 / 待确认"},
    "inheritance": {"cn": "传承状态", "aliases": ["传承状态", "存续状态", "inheritance"],
                    "hint": "活跃 / 一般 / 濒危 / 失传 / 待核实"},
    "measures": {"cn": "保护措施", "aliases": ["保护措施", "传承保护措施", "measures"]},
    "note": {"cn": "备注", "aliases": ["备注", "note", "说明"]},
}

TEMPLATE_HEADER = [FIELDS[k]["cn"] for k in FIELDS]

# 示例行：全部为“示例占位”，不得当作真实名录条目引用
TEMPLATE_ROWS = [
    ["示例-001", "示例占位：某民族医药传统炮制技艺（请替换为真实登记）", "民族医药技艺", "藏医示例", "示例省/示例州",
     "未列入", "", "示例占位：填写典籍/官网/文献出处", "待确认", "待核实", "示例占位：记录保护或传承措施", "示例占位，请删除后填写真实数据"],
    ["示例-002", "示例占位：某道地药材产区（请替换为真实登记）", "道地药材产区", "中医示例", "示例省/示例县",
     "未列入", "", "示例占位：填写政府公告/地方标准出处", "公开", "活跃", "", "示例占位"],
    ["示例-003", "示例占位：某民族医药口述传统知识（请替换为真实登记）", "传统知识", "苗医示例", "示例省/示例县",
     "未列入", "", "", "未授权", "濒危", "", "示例占位：用于演示‘缺来源/缺措施’告警"],
]

STATUS_ORDER = ("阻断", "警告", "提示")

# 建议取值词表（仅用于提示，不阻断；自定义取值允许但会被标出）
LEVELS = ("世界级", "国家级", "省级", "市级", "县级", "未列入")
AUTH_STATES = ("公开", "授权使用", "未授权", "待确认")
INHERIT_STATES = ("活跃", "一般", "濒危", "失传", "待核实")
LISTED_LEVELS = ("世界级", "国家级", "省级", "市级", "县级")


def _s(v: Any) -> str:
    if v is None:
        return ""
    try:
        if isinstance(v, float) and pd.isna(v):
            return ""
    except Exception:
        pass
    return str(v).strip()


def _canon_row(row: Dict[str, Any]) -> Dict[str, str]:
    low = {str(k).strip().lower(): v for k, v in row.items()}
    out: Dict[str, str] = {}
    for key, meta in FIELDS.items():
        val = ""
        for al in meta["aliases"]:
            if al.lower() in low and _s(low[al.lower()]):
                val = _s(low[al.lower()])
                break
        out[key] = val
    return out


def read_registry(path: str | Path) -> Dict[str, Any]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"找不到文化资源登记表：{p}")
    suf = p.suffix.lower()
    if suf == ".csv":
        df = pd.read_csv(p, dtype=str, keep_default_na=False)
    elif suf in (".xlsx", ".xls"):
        xls = pd.ExcelFile(p)
        sheet = None
        for s in xls.sheet_names:
            if "登记" in s or "heritage" in s.lower() or "资源" in s:
                sheet = s
                break
        df = pd.read_excel(xls, sheet_name=sheet or xls.sheet_names[0], dtype=str)
        df = df.fillna("")
    elif suf == ".json":
        raw = json.loads(p.read_text(encoding="utf-8"))
        rows = raw.get("records") if isinstance(raw, dict) else raw
        df = pd.DataFrame(rows or [])
    else:
        raise ValueError(f"不支持的登记表格式：{suf}（支持 .xlsx / .xls / .csv / .json）")
    records = [_canon_row(r) for r in df.to_dict("records")]
    # 去掉完全空行
    records = [r for r in records if any(r.values())]
    return {"records": records, "source": str(p), "format": suf.lstrip(".")}


def _is_placeholder(r: Dict[str, str]) -> bool:
    return "示例占位" in r.get("name", "")


def _item(rule: str, level: str, title: str, detail: str, location: str = "", suggestion: str = "") -> Dict[str, str]:
    return {"rule": rule, "level": level, "title": title, "detail": detail,
            "location": location, "suggestion": suggestion}


def _known_system_tokens() -> List[str]:
    """内置 13 个民族医药体系 + 中医/汉族的可识别名称（用于体系名称标准化提示）。"""
    from ..ethnic_medicine.vocab import SYSTEMS
    toks: List[str] = ["中医", "汉族", "中医药", "汉"]
    for k, v in SYSTEMS.items():
        cn = str(v.get("cn", ""))
        toks += [k, cn, str(v.get("en", ""))]
        for sep in ("（", "(", "·", " "):
            if sep in cn:
                toks.append(cn.split(sep)[0].strip())
    return sorted({t for t in toks if t}, key=len, reverse=True)


def _builtin_system_cns() -> List[str]:
    from ..ethnic_medicine.vocab import SYSTEMS
    return [str(v.get("cn")) for k, v in SYSTEMS.items() if k != "other" and v.get("cn")]


def _system_recognized(value: str) -> bool:
    v = value.strip().lower()
    if not v:
        return True
    return any(t.lower() in v or v in t.lower() for t in _known_system_tokens())


def audit(records: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """确定性审计：只查“登记是否完整、来源是否可溯、授权是否明确、保护措施是否跟上”。"""
    out: List[Dict[str, str]] = []
    seen: Dict[str, List[int]] = {}
    for i, r in enumerate(records, 1):
        rid = r.get("id") or str(i)
        loc = f"第 {i} 条（{rid}）"
        if _is_placeholder(r):
            out.append(_item("示例占位", "提示", "示例占位行尚未替换",
                             "该行是模板示例（名称含“示例占位”），不能当作真实登记引用。", loc,
                             "删除示例行或替换为真实登记数据后重新运行。"))
            continue
        if not r.get("name"):
            out.append(_item("必填缺失", "阻断", "缺少资源名称", "资源名称为空，无法唯一标识该条目。", loc, "补填资源名称。"))
        if not r.get("category"):
            out.append(_item("必填缺失", "阻断", "缺少类别", "类别为空，无法归类统计与弘扬展示。", loc, "补填类别（非遗/传统知识/道地药材产区/典籍文献等）。"))
        if not r.get("source"):
            out.append(_item("来源出处", "警告", "缺少来源出处",
                             "没有来源出处，无法追溯原文/公告，弘扬引用与学术写作都可能被质疑。", loc,
                             "补填可核对的出处（典籍版本+篇章、政府公告编号、官网链接、CNKI/DOI 等）。"))
        auth = r.get("authorization", "")
        if not auth:
            out.append(_item("授权与惠益分享", "警告", "授权/许可状态未登记",
                             "传统知识/民族医药知识常涉及知情同意与惠益分享，授权状态缺失。", loc,
                             "补填授权状态（公开/授权使用/未授权/待确认）；未授权内容不要公开发布或用于商业开发。"))
        elif auth in ("未授权", "待确认"):
            out.append(_item("授权与惠益分享", "警告", f"授权状态为“{auth}”",
                             "未授权或待确认的内容，发布/商用前应先取得持有人或社区同意。", loc,
                             "联系传承人/社区/主管部门确认授权与署名方式；发布时注明来源与惠益分享安排。"))
        if not r.get("level"):
            out.append(_item("保护级别", "提示", "保护级别未填",
                             "保护级别为空，无法判断该资源的保护层级与对应名录。", loc, "补填级别（世界级/国家级/省级/市级/县级/未列入）。"))
        inh = r.get("inheritance", "")
        if inh in ("濒危", "失传") and not r.get("measures"):
            out.append(_item("保护措施", "警告", f"传承状态为“{inh}”但未登记保护措施",
                             "已处于濒危/失传状态的资源，应尽快记录抢救性保护措施。", loc,
                             "补填保护措施（建档、口述史、影像记录、传习所、进校园/社区、专项经费等）。"))
        sysv = r.get("system", "")
        if sysv and "示例" not in sysv and not _system_recognized(sysv):
            out.append(_item("体系名称标准化", "提示", f"所属体系或民族“{sysv}”不在内置 13 个民族医药体系名称中",
                             f"体系名称写法不统一会妨碍归类统计与对外展示（内置：{'、'.join(_builtin_system_cns())}）。", loc,
                             "核对并改用标准名称（如“藏医”“苗医”“壮医”），确属其他体系请在备注写明依据来源。"))
        lvl = r.get("level", "")
        if lvl and lvl not in LEVELS:
            out.append(_item("取值规范", "提示", f"保护级别“{lvl}”不在建议词表内",
                             f"建议取值为：{' / '.join(LEVELS)}；自定义写法会妨碍分层统计。", loc, "核对后改用建议词表写法。"))
        if auth and auth not in AUTH_STATES:
            out.append(_item("取值规范", "提示", f"授权状态“{auth}”不在建议词表内",
                             f"建议取值为：{' / '.join(AUTH_STATES)}。", loc, "核对后改用建议词表写法。"))
        if inh and inh not in INHERIT_STATES:
            out.append(_item("取值规范", "提示", f"传承状态“{inh}”不在建议词表内",
                             f"建议取值为：{' / '.join(INHERIT_STATES)}。", loc, "核对后改用建议词表写法。"))
        rno = r.get("registry_no", "")
        if lvl in LISTED_LEVELS and not rno:
            out.append(_item("名录编号", "提示", "已填保护级别但未填名录批次或编号",
                             "已列入名录的资源应有批次/编号才能回查官方名录。", loc,
                             "补填名录批次或编号（如“第五批国家级非遗代表性项目名录 Ⅸ-XX”），并与官方公布信息核对。"))
        elif lvl == "未列入" and rno:
            out.append(_item("名录编号", "提示", "保护级别为“未列入”却填写了名录批次或编号",
                             "级别与名录编号互相矛盾，请核对后二选一。", loc, "核对级别是否应改为对应级别，或清空编号。"))
        if r.get("name"):
            seen.setdefault(r["name"], []).append(i)
    for name, idxs in seen.items():
        if len(idxs) > 1 and "示例占位" not in name:
            out.append(_item("重复登记", "警告", f"资源名称重复 {len(idxs)} 次：{name}",
                             "同一资源被登记多次会造成统计重复与保护措施口径混乱。", f"第 {idxs} 条",
                             "合并重复条目（保留一个主条目，其余在备注注明异名或别称）。"))
    out.sort(key=lambda x: (STATUS_ORDER.index(x["level"]) if x["level"] in STATUS_ORDER else 9, x["rule"]))
    return out


def _pct(a: int, b: int) -> float:
    return round(a / b * 100, 1) if b else 0.0


def summarize(records: List[Dict[str, str]]) -> Dict[str, Any]:
    real = [r for r in records if not _is_placeholder(r)]
    n = len(real)

    def cnt(key: str) -> Dict[str, int]:
        d: Dict[str, int] = {}
        for r in real:
            v = r.get(key) or "未填"
            d[v] = d.get(v, 0) + 1
        return dict(sorted(d.items(), key=lambda kv: -kv[1]))

    c = cnt("category")
    systems = {
        "中医": sum(1 for r in real if ("中医" in r.get("system", "") and "民族" not in r.get("system", ""))),
        "民族医": sum(1 for r in real if any(k in r.get("system", "") for k in ("藏", "蒙", "维", "傣", "苗", "壮", "瑶", "朝", "哈萨克", "彝", "回", "其他"))),
    }
    return {
        "n_total": len(records), "n_real": n, "n_placeholder": len(records) - n,
        "by_category": c, "by_system": systems, "by_region": cnt("region"), "by_level": cnt("level"),
        "by_inheritance": cnt("inheritance"), "by_authorization": cnt("authorization"),
        "n_with_source": sum(1 for r in real if r.get("source")),
        "n_with_auth": sum(1 for r in real if r.get("authorization")),
        "n_with_measures": sum(1 for r in real if r.get("measures")),
        "n_endangered": sum(1 for r in real if r.get("inheritance") in ("濒危", "失传")),
        "n_endangered_with_measures": sum(1 for r in real if r.get("inheritance") in ("濒危", "失传") and r.get("measures")),
        "pct_source": _pct(sum(1 for r in real if r.get("source")), n),
        "pct_auth": _pct(sum(1 for r in real if r.get("authorization")), n),
        "pct_measures": _pct(sum(1 for r in real if r.get("measures")), n),
    }


def from_ethnic(path: str | Path) -> Dict[str, Any]:
    """把 lingshu ethnic 的民族医记录表转成文化资源登记条目（草稿）。

    - 一条 ethnic 记录 → 一条 heritage 条目（类别=民族医药传统知识），来源出处取 source_text；
    - 授权状态默认“待确认”、传承状态默认“待核实”、保护级别留空，交由 heritage 审计提示用户补齐；
    - 不做任何改名或推断，仅原样搬运 + 标注来源记录号。
    """
    from ..ethnic_medicine.contract import read_ethnic
    from ..ethnic_medicine.vocab import SYSTEMS

    eth = read_ethnic(path)
    rows: List[Dict[str, str]] = []
    for i, r in enumerate(eth.get("records") or [], 1):
        sysname = _s(r.get("system")).lower()
        sys_cn = str(SYSTEMS.get(sysname, {}).get("cn", sysname or "未填"))
        formula = _s(r.get("formula_name_native"))
        disease = _s(r.get("disease_name_native"))
        name = formula or disease
        if formula and disease:
            name = f"{formula}（用于{disease}）"
        if not name:
            name = ""
        src_parts = []
        for k in ("source_text", "disease_term_source", "syndrome_term_source", "treatment_principle_source"):
            v = _s(r.get(k))
            if v and v not in src_parts:
                src_parts.append(v)
        rows.append({
            "id": _s(r.get("record_id")) or f"E{i:03d}",
            "name": name, "category": "民族医药传统知识", "system": sys_cn, "region": "",
            "level": "", "registry_no": "",
            "source": "；".join(src_parts),
            "authorization": "待确认", "inheritance": "待核实", "measures": "",
            "note": f"由 lingshu ethnic 记录 {_s(r.get('record_id')) or i} 自动转换；请补充地区/保护级别/授权/传承状态",
        })
    return {"records": rows, "source": str(path), "format": "ethnic"}


def write_template(out_dir: str | Path) -> Dict[str, str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    xlsx = out / "文化资源登记表_模板.xlsx"
    pd.DataFrame(TEMPLATE_ROWS, columns=TEMPLATE_HEADER).to_excel(xlsx, index=False)
    csvp = out / "文化资源登记表_模板.csv"
    with csvp.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(TEMPLATE_HEADER)
        w.writerows(TEMPLATE_ROWS)
    readme = out / "文化资源登记_填写说明.md"
    lines = ["# 文化资源登记表 · 填写说明", "",
             "> 表内 3 行均为**示例占位**，仅演示格式，请删除或替换为真实登记；灵素不会替你编造名录条目。", "",
             "| 列名 | 说明 |", "| --- | --- |"]
    for k, meta in FIELDS.items():
        lines.append(f"| {meta['cn']} | {meta.get('hint') or meta['aliases'][0]} |")
    lines += ["", "## 填写边界", "",
              "- 只登记**可核对**的条目：每条尽量写出处（典籍版本+篇章、政府公告编号、官网链接、DOI/CNKI 题录）。",
              "- 授权/许可状态关系传统知识保护与惠益分享：未授权/待确认的内容不要公开发布或商用。",
              "- 灵素不认定非遗、地理标志、道地药材等法定身份；如需法定结论，请以主管部门公布名录为准。",
              "- 民族医药术语与体系参考 `lingshu ethnic lib` 与 `docs/民族医药术语标准登记.md`（均标【待核实】）。", ""]
    readme.write_text("\n".join(lines), "utf-8")
    return {"xlsx": str(xlsx), "csv": str(csvp), "readme": str(readme)}


def run_heritage(data_path: Optional[str | Path] = None, out_dir: Optional[str | Path] = None,
                 records: Optional[List[Dict[str, str]]] = None, source: str = "") -> Dict[str, Any]:
    if records is not None:
        reg = {"records": records, "source": source or "(内存记录)", "format": "records"}
    elif data_path is not None:
        reg = read_registry(data_path)
    else:
        raise ValueError("缺少登记表：请提供 --data 或 --from-ethnic")
    records = reg["records"]
    findings = audit(records)
    stats = summarize(records)
    if stats["n_real"] == 0:
        findings.insert(0, _item("无真实登记", "阻断", "登记表中没有真实数据",
                                 "全部条目为空或仍是示例占位行，无法形成文化资源保护档案。", "整表",
                                 "用真实登记替换模板示例行（可运行 lingshu heritage init 重新取模板）。"))
    counts = {k: sum(1 for f in findings if f["level"] == k) for k in STATUS_ORDER}
    grade = "C" if counts["阻断"] else ("B" if counts["警告"] else "A")
    verdict = {"A": "登记完整、来源与授权基本清晰", "B": "可用但存在需要补齐的缺口（见警告项）",
               "C": "存在阻断项，需先补齐基本信息"}[grade]
    now = datetime.now()
    res: Dict[str, Any] = {
        "ok": counts["阻断"] == 0, "grade": grade, "verdict": verdict, "counts": counts,
        "findings": findings, "stats": stats, "records": records,
        "meta": {"version": VERSION, "generated_at": now.isoformat(timespec="seconds"),
                 "source": reg["source"], "format": reg["format"]},
        "declaration": "本模块只对用户登记表做事实统计与登记缺口提示，不认定非遗/地理标志/道地药材等法定身份；"
                       "保护与授权建议为通用合规提示（参考《非物质文化遗产法》《中医药法》、生物多样性公约/名古屋议定书精神），"
                       "具体以现行法律法规和主管部门认定为准。",
    }
    out = Path(out_dir) if out_dir else (Path(data_path).parent / "文化资源保护报告" if data_path else Path.cwd() / "文化资源保护报告")
    out.mkdir(parents=True, exist_ok=True)
    from .report import save_all
    res["files"] = save_all(res, out)
    return res
