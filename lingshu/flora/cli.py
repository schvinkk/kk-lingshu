"""flora 的 CLI 命令实现（由 lingshu/cli.py 注册）。"""

from __future__ import annotations

import datetime as _dt
import json
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from .. import config
from . import analyses as FA
from . import report as FR
from .contract import ERRORS, read_samples, validate
from .species import list_species, normalize_species
from .types import TYPES, get as get_type

TEMPLATE_SHEETS: Dict[str, List[str]] = {
    "样本表": ["sample_id", "project_id", "species_name", "species_name_raw", "taxon_id", "sample_part",
             "locality", "latitude", "longitude", "altitude", "collection_date", "voucher_specimen_id",
             "identification_method", "group", "treatment", "genotype_group", "env_source", "env_version",
             "env_resolution", "presence", "synthetic", "method", "notes"],
    "指标": ["样本中每个测定指标一列（如 多糖含量、株高、根径、Shannon、含量mg/g 等），列名即指标名"],
}


def _example_df(study_type: str) -> pd.DataFrame:
    """生成示例样本表：明确标 synthetic=1，仅供格式示范。"""
    rows = []
    base = [
        ("DEMO001", "Panax notoginseng", "云南文山", 104.24, 23.37, "对照组"),
        ("DEMO002", "Panax notoginseng", "云南文山", 104.26, 23.39, "对照组"),
        ("DEMO003", "Panax notoginseng", "云南文山", 104.22, 23.35, "对照组"),
        ("DEMO004", "Panax notoginseng", "云南文山", 104.28, 23.41, "处理组"),
        ("DEMO005", "Panax notoginseng", "云南文山", 104.30, 23.43, "处理组"),
        ("DEMO006", "Panax notoginseng", "云南文山", 104.20, 23.33, "处理组"),
    ]
    for sid, sp, loc, lon, lat, grp in base:
        rows.append({
            "sample_id": sid, "project_id": "DEMO", "species_name": sp, "species_name_raw": "三七",
            "taxon_id": "", "sample_part": "根", "locality": loc, "latitude": lat, "longitude": lon,
            "altitude": 1500, "collection_date": "2025-10-01", "voucher_specimen_id": "",
            "identification_method": "形态鉴定+DNA条形码", "group": grp, "treatment": grp,
            "genotype_group": grp, "env_source": "WorldClim 2.1", "env_version": "2.1",
            "env_resolution": "30 arc-sec", "presence": 1, "synthetic": 1,
            "method": "HPLC", "notes": "示例行：请删除后填自己的数据",
            "多糖含量_mg_g": 32.1 + len(rows) * 2.4, "株高_cm": 28.0 + len(rows) * 1.6,
        })
    return pd.DataFrame(rows)


def cmd_types(args) -> int:
    df = __import__("lingshu.flora.types", fromlist=["table"]).table(rows=False)
    print(f"\n灵素 flora 研究类型（{len(TYPES)} 类）\n")
    for _, r in df.iterrows():
        print(f"  • {r['类型']:<10} {r['key']:<14} {r['定位']}")
        if r["必填字段"] != "—":
            print(f"      必填：{r['必填字段']}")
    print("\n用法：lingshu flora init --project <目录> --type <key>  →  lingshu flora run --samples 样本表.xlsx --type <key>\n")
    return 0


def cmd_init(args) -> int:
    proj = Path(args.project)
    for d in ("raw", "derived", "figures", "results"):
        (proj / d).mkdir(parents=True, exist_ok=True)
    st = get_type(args.type)
    ex = _example_df(st.key)
    tpl = proj / "样本表_模板.xlsx"
    note = pd.DataFrame({"项目": [
        "这个文件是什么", "怎么填", "species_name", "latitude/longitude",
        "env_source/version/resolution", "group/treatment", "synthetic", "method",
        "填完怎么做", "门禁会拦什么",
    ], "说明": [
        "flora 的样本表模板：一行一个样本，列名不要改。",
        "在“样本表”sheet 里填；示例行（synthetic=1）请整行删除。",
        "物种拉丁名。写不出来就写 species_name_raw（中文名/地方名），工具会按参考表归一并回显。",
        "十进制度；生态/栽培/保护类必须填，否则被 SPATIAL_UNVERIFIED 拦下。",
        "环境图层必须写清来源、版本、分辨率，否则 ENV_LAYER_PROVENANCE_REQUIRED。",
        "分组或处理列，做组间比较用；名称随意但要一致。",
        "示例行必须为 1；自己的真实数据留空或填 0，否则被 SYNTHETIC_ISOLATION_VIOLATION 拦下。",
        "测定方法（HPLC/UV/称重/测序等），建议填写。",
        f"运行：lingshu flora run --samples 样本表_模板.xlsx --type {st.key} --project {proj}",
        "每个错误码的含义见 使用说明.md 与 docs/flora使用说明.md。",
    ]})
    with pd.ExcelWriter(tpl, engine="openpyxl") as w:
        note.to_excel(w, sheet_name="填表说明", index=False)
        ex.to_excel(w, sheet_name="样本表", index=False)
        pd.DataFrame({"字段": TEMPLATE_SHEETS["样本表"],
                      "是否必填": ["必填" if c in ("sample_id", "project_id", "species_name", "sample_part")
                               or c in st.required else "可选" for c in TEMPLATE_SHEETS["样本表"]]}
                     ).to_excel(w, sheet_name="字段清单", index=False)
        pd.DataFrame({"错误码": list(ERRORS.keys()), "含义": list(ERRORS.values())}
                     ).to_excel(w, sheet_name="错误码", index=False)
    (proj / "使用说明.md").write_text(_usage_md(st.key), encoding="utf-8")
    print(f"\n已建立 flora 项目：{proj}")
    print(f"  模板：{tpl}")
    print(f"  说明：{proj / '使用说明.md'}")
    print(f"  研究类型：{st.cn}（{st.key}）—— {st.focus}\n")
    return 0


