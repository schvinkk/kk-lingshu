"""数据包体检（QC）：在跑网络药理学之前，先把数据本身的问题查清楚。

对应《网络药理学评价方法指南》里"数据来源可靠、成分筛选合理、靶点规范"的基本要求：
- 成分表：OB/DL 缺失、PubChem CID / SMILES 覆盖、重复 ID；
- 靶点表：基因符号是否大写规范、是否混入 UniProt 编号、空值/占位符、重复对、孤儿成分 ID（成分表里没有）、
  没有靶点的成分；
- 草药覆盖：每味药有多少成分、哪些药没有成分数据；
- 阈值通过率：按当前 OB/DL 阈值可进入后续分析的成分数。

所有检查只读数据包，不联网。
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

import pandas as pd

from .datasets import DataPack

GENE_RE = re.compile(r"^[A-Z0-9][A-Z0-9\-\.]*$")
# UniProt 登录号（P04637 / Q9Y6K9 / A0A024R1R8 等）
UNIPROT_RE = re.compile(r"^(?:[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9][A-Z0-9]{3}[0-9]|A0A[0-9A-Z]{7,9})$")
PLACEHOLDERS = {"", "NA", "NAN", "NONE", "NULL", "-", "--", "N/A"}


def _num(series: Optional[pd.Series]) -> pd.Series:
    if series is None:
        return pd.Series(dtype=float)
    return pd.to_numeric(series, errors="coerce")


def check_pack(
    pack: DataPack,
    herbs: Optional[List[str]] = None,
    ob: float = 30.0,
    dl: float = 0.18,
) -> Dict:
    """对数据包（或其中若干味药）做质量检查，返回结构化结果。"""
    p = pack.subset_herbs(herbs) if herbs else pack
    comp = p.compounds.copy()
    ct = p.compound_targets.copy()
    herbs_df = p.herbs

    warnings: List[str] = []
    errors: List[str] = []

    # ---------------- 成分 ----------------
    n_comp = len(comp)
    ob_s = _num(comp.get("ob"))
    dl_s = _num(comp.get("dl"))
    n_ob_missing = int(ob_s.isna().sum()) if len(ob_s) else n_comp
    n_dl_missing = int(dl_s.isna().sum()) if len(dl_s) else n_comp
    # 只有该列确实存在"数值"时才视为可筛选；全空列（如 SymMap 无 DL 字段）不参与筛选
    have_ob = bool(ob_s.notna().any()) if len(ob_s) else False
    have_dl = bool(dl_s.notna().any()) if len(dl_s) else False
    ob_pass = (ob_s >= ob).fillna(False) if have_ob else pd.Series(False, index=comp.index)
    dl_pass = (dl_s >= dl).fillna(False) if have_dl else pd.Series(False, index=comp.index)
    both_pass = int((ob_pass & dl_pass).sum()) if have_dl else int(ob_pass.sum())

    cid_s = comp.get("cid", pd.Series(dtype=str)).astype(str).str.strip()
    smiles_s = comp.get("smiles", pd.Series(dtype=str)).astype(str).str.strip()
    n_cid_missing = int((cid_s.isin(PLACEHOLDERS) | cid_s.str.lower().eq("nan")).sum()) if len(cid_s) else n_comp
    n_smiles_missing = int((smiles_s.isin(PLACEHOLDERS) | smiles_s.str.lower().eq("nan")).sum()) if len(smiles_s) else n_comp
    dup_comp = int(comp["compound_id"].astype(str).duplicated().sum()) if "compound_id" in comp.columns else 0
    if dup_comp:
        errors.append(f"compounds.csv 有 {dup_comp} 个重复 compound_id")

    # ---------------- 靶点 ----------------
    genes_raw = ct["gene"].astype(str).str.strip() if "gene" in ct.columns else pd.Series(dtype=str)
    non_upper = int((genes_raw != genes_raw.str.upper()).sum())
    empty_gene = int(genes_raw.str.upper().isin(PLACEHOLDERS).sum())
    uniprot_like = int(genes_raw.str.upper().str.match(UNIPROT_RE).sum())
    invalid_gene = int((~genes_raw.str.upper().str.match(GENE_RE) & ~genes_raw.str.upper().isin(PLACEHOLDERS)).sum())
    n_dup_pairs = int(pd.DataFrame({
        "compound_id": ct["compound_id"].astype(str).values if len(ct) else [],
        "gene": genes_raw.str.upper().values if len(ct) else [],
    }).duplicated().sum()) if len(ct) else 0
    comp_ids = set(comp["compound_id"].astype(str))
    orphan = ct[~ct["compound_id"].astype(str).isin(comp_ids)] if len(ct) else ct
    n_orphan_rows = int(len(orphan))
    n_orphan_ids = int(orphan["compound_id"].nunique()) if n_orphan_rows else 0

    genes_norm = genes_raw.str.upper().where(~genes_raw.str.upper().isin(PLACEHOLDERS), "")
    valid_ct = ct.assign(_gene=genes_norm.values) if len(ct) else ct
    valid_ct = valid_ct[valid_ct["_gene"].str.len() > 0] if len(valid_ct) else valid_ct
    valid_ct = valid_ct[valid_ct["_gene"].str.match(GENE_RE)] if len(valid_ct) else valid_ct
    n_target_genes = int(valid_ct["_gene"].nunique()) if len(valid_ct) else 0
    n_pairs = int(len(valid_ct))
    per_comp = valid_ct.groupby("compound_id")["_gene"].nunique() if len(valid_ct) else pd.Series(dtype=int)
    ct_ids = set(ct["compound_id"].astype(str)) if len(ct) else set()
    no_target = [str(c) for c in comp["compound_id"].astype(str) if c not in ct_ids]
    median_targets = float(per_comp.median()) if len(per_comp) else 0.0

    if n_orphan_rows:
        warnings.append(f"compound_targets.csv 有 {n_orphan_rows} 条记录指向 {n_orphan_ids} 个成分表里不存在的 compound_id（分析时会自动忽略）")
    if n_dup_pairs:
        warnings.append(f"compound_targets.csv 有 {n_dup_pairs} 条重复的 成分-靶点 对")
    if non_upper:
        warnings.append(f"{non_upper} 条靶点基因名不是全大写（人类基因符号应为大写，建议用 data import 重新导入标准化）")
    if empty_gene:
        warnings.append(f"{empty_gene} 条靶点记录为空或占位符")
    if invalid_gene:
        warnings.append(f"{invalid_gene} 条靶点记录不符合基因符号格式")
    if uniprot_like:
        warnings.append(f"{uniprot_like} 条靶点看起来是 UniProt 登录号而非基因符号（需映射为 HGNC symbol 后再分析）")
    if no_target:
        warnings.append(f"{len(no_target)} 个成分没有任何有效靶点（例：{', '.join(no_target[:5])}）")

    # 成分可信度复核：按当前阈值通过的成分里，有多少会被人工复核清单标记
    n_review_flagged = 0
    _review_cats = ""
    try:
        from .np.review import flag_review

        _passed = comp[ob_pass & dl_pass] if have_dl else comp[ob_pass]
        # 与 np run 口径一致：没有靶点的成分会被 min_targets=1 过滤，不进入活性成分表
        _passed = _passed[_passed["compound_id"].astype(str).isin(ct_ids)]
        if len(_passed):
            _rv = flag_review(_passed)
            n_review_flagged = int(_rv["review_flag"].sum())
            if n_review_flagged:
                _cats = _rv.loc[_rv["review_flag"], "review_reason"].astype(str).str.split("：").str[0].value_counts()
                _review_cats = "、".join(f"{k} {v}" for k, v in _cats.head(4).items())
                warnings.append(
                    f"通过筛选且有靶点的 {len(_passed)} 个成分中有 {n_review_flagged} 个被成分可信度复核清单标记"
                    f"（{_review_cats}）；np run 会另出 tables/compound_review.csv，严格口径可加 --drop-review"
                )
    except Exception as exc:  # 复核失败不影响体检主流程
        warnings.append(f"成分复核检查跳过：{exc}")

    # ---------------- 草药覆盖 ----------------
    herb_names = p.herb_names()
    hc = p.tables.get("herb_compounds")
    cov: Dict[str, int] = {}
    if hc is not None and not hc.empty and {"compound_id"}.issubset(hc.columns) and (
            {"herb", "herb_cn"} & set(hc.columns)):
        hcol = "herb_cn" if "herb_cn" in hc.columns else "herb"
        cov = hc.groupby(hc[hcol].astype(str).str.strip())["compound_id"].nunique().to_dict()
        # 同时按拉丁名/中文名两个键记录，herb_names() 可能返回任一列
        for alt in ("herb", "herb_cn"):
            if alt in hc.columns and alt != hcol:
                for k, v in hc.groupby(hc[alt].astype(str).str.strip())["compound_id"].nunique().items():
                    cov.setdefault(str(k), int(v))
    elif "herb_cn" in comp.columns:
        tmp = comp.assign(_h=comp["herb_cn"].astype(str).str.split(";")).explode("_h")
        tmp["_h"] = tmp["_h"].astype(str).str.strip()
        cov = tmp.groupby("_h")["compound_id"].nunique().to_dict()
    empty_herbs = [h for h in herb_names if cov.get(str(h), 0) == 0]

    if n_comp == 0:
        errors.append("数据包里没有任何成分")
    if n_pairs == 0:
        errors.append("数据包里没有任何有效的成分-靶点记录")
    if empty_herbs:
        warnings.append(f"{len(empty_herbs)} 味药没有成分数据：{'、'.join(empty_herbs[:10])}")
    if both_pass == 0 and n_comp > 0:
        if have_dl:
            warnings.append(f"按 OB ≥ {ob}、DL ≥ {dl} 没有任何成分通过筛选，后续分析会因无活性成分而中止")
        else:
            warnings.append(f"按 OB ≥ {ob} 没有任何成分通过筛选（数据源无 DL 字段，未做 DL 筛选）")

    metrics = {
        "pack": p.name,
        "n_herbs": len(herb_names),
        "n_compounds": n_comp,
        "n_ob_missing": n_ob_missing,
        "n_dl_missing": n_dl_missing,
        "n_cid_missing": n_cid_missing,
        "n_smiles_missing": n_smiles_missing,
        "ob": ob,
        "dl": dl,
        "n_ob_pass": int(ob_pass.sum()) if n_comp else 0,
        "n_dl_pass": int(dl_pass.sum()) if n_comp else 0,
        "dl_available": have_dl,
        "n_both_pass": both_pass,
        "n_target_pairs": n_pairs,
        "n_target_genes": n_target_genes,
        "median_targets_per_compound": median_targets,
        "n_orphan_rows": n_orphan_rows,
        "n_dup_pairs": n_dup_pairs,
        "n_non_upper_genes": non_upper,
        "n_uniprot_like_genes": uniprot_like,
        "n_invalid_genes": invalid_gene,
        "n_empty_genes": empty_gene,
        "n_compounds_without_targets": len(no_target),
        "n_review_flagged": n_review_flagged,
        "n_empty_herbs": len(empty_herbs),
        "herb_coverage": {str(k): int(v) for k, v in cov.items()},
    }
    return {
        "pack": p.name,
        "herbs": herb_names,
        "metrics": metrics,
        "warnings": warnings,
        "errors": errors,
        "ok": len(errors) == 0,
    }


def format_qc(res: Dict) -> str:
    m = res["metrics"]
    lines = []
    lines.append(f"数据包体检：{res['pack']}")
    lines.append(f"  草药 {m['n_herbs']} 味；成分 {m['n_compounds']} 个；成分-靶点 {m['n_target_pairs']} 条，覆盖基因 {m['n_target_genes']} 个")
    if m["n_compounds"]:
        if m.get("dl_available", True):
            lines.append(
                f"  活性筛选（OB ≥ {m['ob']}，DL ≥ {m['dl']}）：OB 通过 {m['n_ob_pass']}，DL 通过 {m['n_dl_pass']}，两者同时通过 {m['n_both_pass']}"
                f"（占 {m['n_both_pass'] / m['n_compounds'] * 100:.1f}%）"
            )
        else:
            lines.append(
                f"  活性筛选（OB ≥ {m['ob']}）：OB 通过 {m['n_ob_pass']}；该数据源未提供 DL 字段，未做 DL 筛选"
                f"（Methods 会如实写明，论文不得称做过 DL≥{m['dl']} 筛选）"
            )
    else:
        lines.append("  活性筛选：无成分")
    lines.append(
        f"  缺失情况：OB 缺 {m['n_ob_missing']}，DL 缺 {m['n_dl_missing']}，PubChem CID 缺 {m['n_cid_missing']}，SMILES 缺 {m['n_smiles_missing']}"
    )
    lines.append(
        f"  靶点质量：每成分靶点数中位数 {m['median_targets_per_compound']:.1f}；"
        f"非大写 {m['n_non_upper_genes']}，疑似 UniProt 编号 {m['n_uniprot_like_genes']}，"
        f"不合格式 {m['n_invalid_genes']}，空/占位 {m['n_empty_genes']}，重复对 {m['n_dup_pairs']}，孤儿记录 {m['n_orphan_rows']}"
    )
    lines.append(
        f"  覆盖情况：无靶点成分 {m['n_compounds_without_targets']} 个；无成分药材 {m['n_empty_herbs']} 味"
    )
    if m.get("n_review_flagged"):
        lines.append(
            f"  成分复核：按当前阈值通过的成分中有 {m['n_review_flagged']} 个被复核清单标记"
            f"（初级代谢物/溶剂/跨药材错配等，见 np run 的 tables/compound_review.csv）"
        )
    if res["errors"]:
        lines.append("错误：")
        lines += [f"  ✗ {e}" for e in res["errors"]]
    if res["warnings"]:
        lines.append("提示：")
        lines += [f"  ! {w}" for w in res["warnings"]]
    lines.append("结论：" + ("通过（有提示项可酌情处理）" if res["ok"] else "存在错误，需先修正数据"))
    return "\n".join(lines)