def _usage_md(study_type: str) -> str:
    st = get_type(study_type)
    return f"""# flora 项目使用说明（{st.cn}）

## 一句话

把“一行一个样本”的表填好，运行一条命令，得到可追溯的统计结果、图、Word/HTML 报告与复现清单。

## 四步

1. **填表**：打开 `样本表_模板.xlsx` → 「样本表」sheet → 删除示例行（`synthetic=1`）→ 填自己的数据。
2. **自检**：`lingshu flora check --samples 样本表_模板.xlsx --type {st.key}`
   —— 有阻断项就先解决（每个错误码在「错误码」sheet 有中文解释）。
3. **运行**：`lingshu flora run --samples 样本表_模板.xlsx --type {st.key} --project .`
4. **看结果**：`results/` 下的 `flora报告.docx`（可改、可转 PDF）、`flora报告.html`（浏览器打开即可看）、
   `flora结果.xlsx`（每张表一个 sheet）、`figures/`（300dpi PNG + 可编辑 PDF/SVG）、`flora_manifest.json`（复现清单）。

## 这个类型要什么

- 定位：{st.focus}
- 必填字段：{', '.join(st.required) if st.required else '无（通用类型）'}
- 会跑的统计块：{', '.join(st.blocks)}

## 能用 AI 助手代跑

把项目链接 + 你的数据 + 需求一起发给 AI 助手，让它按本说明安装、填表、跑 `flora check` / `flora run`，
并把 `flora_manifest.json` 与报告回读给你。AI 只负责操作与解释，**数字来自本工具的确定性计算**。

## 边界

""" + "\n".join(f"- {a}" for a in st.ai_boundary) + """

## 验收判据（本类型）

""" + "\n".join(f"- {a}" for a in st.acceptance) + """
"""


def cmd_check(args) -> int:
    df = read_samples(args.samples)
    res = validate(df, args.type, allow_synthetic=args.allow_synthetic)
    st = get_type(args.type)
    print(f"\n样本表：{args.samples}（{len(df)} 行 × {df.shape[1]} 列）")
    print(f"研究类型：{st.cn}（{st.key}）\n")
    if not res.issues:
        print("✅ 门禁通过，没有问题。")
    for i in res.issues:
        icon = "⛔" if i.severity == "block" else "⚠️"
        loc = f"（第 {i.row} 行）" if i.row else ""
        print(f"{icon} [{i.code}] {i.message}{loc}")
    print()
    if res.ok:
        print("可以运行：lingshu flora run --samples <表> --type " + st.key)
    else:
        print("存在阻断项，修好后再运行。错误码含义见 使用说明.md。")
    if args.json:
        print(json.dumps({"ok": res.ok, "issues": [i.as_dict() for i in res.issues]},
                         ensure_ascii=False, indent=2))
    return 0 if res.ok else 2


def cmd_species(args) -> int:
    if args.query:
        latin, basis, conf = normalize_species(args.query)
        print(f"\n输入：{args.query}\n标准名：{latin or '（未收录）'}\n依据：{basis}\n置信度：{conf}\n")
        return 0
    rows = list_species()
    df = pd.DataFrame(rows)[["cn", "latin", "family", "aliases"]]
    df.columns = ["中文名", "拉丁名", "科", "别名"]
    df["别名"] = df["别名"].map(lambda x: "、".join(x) if isinstance(x, list) else "")
    if args.out:
        df.to_csv(args.out, index=False, encoding="utf-8-sig")
        print(f"已导出 {len(df)} 条：{args.out}")
    else:
        print(df.to_string(index=False))
    return 0


def _summary_json(run, outputs: Dict[str, object], inputs: Dict[str, str]) -> dict:
    sig = []
    gt = run.tables.get("组间比较")
    if gt is not None and not gt.empty and "q(BH)" in gt.columns:
        for _, r in gt.iterrows():
            q = pd.to_numeric(pd.Series([r.get("q(BH)")]), errors="coerce").iloc[0]
            if pd.notna(q) and q < 0.05:
                sig.append({"type": "group_effect", "variable": r["指标"], "test": r["检验"],
                            "p": float(r["p"]), "q": float(q),
                            "effect": float(r["效应量"]) if pd.notna(r.get("效应量")) else None})
    ct = run.tables.get("相关性")
    if ct is not None and not ct.empty and "q(BH)" in ct.columns:
        for _, r in ct.iterrows():
            q = pd.to_numeric(pd.Series([r.get("q(BH)")]), errors="coerce").iloc[0]
            rho = pd.to_numeric(pd.Series([r["Spearman rho"]]), errors="coerce").iloc[0]
            if pd.notna(q) and q < 0.05 and pd.notna(rho) and abs(rho) >= 0.3:
                sig.append({"type": "correlation", "x": r["变量A"], "y": r["变量B"],
                            "rho": float(rho), "q": float(q)})
    return {
        "ok": run.ok, "study_type": run.study_type.key, "study_type_cn": run.study_type.cn,
        "n_samples": int(run.contract.n_samples),
        "issues": [i.as_dict() for i in run.contract.issues],
        "blocks_run": list(run.blocks.keys()),
        "blocks_skipped": run.skipped,
        "significant_results": sig[:50],
        "tables": {k: int(len(v)) for k, v in run.tables.items()},
        "limitations": run.limitations,
        "inputs": inputs,
        "outputs": {k: (str(v) if v else None) for k, v in outputs.items() if k != "figures"},
        "figures": outputs.get("figures", []),
        "version": config.VERSION,
    }


def cmd_run(args) -> int:
    samples = Path(args.samples)
    df = read_samples(samples)
    extras = FA.extras_from_paths({
        "abundance": args.abundance, "genotype": args.genotype,
        "references": args.references, "gene_sets": args.gene_sets, "genes": args.genes,
    })
    if args.species_ref:
        from .species import load_user_reference
        n = load_user_reference(args.species_ref)
        print(f"已加载用户物种参考表 {n} 条")
    run = FA.run_analysis(df, args.type, extras=extras, alpha=args.alpha,
                          allow_synthetic=args.allow_synthetic)
    st = run.study_type
    print(f"\n{'=' * 62}")
    print(f"灵素 flora｜{st.cn}（{st.key}）｜样本 {len(df)} 条")
    print(f"{'=' * 62}")

    if not run.ok:
        print("\n⛔ 门禁未通过，未产出统计结果：")
        for i in run.contract.issues:
            if i.severity == "block":
                print(f"   [{i.code}] {i.message}")
        print("\n修好这些再运行；错误码解释见 使用说明.md。")
        if args.json:
            print(json.dumps(_summary_json(run, {}, {}), ensure_ascii=False, indent=2))
        return 2

    out = Path(args.out) if args.out else Path(args.project or ".") / "results" / \
        f"{st.key}_{_dt.datetime.now():%Y%m%d_%H%M%S}"
    inputs = {"samples": f"{samples.name} sha256:{FA.sha256(samples)[:16]}"}
    for k, p in (("abundance", args.abundance), ("genotype", args.genotype),
                 ("references", args.references), ("gene_sets", args.gene_sets), ("genes", args.genes)):
        if p:
            inputs[k] = f"{Path(p).name} sha256:{FA.sha256(p)[:16]}"
    cmd = "lingshu flora run " + " ".join(sys.argv[1:]) if sys.argv else "lingshu flora run"
    outs = FR.save_all(run, run.contract.df, out, title=args.title or f"{st.cn}分析报告",
                       inputs=inputs, command=cmd)

    print(f"\n统计块：{', '.join(run.blocks.keys()) or '（无）'}")
    if run.skipped:
        for s in run.skipped:
            print(f"  跳过：{s}")
    for name, t in run.tables.items():
        if t is not None and not t.empty:
            print(f"  表：{name}（{len(t)} 行）")
    for f in outs.get("figures", []):
        print(f"  图：{Path(f).name}")
    print(f"\n结果目录：{out}")
    print(f"  Word：{outs.get('docx')}")
    print(f"  HTML：{outs.get('html')}")
    print(f"  Excel：{outs.get('excel')}")
    print(f"  清单：{outs.get('manifest')}")

    if args.json:
        print(json.dumps(_summary_json(run, outs, inputs), ensure_ascii=False, indent=2))
    return 0
